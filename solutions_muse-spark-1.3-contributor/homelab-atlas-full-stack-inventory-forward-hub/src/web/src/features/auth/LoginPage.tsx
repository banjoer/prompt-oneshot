import { useState, type FormEvent } from "react";
import { Navigate, useLocation, useNavigate } from "react-router";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { Eye, EyeSlash, PlugsConnected, SquaresFour, WarningCircle } from "@phosphor-icons/react";
import { api, isProblemError, setCsrfToken } from "../../lib/data/client";
import type { LoginResponse } from "../../lib/data/contracts";
import { keys } from "../../lib/query/keys";
import { useMe } from "../../lib/query/hooks";
import { Button } from "../../components/Button";
import { Signoff } from "../../components/Signoff";
import styles from "./LoginPage.module.css";

export function LoginPage() {
  const { data: me, isLoading } = useMe();
  const navigate = useNavigate();
  const location = useLocation();
  const queryClient = useQueryClient();
  const [password, setPassword] = useState("");
  const [visible, setVisible] = useState(false);
  const [problem, setProblem] = useState<string | null>(null);
  const from = (location.state as { from?: string } | null)?.from || "/";

  const login = useMutation({
    mutationFn: (value: string) => api.post<LoginResponse>("/auth/login", { password: value }),
    onSuccess: (data) => {
      setCsrfToken(data.csrfToken);
      queryClient.setQueryData(keys.me, {
        authenticated: true,
        user: data.user,
        csrfToken: data.csrfToken,
      });
      navigate(from, { replace: true });
    },
    onError: (error) => {
      if (isProblemError(error)) {
        setProblem(error.problem.detail);
      } else {
        setProblem("The hub could not be reached. Is the supervisor running?");
      }
    },
  });

  if (isLoading) {
    return (
      <div className={styles.screen}>
        <div className={styles.loading} role="status" aria-live="polite">
          Checking session…
        </div>
      </div>
    );
  }

  if (me?.authenticated) {
    return <Navigate to={from} replace />;
  }

  function submit(event: FormEvent) {
    event.preventDefault();
    setProblem(null);
    if (!password) {
      setProblem("Enter the admin password.");
      return;
    }
    login.mutate(password);
  }

  return (
    <div className={styles.screen}>
      <main className={styles.card}>
        <div className={styles.brand}>
          <span className={styles.mark} aria-hidden="true">
            <SquaresFour size={22} weight="fill" />
          </span>
          <div>
            <p className={styles.eyebrow}>Local operations console</p>
            <h1>Homelab Atlas</h1>
          </div>
        </div>
        <p className={styles.lede}>
          Every device, every address, and every SSH forward — one calm list.
        </p>

        <form onSubmit={submit} className={styles.form}>
          <label htmlFor="password">Admin password</label>
          <div className={styles.field}>
            <input
              id="password"
              name="password"
              type={visible ? "text" : "password"}
              value={password}
              onChange={(event) => {
                setPassword(event.target.value);
                setProblem(null);
              }}
              autoComplete="current-password"
              autoFocus
              spellCheck={false}
              aria-invalid={problem ? true : undefined}
              aria-describedby={problem ? "login-problem" : undefined}
              placeholder="Enter password"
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

          {problem ? (
            <div className={styles.problem} id="login-problem" role="alert">
              <WarningCircle size={17} aria-hidden="true" />
              <span>{problem}</span>
            </div>
          ) : (
            <div className={styles.problemSpace} aria-hidden="true" />
          )}

          <Button type="submit" variant="primary" loading={login.isPending} className={styles.submit}>
            Sign in
          </Button>
        </form>

        <div className={styles.note}>
          <PlugsConnected size={17} aria-hidden="true" />
          <p>
            Loopback only — reach this console through an SSH tunnel to{" "}
            <code>127.0.0.1:8742</code>. The session lasts 12 hours.
          </p>
        </div>
      </main>
      <Signoff />
    </div>
  );
}
