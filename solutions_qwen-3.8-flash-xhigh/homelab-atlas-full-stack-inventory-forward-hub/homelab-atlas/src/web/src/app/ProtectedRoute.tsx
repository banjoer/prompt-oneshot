import { Navigate, Outlet, useLocation } from "react-router";
import { useMe } from "../features/auth/useAuth";
import { Loading } from "../components/PageState";

export function ProtectedRoute() {
  const location = useLocation();
  const me = useMe();

  if (me.isLoading) {
    return (
      <div style={{ padding: 40 }}>
        <Loading label="Checking your session…" />
      </div>
    );
  }
  if (me.isError || !me.data?.authenticated) {
    const next = encodeURIComponent(location.pathname + location.search);
    return <Navigate to={`/login?next=${next}`} replace />;
  }
  return <Outlet />;
}
