import { FormEvent, useState } from "react";

import { Icon } from "./Icon";

interface LoginScreenProps {
  password: string;
  feedback: string | null;
  isAuthenticating: boolean;
  showDemoAccounts: boolean;
  apiConfigured?: boolean;
  onPasswordChange: (value: string) => void;
  onSubmit: (email: string, password: string) => void;
}

export function LoginScreen({
  password,
  feedback,
  isAuthenticating,
  showDemoAccounts,
  apiConfigured = true,
  onPasswordChange,
  onSubmit,
}: LoginScreenProps) {
  const [email, setEmail] = useState("");

  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    onSubmit(email.trim(), password);
  }

  return (
    <main className="auth-shell">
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
        <p className="auth-eyebrow">
          {showDemoAccounts
            ? "AUTHORIZED LOCAL OPERATIONS"
            : "AUTHORIZED OPERATIONS"}
        </p>
        <h1>
          Operational awareness for
          <span> verification and rescue coordination.</span>
        </h1>
        <p className="auth-lede">
          Incident review, team availability, rescue-task coordination and
          audit history from the authenticated API. No dispatch, notification
          or external emergency service is connected.
        </p>
        <ul className="auth-facts">
          <li>
            <Icon name="shield" size={16} /> Server-enforced roles and
            organization scope
          </li>
          <li>
            <Icon name="verified" size={16} /> Demo fixtures stay labelled;
            operational records are never relabelled
          </li>
          <li>
            <Icon name="map" size={16} /> Map markers use stored WGS84
            coordinates only
          </li>
          <li>
            <Icon name="warning" size={16} /> Missing hospital, shelter and
            route data is shown unavailable, not invented
          </li>
        </ul>
        <div className="auth-demo-strip">
          <span className="demo-pulse" />
          <div>
            <strong>
              {showDemoAccounts ? "MANUAL AUTHENTICATION" : "ACCOUNT ACCESS"}
            </strong>
            <span>
              {showDemoAccounts
                ? "Automatic demo sessions are disabled in this configuration. Sign in with an existing local account issued by the backend."
                : "Sign in with an account provisioned by the platform administrator. Server-enforced roles and organization scope apply to every action."}
            </span>
          </div>
        </div>
      </section>

      <section className="auth-panel">
        <p className="eyebrow">
          {showDemoAccounts ? "AUTHORIZED LOCAL ACCESS" : "AUTHORIZED ACCESS"}
        </p>
        <h2>Command center sign-in</h2>

        <form className="auth-form" onSubmit={submit}>
          <label htmlFor="auth-email">
            Account email
            <input
              id="auth-email"
              name="email"
              type="email"
              autoComplete="username"
              value={email}
              onChange={(event) => setEmail(event.target.value)}
              placeholder={
                showDemoAccounts
                  ? "name@organization.example"
                  : "Enter your organization email"
              }
              required
            />
          </label>
          <label htmlFor="auth-password">
            Password
            <input
              id="auth-password"
              name="password"
              type="password"
              autoComplete="current-password"
              minLength={12}
              value={password}
              onChange={(event) => onPasswordChange(event.target.value)}
              placeholder={
                showDemoAccounts
                  ? "Configured local password"
                  : "Enter password (min. 12 characters)"
              }
              required
            />
          </label>
          <button
            type="submit"
            className="primary-button"
            disabled={isAuthenticating || !apiConfigured}
          >
            {isAuthenticating
              ? "Signing in…"
              : showDemoAccounts
                ? "Sign in to local operations"
                : "Sign in"}
          </button>
        </form>

        {feedback && (
          <p className="auth-feedback" role="status">
            {feedback}
          </p>
        )}
      </section>

      <footer className="auth-footer">
        <span>
          {showDemoAccounts
            ? "Local prototype · not a production dispatch system"
            : "Operations prototype · not a production dispatch system"}
        </span>
        <span>
          Lower assessed risk and missing data are never safety guarantees.
        </span>
      </footer>
    </main>
  );
}
