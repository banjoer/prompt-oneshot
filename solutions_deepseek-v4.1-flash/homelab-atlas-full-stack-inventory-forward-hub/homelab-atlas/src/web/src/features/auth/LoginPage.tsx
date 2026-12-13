import { useState, type FormEvent } from "react";
import { Navigate, useLocation, useNavigate } from "react-router";
import { Cube, Eye, EyeSlash, LockKey } from "@phosphor-icons/react";

import { ApiError } from "../../lib/data/client";
import { useAuth } from "./AuthProvider";
import styles from "./LoginPage.module.css";

function safeNext(raw: string | null): string {
  if (!raw) return "/";
  if (!raw.startsWith("/") || raw.startsWith("//")) return "/";
  return raw;
}

export function LoginPage() {
  const auth = useAuth();
  const navigate = useNavigate();
  const location = useLocation();
  const next = safeNext(new URLSearchParams(location.search).get("next"));
  const [password, setPassword] = useState("");
  const [visible, setVisible] = useState(false);
  const [problem, setProblem] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  if (auth.authenticated) {
    return <Navigate to={next} replace />;
  }

  const submit = async (event: FormEvent) => {
    event.preventDefault();
    if (!password) {
      setProblem("Enter the admin password.");
      return;
    }
    setBusy(true);
    setProblem(null);
    try {
      await auth.login(password);
      navigate(next, { replace: true });
    } catch (exc) {
      if (exc instanceof ApiError) {
        if (exc.status === 429) {
          setProblem("Too many failed logins. Wait a minute and try again.");
        } else if (exc.status === 401) {
          setProblem("That password is not correct.");
        } else {
          setProblem(exc.message);
        }
      } else {
        setProblem("Login failed. Is the hub still running?");
      }
    } finally {
      setBusy(false);
    }
  };

  return (
    <main className={styles.wrap}>
      <section className={styles.card} aria-labelledby="login-title">
        <div className={styles.mark} aria-hidden="true">
          <Cube size={28} weight="duotone" />
        </div>
        <h1 id="login-title">Homelab Atlas</h1>
        <p className={styles.lede}>
          Inventory, presence and SSH forwards for your shelf of machines.
        </p>
        <form onSubmit={submit} className={styles.form}>
          <div className="field">
            <label htmlFor="password">Admin password</label>
            <div className={styles.inputWrap}>
              <input
                id="password"
                className="input"
                type={visible ? "text" : "password"}
                autoComplete="current-password"
                autoFocus
                value={password}
                onChange={(event) => setPassword(event.target.value)}
                aria-invalid={problem ? true : undefined}
                aria-describedby={problem ? "login-problem" : undefined}
              />
              <button
                type="button"
                className={styles.reveal}
                onClick={() => setVisible((value) => !value)}
                aria-label={visible ? "Hide password" : "Show password"}
                aria-pressed={visible}
              >
                {visible ? <EyeSlash size={18} /> : <Eye size={18} />}
              </button>
            </div>
          </div>
          {problem ? (
            <div id="login-problem" className={styles.problem} role="alert">
              {problem}
            </div>
          ) : null}
          <button type="submit" className="btn btn-primary" disabled={busy}>
            {busy ? "Signing in…" : "Sign in"}
          </button>
        </form>
        <p className={styles.note}>
          <LockKey size={15} aria-hidden="true" />
          Loopback only — reach this through an SSH tunnel.
        </p>
      </section>
      <p className={styles.signoff}>
        Produced 2026-12-13 20:23 UTC by <strong>DeepSeek V4.1 Flash (opencode)</strong>.
      </p>
    </main>
  );
}
