import { Link, Navigate, Route, Routes } from "react-router";
import { Shell } from "./Shell";
import { ProtectedRoute } from "./ProtectedRoute";
import { LoginPage } from "../features/auth/LoginPage";
import { DashboardPage } from "../features/devices/DashboardPage";
import { DeviceDetailPage } from "../features/devices/DeviceDetailPage";
import { ForwardsPage } from "../features/forwards/ForwardsPage";
import { CollectorsPage } from "../features/collectors/CollectorsPage";
import { AuditPage } from "../features/audit/AuditPage";
import { LabPage } from "../features/lab/LabPage";
import { EmptyState } from "../components/ui/Bits";

function NotFoundPage() {
  return (
    <div className="page">
      <div className="panel">
        <EmptyState
          title="Page not found"
          description="That route does not exist in Homelab Atlas."
          action={
            <Link to="/" className="btn btnPrimary btnSm">
              Back to devices
            </Link>
          }
        />
      </div>
    </div>
  );
}

export function AppRoutes() {
  return (
    <Routes>
      <Route path="/login" element={<LoginPage />} />
      <Route element={<ProtectedRoute />}>
        <Route element={<Shell />}>
          <Route index element={<DashboardPage />} />
          <Route path="devices/:deviceId" element={<DeviceDetailPage />} />
          <Route path="forwards" element={<ForwardsPage />} />
          <Route path="collectors" element={<CollectorsPage />} />
          <Route path="audit" element={<AuditPage />} />
          <Route path="lab" element={<LabPage />} />
          <Route path="*" element={<NotFoundPage />} />
        </Route>
      </Route>
      <Route path="*" element={<Navigate to="/" replace />} />
    </Routes>
  );
}
