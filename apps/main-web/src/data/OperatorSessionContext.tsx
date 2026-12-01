import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useMemo,
  useRef,
  useState,
} from "react";
import type { ReactNode } from "react";

import { ApiClient, createConfiguredApiClient } from "../lib/api";
import {
  OPERATOR_EXPIRY_SKEW_MS,
  OPERATOR_SESSION_EXPIRED_MESSAGE,
  loginOperator,
  sessionIsExpired,
  type OperatorSession,
  type OperatorUser,
} from "../lib/operatorSession";

export interface OperatorSessionValue {
  session: OperatorSession | null;
  signedIn: boolean;
  user: OperatorUser | null;
  /** One-time message shown after an automatic or rejected session end. */
  notice: string | null;
  login: (email: string, password: string) => Promise<OperatorSession>;
  logout: () => void;
  /** End the session locally, e.g. after the API answered 401. */
  expire: (message?: string) => void;
  /** Current bearer token, or null when absent or expired. */
  getToken: () => string | null;
  dismissNotice: () => void;
}

const OperatorSessionContext = createContext<OperatorSessionValue | null>(null);

/**
 * The operator token is deliberately held in component state only. No
 * localStorage, sessionStorage, cookie, or IndexedDB write exists here, so a
 * reload drops the session and no other script can read the token back.
 */
export function OperatorSessionProvider({
  children,
  apiClient,
  env,
  isProd,
}: {
  children: ReactNode;
  apiClient?: ApiClient;
  env?: unknown;
  isProd?: boolean;
}) {
  const [client] = useState(
    () =>
      apiClient ??
      createConfiguredApiClient(env ?? import.meta.env, { isProd }),
  );
  const [session, setSession] = useState<OperatorSession | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const sessionRef = useRef<OperatorSession | null>(null);

  useEffect(() => {
    sessionRef.current = session;
  }, [session]);

  const expire = useCallback(
    (message: string = OPERATOR_SESSION_EXPIRED_MESSAGE) => {
      sessionRef.current = null;
      setSession(null);
      setNotice(message);
    },
    [],
  );

  const login = useCallback(
    async (email: string, password: string) => {
      const next = await loginOperator(client, { email, password });
      sessionRef.current = next;
      setSession(next);
      setNotice(null);
      return next;
    },
    [client],
  );

  const logout = useCallback(() => {
    sessionRef.current = null;
    setSession(null);
    setNotice(null);
  }, []);

  const getToken = useCallback(() => {
    const current = sessionRef.current;
    if (!current) {
      return null;
    }
    if (sessionIsExpired(current)) {
      expire();
      return null;
    }
    return current.token;
  }, [expire]);

  useEffect(() => {
    if (!session) {
      return;
    }
    const remaining =
      session.expiresAt - OPERATOR_EXPIRY_SKEW_MS - Date.now();
    if (remaining <= 0) {
      expire();
      return;
    }
    const timer = setTimeout(() => expire(), Math.min(remaining, 2_147_000_000));
    return () => clearTimeout(timer);
  }, [session, expire]);

  const dismissNotice = useCallback(() => setNotice(null), []);

  const value = useMemo<OperatorSessionValue>(
    () => ({
      session,
      signedIn: session !== null,
      user: session?.user ?? null,
      notice,
      login,
      logout,
      expire,
      getToken,
      dismissNotice,
    }),
    [session, notice, login, logout, expire, getToken, dismissNotice],
  );

  return (
    <OperatorSessionContext.Provider value={value}>
      {children}
    </OperatorSessionContext.Provider>
  );
}

export function useOperatorSession(): OperatorSessionValue {
  const value = useContext(OperatorSessionContext);
  if (!value) {
    throw new Error(
      "useOperatorSession must be used inside OperatorSessionProvider.",
    );
  }
  return value;
}
