import { useNavigate } from "react-router";
import { useLogout } from "./useAuth";
import { describeError } from "../../lib/data/client";

export function LogoutButton() {
  const logout = useLogout();
  const navigate = useNavigate();
  return (
    <>
      <button
        type="button"
        className="btn btnSm"
        onClick={() => {
          logout.mutate(undefined, {
            onSettled: () => navigate("/login", { replace: true }),
          });
        }}
        disabled={logout.isPending}
        title="Sign out"
      >
        {logout.isPending ? "Signing out…" : "Sign out"}
      </button>
      {logout.error ? <span className="small" role="alert">{describeError(logout.error)}</span> : null}
    </>
  );
}
