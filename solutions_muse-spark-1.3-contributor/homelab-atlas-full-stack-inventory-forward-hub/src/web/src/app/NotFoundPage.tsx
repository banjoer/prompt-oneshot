import { Link } from "react-router";
import { EmptyState } from "../components/PageState";
import { Button } from "../components/Button";

export function NotFoundPage() {
  return (
    <EmptyState
      title="This route does not exist"
      detail="The console only has Devices, Forwards, Collectors, Audit, Lab, and a login page."
      action={
        <Link to="/">
          <Button>Back to devices</Button>
        </Link>
      }
    />
  );
}
