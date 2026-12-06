import { useMemo, useState } from "react";
import type { FormEvent } from "react";

import { useAppData } from "../data/AppDataContext";
import { useOperatorSession } from "../data/OperatorSessionContext";
import { MISSING_API_CONFIG_MESSAGE } from "../lib/api";
import { formatShortTimestamp } from "../lib/format";
import { PAGE_TITLES, isPagePath } from "../lib/nav";
import { describeOperatorError } from "../lib/operatorSession";
import { toHref } from "../lib/router";
import ConnectionPanel from "../components/ConnectionPanel";
import Icon from "../components/Icon";

function returnLabel(returnTo: string): string {
  const path = returnTo.split("?")[0];
  return isPagePath(path) ? PAGE_TITLES[path] : "public site";
}

function PublicReturnLink({
  returnTo,
  onNavigate,
  label,
}: {
  returnTo: string;
  onNavigate: (path: string) => void;
  label: string;
}) {
  return (
    <a
      className="rq-text-button"
      href={toHref(returnTo)}
      onClick={(event) => {
        event.preventDefault();
        onNavigate(returnTo);
      }}
    >
      {label}
    </a>
  );
}

export default function OperatorPage({
  returnTo,
  onNavigate,
}: {
  returnTo: string;
  onNavigate: (path: string) => void;
}) {
  const data = useAppData();
  const operator = useOperatorSession();
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const destination = `Back to ${returnLabel(returnTo)}`;
  const canSubmit = useMemo(
    () => email.trim().length >= 3 && password.length >= 12 && !submitting,
    [email, password, submitting],
  );

  const handleSubmit = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    if (!canSubmit) {
      return;
    }
    setSubmitting(true);
    setError(null);
    try {
      await operator.login(email, password);
      setPassword("");
      onNavigate(returnTo);
    } catch (loginError) {
      setError(describeOperatorError(loginError));
    } finally {
      setSubmitting(false);
    }
  };

  const handleSignOut = () => {
    operator.logout();
    onNavigate(returnTo);
  };

  const header = (
    <header className="rq-page-head">
      <div>
        <p className="rq-eyebrow">OPERATOR ACCESS</p>
        <h1>Ingestion operator sign-in</h1>
        <p className="rq-lede">
          Public data-source viewing and rate-limited manual provider refreshes
          are open without signing in. Signing in here unlocks protected
          operational workflows using the existing backend login and
          operator/verifier roles. No account is created here.
        </p>
      </div>
      <div className="rq-page-scope">
        <Icon name="key" size={15} />
        <span>
          {operator.signedIn ? "Operator session active" : "In-memory session"}
        </span>
      </div>
    </header>
  );

  if (data.mode === "showcase") {
    return (
      <div className="rq-page rq-page--operator">
        {header}
        <section
          className="rq-panel rq-operator-panel"
          aria-label="Operator access unavailable"
        >
          <div className="rq-panel-head">
            <div>
              <h2>Operator access is unavailable</h2>
              <p className="rq-panel-sub">Offline showcase build</p>
            </div>
            <span className="rq-badge rq-badge--showcase">No backend</span>
          </div>
          <p className="rq-operator-note">
            <Icon name="info" size={15} />
            <span>
              This build makes no backend requests, so it cannot sign in or
              refresh provider feeds. Use a live build pointed at the RESQNET
              API to authenticate an operator.
            </span>
          </p>
          <PublicReturnLink
            returnTo={returnTo}
            onNavigate={onNavigate}
            label={destination}
          />
        </section>
      </div>
    );
  }

  return (
    <div className="rq-page rq-page--operator">
      {header}
      {!data.client.isConfigured ? (
        <ConnectionPanel
          mode={data.mode}
          connection="offline"
          detail={data.connectionDetail ?? MISSING_API_CONFIG_MESSAGE}
          onRetry={data.refresh}
        />
      ) : null}

      <section
        className="rq-panel rq-operator-panel"
        aria-label={operator.signedIn ? "Operator session" : "Operator sign-in"}
      >
        {operator.signedIn && operator.session ? (
          <>
            <div className="rq-panel-head">
              <div>
                <h2>Operator session</h2>
                <p className="rq-panel-sub">
                  Protected refresh controls are unlocked for this tab
                </p>
              </div>
              <span className="rq-badge rq-badge--good">Signed in</span>
            </div>

            <div className="rq-operator-session-card">
              <span className="rq-operator-session-mark" aria-hidden="true">
                <Icon name="key" size={18} />
              </span>
              <div className="rq-operator-session-id">
                <span className="rq-operator-session-kicker">Rescue operator</span>
                <strong>{operator.session.user.email}</strong>
                <small>
                  Role {operator.session.user.role} · Organization{" "}
                  {operator.session.user.organization_id}
                </small>
              </div>
            </div>

            <dl className="rq-operator-meta">
              <div>
                <dt>Session expires</dt>
                <dd>
                  {formatShortTimestamp(
                    new Date(operator.session.expiresAt).toISOString(),
                  )}
                </dd>
              </div>
              <div>
                <dt>Session storage</dt>
                <dd>Browser memory only</dd>
              </div>
              <div>
                <dt>Refresh access</dt>
                <dd>Provided by the server on every request</dd>
              </div>
            </dl>

            <p className="rq-operator-note">
              <Icon name="info" size={15} />
              <span>
                Reloading the page ends this session because the token is not
                written to local storage, session storage, or a cookie. Provider
                refresh is available from Data Sources and the header while the
                session stays valid.
              </span>
            </p>

            <div className="rq-operator-actions">
              <button
                type="button"
                className="rq-button rq-button--ghost"
                onClick={handleSignOut}
              >
                <Icon name="logout" size={14} />
                Sign out
              </button>
              <PublicReturnLink
                returnTo={returnTo}
                onNavigate={onNavigate}
                label={destination}
              />
            </div>
          </>
        ) : (
          <>
            <div className="rq-panel-head">
              <div>
                <h2>Operator sign-in</h2>
                <p className="rq-panel-sub">
                  Required for protected verification and coordination actions only
                </p>
              </div>
            </div>

            <form className="rq-operator-form" onSubmit={handleSubmit}>
              {error ? (
                <div className="rq-operator-error" role="alert">
                  <Icon name="alert" size={15} />
                  <span>{error}</span>
                </div>
              ) : null}

              <label className="rq-operator-field">
                <span>Email</span>
                <input
                  type="email"
                  name="email"
                  value={email}
                  onChange={(event) => setEmail(event.target.value)}
                  autoComplete="username"
                  autoCapitalize="none"
                  spellCheck={false}
                  maxLength={320}
                  required
                  disabled={submitting}
                />
              </label>

              <label className="rq-operator-field">
                <span>Password</span>
                <input
                  type="password"
                  name="password"
                  value={password}
                  onChange={(event) => setPassword(event.target.value)}
                  autoComplete="current-password"
                  minLength={12}
                  maxLength={256}
                  required
                  disabled={submitting}
                />
                <small>At least 12 characters, as required by the API.</small>
              </label>

              <div className="rq-operator-actions">
                <button
                  type="submit"
                  className="rq-button"
                  disabled={!canSubmit}
                  aria-busy={submitting}
                >
                  <Icon name="key" size={14} />
                  {submitting ? "Signing in" : "Sign in"}
                </button>
                <PublicReturnLink
                  returnTo={returnTo}
                  onNavigate={onNavigate}
                  label={destination}
                />
              </div>
            </form>

            <p className="rq-operator-note">
              <Icon name="info" size={15} />
              <span>
                The session is held in this tab&apos;s memory only. Reloading
                signs you out, and signing out returns you to public browsing.
                Only accounts carrying the existing rescue_operator role can use
                the refresh APIs.
              </span>
            </p>
          </>
        )}
      </section>

      <section className="rq-panel rq-operator-scope" aria-label="Access scope">
        <div className="rq-panel-head">
          <div>
            <h2>What this session does and does not change</h2>
            <p className="rq-panel-sub">
              Public-first access, narrow operator scope
            </p>
          </div>
        </div>
        <ul className="rq-operator-scope-list">
          <li>
            Unlocking refresh does not restrict, hide, or change any public page.
          </li>
          <li>
            The backend still authorizes every refresh request; this page never
            substitutes for that check.
          </li>
          <li>
            Ingested provider records stay official-source records. Refreshing
            does not verify a citizen incident or create a risk score.
          </li>
        </ul>
      </section>
    </div>
  );
}
