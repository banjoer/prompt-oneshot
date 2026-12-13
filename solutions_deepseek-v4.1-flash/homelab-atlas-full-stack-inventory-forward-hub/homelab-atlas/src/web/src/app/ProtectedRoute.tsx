import { Navigate, Outlet, useLocation } from "react-router";

import { useAuth } from "../features/auth/AuthProvider";

export function ProtectedRoute() {
  const auth = useAuth();
  const location = useLocation();

  if (!auth.ready) {
    return (
      <div className="loading" style={{ margin: 24 }}>
        Checking session…
      </div>
    );
  }

  if (auth.error) {
    return (
      <div className="error-state" style={{ margin: 24 }}>
        <p>{auth.error.message}</p>
        <button type="button" className="btn" onClick={auth.retry}>
          Retry
        </button>
      </div>
    );
  }

  if (!auth.authenticated) {
    const next = encodeURIComponent(location.pathname + location.search);
    return <Navigate to={`/login?next=${next}`} replace />;
  }

  return <Outlet />;
}
