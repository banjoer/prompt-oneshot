import { useEffect, useState, type FormEvent } from "react";
import { Eye, EyeSlash, HardDrives } from "@phosphor-icons/react";
import { Navigate, useNavigate, useSearchParams } from "react-router";
import { describeError } from "../../lib/data/client";
import { useLogin, useMe } from "./useAuth";
import styles from "./Login.module.css";

export function LoginPage() {
  const [password, setPassword] = useState("");
  const [show, setShow] = useState(false);
  const [params] = useSearchParams();
  const navigate = useNavigate();
  const me = useMe();
  const login = useLogin();
  const next = params.get("next") || "/";

  useEffect(() => {
    document.title = "Sign in · Homelab Atlas";
  }, []);

  if (!me.isLoading && me.data?.authenticated) {
    return <Navigate to={next} replace />;
  }

  function submit(event: FormEvent) {
    event.preventDefault();
    if (!password) return;
    login.mutate(password, {
      onSuccess: () => navigate(next, { replace: true }),
    });
  }

  return (
    <div className={styles.page}>
      <div className={`card ${styles.card}`}>
        <div className={styles.brandRow}>
          <span className={styles.logo} aria-hidden="true">
            <HardDrives size={24} weight="duotone" />
          </span>
          <div>
            <h1 className={styles.title}>Homelab Atlas</h1>
            <p className="muted small">Inventory, presence and SSH forwards — one local hub</p>
          </div>
        </div>

        <form onSubmit={submit} className={styles.form}>
          <div className="field">
            <label className="label" htmlFor="password">
              Admin password
            </label>
            <div className={styles.passwordRow}>
              <input
                id="password"
                className="input"
                type={show ? "text" : "password"}
                value={password}
                onChange={(event) => setPassword(event.target.value)}
                autoComplete="current-password"
                autoFocus
                required
                aria-describedby="password-note"
              />
              <button
                type="button"
                className="btn btnSm"
                onClick={() => setShow((value) => !value)}
                aria-label={show ? "Hide password" : "Show password"}
                aria-pressed={show}
              >
                {show ? <EyeSlash size={16} /> : <Eye size={16} />}
              </button>
            </div>
          </div>

          {login.error ? (
            <div className="errorBox" role="alert">
              {describeError(login.error)}
            </div>
          ) : null}

          <button type="submit" className="btn btnPrimary" disabled={login.isPending || !password}>
            {login.isPending ? "Signing in…" : "Sign in"}
          </button>
        </form>

        <p id="password-note" className={styles.note}>
          Loopback only — reach this through an SSH tunnel. There is no public listener.
        </p>
      </div>
      <p className={styles.foot}>No public listener. The hub binds 127.0.0.1 only.</p>
    </div>
  );
}
