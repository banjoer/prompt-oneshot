import { Navigate, Outlet, useLocation } from "react-router";
import { useAuth } from "../features/auth/AuthProvider";
import { ErrorState, Spinner } from "../components/ui/Bits";
import { queryClient } from "../lib/query/client";

export function ProtectedRoute() {
  const auth = useAuth();
  const location = useLocation();

  if (auth.loading) {
    return (
      <div className="loadingPage" style={{ minHeight: "100vh" }}>
        <Spinner size={20} />
        <span>Opening the local library…</span>
      </div>
    );
  }

  if (auth.error) {
    return (
      <div style={{ maxWidth: 560, margin: "12vh auto", padding: 24 }}>
        <ErrorState
          title="Cannot reach Homelab Atlas"
          message={auth.error.message}
          action={
            <button
              type="button"
              className="btn btnSm"
              style={{ marginTop: 8 }}
              onClick={() => {
                void auth.refresh();
                void queryClient.invalidateQueries({ queryKey: ["auth"] });
              }}
            >
              Try again
            </button>
          }
        />
      </div>
    );
  }

  if (!auth.user) {
    return <Navigate to="/login" replace state={{ from: location }} />;
  }

  return <Outlet />;
}
