import { Route, Routes } from "react-router";

import { DevicesPage } from "../features/devices/DevicesPage";
import { DeviceDetailPage } from "../features/devices/DeviceDetailPage";
import { ForwardsPage } from "../features/forwards/ForwardsPage";
import { CollectorsPage } from "../features/collectors/CollectorsPage";
import { AuditPage } from "../features/audit/AuditPage";
import { LabPage } from "../features/lab/LabPage";
import { LoginPage } from "../features/auth/LoginPage";
import { ProtectedRoute } from "./ProtectedRoute";
import { Shell } from "./Shell";

function NotFound() {
  return (
    <div className="page">
      <div className="page-head">
        <div>
          <h1>Not found</h1>
          <p>This route does not exist in the atlas.</p>
        </div>
      </div>
      <a className="btn" href="/">
        Back to devices
      </a>
    </div>
  );
}

export function AppRoutes() {
  return (
    <Routes>
      <Route path="/login" element={<LoginPage />} />
      <Route element={<ProtectedRoute />}>
        <Route element={<Shell />}>
          <Route index element={<DevicesPage />} />
          <Route path="devices/:id" element={<DeviceDetailPage />} />
          <Route path="forwards" element={<ForwardsPage />} />
          <Route path="collectors" element={<CollectorsPage />} />
          <Route path="audit" element={<AuditPage />} />
          <Route path="lab" element={<LabPage />} />
          <Route path="*" element={<NotFound />} />
        </Route>
      </Route>
    </Routes>
  );
}
