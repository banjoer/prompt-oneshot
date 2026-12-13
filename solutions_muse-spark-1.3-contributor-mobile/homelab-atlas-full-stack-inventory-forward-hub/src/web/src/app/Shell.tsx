import { NavLink, Outlet, useLocation, useNavigate } from "react-router";
import { useQuery } from "@tanstack/react-query";
import {
  ArrowClockwise,
  ArrowsLeftRight,
  Broadcast,
  Flask,
  HardDrives,
  Scroll,
  SignOut,
} from "@phosphor-icons/react";
import { useAuth } from "../features/auth/AuthProvider";
import { fetchStatus } from "../lib/data/client";
import { queryKeys } from "../lib/query/keys";
import { queryClient } from "../lib/query/client";
import { useNow } from "../lib/hooks";
import { formatRelative } from "../lib/data/models";
import styles from "./Shell.module.css";

const NAV = [
  { to: "/", label: "Devices", icon: HardDrives, end: true },
  { to: "/forwards", label: "Forwards", icon: ArrowsLeftRight },
  { to: "/collectors", label: "Collectors", icon: Broadcast },
  { to: "/audit", label: "Audit", icon: Scroll },
  { to: "/lab", label: "Lab", icon: Flask },
];

const TITLES: Record<string, string> = {
  "/": "Devices",
  "/forwards": "Forwards",
  "/collectors": "Collectors",
  "/audit": "Audit",
  "/lab": "Lab",
};

export function Shell() {
  const { user, signOut } = useAuth();
  const location = useLocation();
  const navigate = useNavigate();
  const now = useNow(1000);
  const status = useQuery({
    queryKey: queryKeys.status,
    queryFn: fetchStatus,
    refetchInterval: 15_000,
  });

  const section =
    Object.entries(TITLES).find(([path]) =>
      path === "/" ? location.pathname === "/" : location.pathname.startsWith(path),
    )?.[1] || "Device";

  async function handleSignOut() {
    await signOut();
    queryClient.clear();
    navigate("/login", { replace: true });
  }

  return (
    <div className={styles.shell}>
      <aside className={styles.sidebar}>
        <div className={styles.brand}>
          <div className={styles.brandMark} aria-hidden="true">
            <span />
            <span />
            <span />
            <span />
          </div>
          <div>
            <div className={styles.brandName}>Homelab Atlas</div>
            <div className={styles.brandSub}>operations console</div>
          </div>
        </div>
        <nav className={styles.nav} aria-label="Primary">
          {NAV.map((item) => (
            <NavLink
              key={item.to}
              to={item.to}
              end={item.end}
              className={({ isActive }) => `${styles.navItem} ${isActive ? styles.active : ""}`}
            >
              <item.icon size={19} />
              <span>{item.label}</span>
            </NavLink>
          ))}
        </nav>
        <div className={styles.sidebarFoot}>
          <div className={styles.seatLine}>
            <span
              className="dot"
              data-tone={status.data ? "online" : status.isError ? "danger" : "unknown"}
            />
            <span>{status.data ? "API online" : status.isError ? "API offline" : "connecting…"}</span>
          </div>
          <div className={styles.sidebarMeta}>
            {status.data ? `v${status.data.appVersion}` : "loopback only"}
          </div>
          <div className={styles.sidebarMeta}>
            {status.dataUpdatedAt ? `checked ${formatRelative(new Date(status.dataUpdatedAt).toISOString(), now)}` : ""}
          </div>
        </div>
      </aside>

      <div className={styles.main}>
        <header className={styles.topbar}>
          <div className={styles.topbarLeft}>
            <span className={styles.mobileBrand}>Atlas</span>
            <span className={styles.section}>{section}</span>
            <span className={styles.crumbSep} aria-hidden="true">
              /
            </span>
            <span className={styles.user}>{user ?? "admin"}</span>
          </div>
          <div className={styles.topbarRight}>
            <button
              type="button"
              className={`btn btnGhost btnSm ${styles.refresh}`}
              onClick={() => {
                void queryClient.invalidateQueries();
              }}
              aria-label="Refresh all data"
            >
              <ArrowClockwise size={15} />
              <span className={styles.refreshLabel}>Refresh</span>
            </button>
            <button type="button" className="btn btnGhost btnSm" onClick={handleSignOut}>
              <SignOut size={15} />
              <span className={styles.signOutLabel}>Sign out</span>
            </button>
          </div>
        </header>

        <main className={styles.content}>
          <Outlet />
        </main>

        <footer className={styles.footer}>
          <span>Produced 2026-12-13 21:15 UTC by DeepSeek V4.1 Flash 1017</span>
        </footer>
      </div>

      <nav className={styles.bottomNav} aria-label="Primary mobile">
        {NAV.map((item) => (
          <NavLink
            key={item.to}
            to={item.to}
            end={item.end}
            className={({ isActive }) => `${styles.bottomItem} ${isActive ? styles.bottomActive : ""}`}
          >
            <item.icon size={21} />
            <span>{item.label}</span>
          </NavLink>
        ))}
      </nav>
    </div>
  );
}
