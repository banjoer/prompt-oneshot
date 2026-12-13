import { useEffect } from "react";
import { Navigate, Outlet, useLocation, useNavigate } from "react-router";
import { useQueryClient } from "@tanstack/react-query";
import { UNAUTHORIZED_EVENT, setCsrfToken } from "../lib/data/client";
import { keys } from "../lib/query/keys";
import { useMe } from "../lib/query/hooks";
import styles from "./ProtectedRoute.module.css";

export function ProtectedRoute() {
  const { data: me, isLoading } = useMe();
  const location = useLocation();
  const navigate = useNavigate();
  const queryClient = useQueryClient();

  useEffect(() => {
    const handler = () => {
      setCsrfToken(null);
      queryClient.setQueryData(keys.me, null);
      navigate("/login", {
        replace: true,
        state: { from: `${window.location.pathname}${window.location.search}` },
      });
    };
    window.addEventListener(UNAUTHORIZED_EVENT, handler);
    return () => window.removeEventListener(UNAUTHORIZED_EVENT, handler);
  }, [navigate, queryClient]);

  if (isLoading) {
    return (
      <div className={styles.splash} role="status" aria-live="polite">
        <span className={styles.mark} aria-hidden="true" />
        <span>Opening Homelab Atlas…</span>
      </div>
    );
  }

  if (!me?.authenticated) {
    return (
      <Navigate
        to="/login"
        replace
        state={{ from: `${location.pathname}${location.search}` }}
      />
    );
  }

  return <Outlet />;
}
