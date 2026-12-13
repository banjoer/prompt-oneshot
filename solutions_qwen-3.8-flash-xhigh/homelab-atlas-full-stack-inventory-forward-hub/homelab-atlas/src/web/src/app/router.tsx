import { createBrowserRouter, Navigate } from "react-router";
import { ProtectedRoute } from "./ProtectedRoute";
import { Shell } from "./Shell";
import { LoginPage } from "../features/auth/LoginPage";
import { DashboardPage } from "../features/devices/DashboardPage";
import { DeviceDetailPage } from "../features/devices/DeviceDetailPage";
import { ForwardsPage } from "../features/forwards/ForwardsPage";
import { CollectorsPage } from "../features/collectors/CollectorsPage";
import { AuditPage } from "../features/audit/AuditPage";
import { LabPage } from "../features/lab/LabPage";

export const router = createBrowserRouter([
  { path: "/login", element: <LoginPage /> },
  {
    element: <ProtectedRoute />,
    children: [
      {
        element: <Shell />,
        children: [
          { path: "/", element: <DashboardPage /> },
          { path: "/devices/:id", element: <DeviceDetailPage /> },
          { path: "/forwards", element: <ForwardsPage /> },
          { path: "/collectors", element: <CollectorsPage /> },
          { path: "/audit", element: <AuditPage /> },
          { path: "/lab", element: <LabPage /> },
        ],
      },
    ],
  },
  { path: "*", element: <Navigate to="/" replace /> },
]);
