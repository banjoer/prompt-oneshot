import { isRouteErrorResponse, useRouteError } from "react-router";
import { ErrorState } from "../components/PageState";

export function RouteErrorPage() {
  const error = useRouteError();
  const readable = isRouteErrorResponse(error)
    ? new Error(`${error.status} ${error.statusText}`)
    : (error as Error);
  return (
    <div style={{ padding: 24 }}>
      <ErrorState error={readable} onRetry={() => window.location.reload()} />
    </div>
  );
}
