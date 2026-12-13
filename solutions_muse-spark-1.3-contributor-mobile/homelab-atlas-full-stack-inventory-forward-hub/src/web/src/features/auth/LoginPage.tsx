import { useId, useState } from "react";
import { Navigate, useLocation, useNavigate } from "react-router";
import { Eye, EyeSlash, LockKey, ShieldCheck } from "@phosphor-icons/react";
import { useAuth } from "./AuthProvider";
import { ApiError } from "../../lib/data/client";
import { Spinner } from "../../components/ui/Bits";
import styles from "./LoginPage.module.css";

interface LocationState {
  from?: { pathname?: string; search?: string };
}

export function LoginPage() {
  const auth = useAuth();
  const location = useLocation();
  const navigate = useNavigate();
  const passwordId = useId();
  const [password, setPassword] = useState("");
  const [visible, setVisible] = useState(false);
  const [busy, setBusy] = useState(false);
  const [problem, setProblem] = useState<string | null>(null);

  const state = location.state as LocationState | null;
  const from = `${state?.from?.pathname || "/"}${state?.from?.search || ""}`;

  if (auth.user) {
    return <Navigate to={from} replace />;
  }

  async function submit(event: React.FormEvent) {
    event.preventDefault();
    if (!password) {
      setProblem("Enter the admin password.");
      return;
    }
    setBusy(true);
    setProblem(null);
    try {
      await auth.signIn(password);
      navigate(from, { replace: true });
    } catch (error) {
      if (error instanceof ApiError) {
        setProblem(error.detail);
      } else {
        setProblem("Cannot reach the local service. Is it running on 127.0.0.1:8742?");
      }
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className={styles.page}>
      <div className={styles.gridGlow} aria-hidden="true" />
      <main className={styles.card}>
        <div className={styles.brandRow}>
          <div className={styles.brandMark} aria-hidden="true">
            <span />
            <span />
            <span />
            <span />
          </div>
          <div>
            <div className={styles.product}>Homelab Atlas</div>
            <div className={styles.productSub}>Inventory · presence · forwards</div>
          </div>
        </div>

        <div className={styles.heading}>
          <h1 className={styles.title}>Sign in</h1>
          <p className={styles.subtitle}>
            One local admin account protects this operations console.
          </p>
        </div>

        <form onSubmit={submit} className={styles.form} noValidate>
          <div className="field">
            <label className="label" htmlFor={passwordId}>
              Password
            </label>
            <div className={styles.passwordWrap}>
              <input
                id={passwordId}
                className="input"
                type={visible ? "text" : "password"}
                value={password}
                onChange={(event) => setPassword(event.target.value)}
                placeholder="Admin password"
                autoComplete="current-password"
                autoFocus
                aria-invalid={problem ? true : undefined}
                aria-describedby={problem ? `${passwordId}-problem` : undefined}
                disabled={busy}
              />
              <button
                type="button"
                className={styles.reveal}
                onClick={() => setVisible((value) => !value)}
                aria-label={visible ? "Hide password" : "Show password"}
                aria-pressed={visible}
                tabIndex={0}
              >
                {visible ? <EyeSlash size={17} /> : <Eye size={17} />}
              </button>
            </div>
          </div>

          {problem ? (
            <div
              id={`${passwordId}-problem`}
              className={styles.problem}
              role="alert"
              aria-live="assertive"
            >
              {problem}
            </div>
          ) : null}

          <button type="submit" className={`btn btnPrimary ${styles.submit}`} disabled={busy}>
            {busy ? <Spinner size={16} /> : <LockKey size={16} />}
            {busy ? "Signing in…" : "Sign in"}
          </button>
        </form>

        <div className={styles.note}>
          <ShieldCheck size={16} />
          <span>
            Loopback only — reach this through an SSH tunnel. The service never listens on a public
            interface.
          </span>
        </div>
      </main>
      <div className={styles.foot}>
        Produced 2026-12-13 21:15 UTC by DeepSeek V4.1 Flash 1017
      </div>
    </div>
  );
}
