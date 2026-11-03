import { Icon } from "./Icon";

interface DemoBootScreenProps {
  checking: boolean;
  error: string | null;
  isRetrying: boolean;
  onRetry: () => void;
}

export function DemoBootScreen({
  checking,
  error,
  isRetrying,
  onRetry,
}: DemoBootScreenProps) {
  return (
    <main className="auth-shell demo-boot">
      <div className="auth-atmosphere" aria-hidden="true">
        <span className="auth-ring ring-one" />
        <span className="auth-ring ring-two" />
        <span className="auth-scan" />
      </div>

      <section className="auth-brand">
        <div className="brand-lockup">
          <span className="brand-mark">
            <Icon name="pulse" size={26} />
          </span>
          <div>
            <strong>RESQNET AI</strong>
            <span>Rescue Operations Command Center</span>
          </div>
        </div>
        <p className="auth-eyebrow">LOCAL HACKATHON DEMO</p>
        <h1>
          Direct access to the
          <span> rescue command center.</span>
        </h1>
        <p className="auth-lede">
          This local demo build opens the seeded demo operator session
          automatically. No email or password is requested, entered, or stored
          by this client.
        </p>
        <ul className="auth-facts">
          <li>
            <Icon name="shield" size={16} /> The backend still issues the
            signed session token and enforces role and organization scope
          </li>
          <li>
            <Icon name="verified" size={16} /> Demo fixtures remain labelled;
            operational incidents keep their review lifecycle
          </li>
          <li>
            <Icon name="map" size={16} /> Official provider events are shown as
            attributed source reports, never as verified RESQNET incidents
          </li>
          <li>
            <Icon name="warning" size={16} /> A failed demo session is reported
            clearly. Authorization is never bypassed
          </li>
        </ul>
        <div className="auth-demo-strip">
          <span className="demo-pulse" />
          <div>
            <strong>DEMO MODE</strong>
            <span>
              Automatic session start is enabled for this local configuration.
              Passwords are not sent on this path.
            </span>
          </div>
        </div>
      </section>

      <section className="auth-panel demo-boot-panel">
        <p className="eyebrow">AUTHORIZED LOCAL ACCESS</p>
        <h2>{checking ? "Opening command center" : "Demo session unavailable"}</h2>

        {checking ? (
          <div className="auth-checking" role="status">
            <span className="spinner" />
            <div>
              <strong>Requesting the seeded demo operator session…</strong>
              <span>
                The local API must issue a scoped operator token. If this step
                does not complete, the command center will not open.
              </span>
            </div>
          </div>
        ) : (
          <div className="demo-boot-error" role="alert">
            <div className="inline-notice error">
              <Icon name="warning" size={16} />
              <span>{error ?? "The local demo session could not be established."}</span>
            </div>
            <button
              type="button"
              className="demo-session-button"
              onClick={onRetry}
              disabled={isRetrying}
            >
              <Icon name="refresh" size={16} />
              {isRetrying ? "Retrying demo session…" : "Retry demo session"}
            </button>
            <p className="hint">
              Authorization is not bypassed. Start the local FastAPI service and
              confirm demo seeding is enabled, or build with
              <code> VITE_DISABLE_DEMO_AUTOLOGIN=true </code>
              to use the normal manual sign-in configuration.
            </p>
          </div>
        )}

        <div className="auth-accounts">
          <span>
            Session source: <code>POST /api/v1/auth/demo-session</code>
          </span>
          <span className="muted">
            The client receives a normal scoped bearer token. No credential is
            embedded in the frontend bundle.
          </span>
        </div>
      </section>

      <footer className="auth-footer">
        <span>Local prototype · not a production dispatch system</span>
        <span>
          Official events are provider reports. Missing data is never a safety
          guarantee.
        </span>
      </footer>
    </main>
  );
}
