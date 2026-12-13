import { NavLink, Outlet, useNavigate } from "react-router";
import {
  ArrowsLeftRight,
  Broadcast,
  ClockCounterClockwise,
  Cube,
  Flask,
  SignOut,
  SquaresFour,
} from "@phosphor-icons/react";
import { useQuery } from "@tanstack/react-query";

import { api } from "../lib/data/client";
import { keys } from "../lib/query/keys";
import { useAuth } from "../features/auth/AuthProvider";
import styles from "./Shell.module.css";

const NAV = [
  { to: "/", label: "Devices", icon: SquaresFour, end: true },
  { to: "/forwards", label: "Forwards", icon: ArrowsLeftRight },
  { to: "/collectors", label: "Collectors", icon: Broadcast },
  { to: "/audit", label: "Audit", icon: ClockCounterClockwise },
  { to: "/lab", label: "Lab", icon: Flask },
];

function Brand() {
  return (
    <div className={styles.brand}>
      <span className={styles.brandMark} aria-hidden="true">
        <Cube size={20} weight="duotone" />
      </span>
      <span>
        <strong>Homelab Atlas</strong>
        <span className={styles.brandSub}>inventory · presence · forwards</span>
      </span>
    </div>
  );
}

export function Shell() {
  const auth = useAuth();
  const navigate = useNavigate();
  const status = useQuery({
    queryKey: keys.status,
    queryFn: api.status,
    refetchInterval: 15_000,
    retry: false,
  });

  const seats = status.data?.seats ?? [];
  const running = seats.filter((seat) => seat.status === "running").length;
  const healthy = Boolean(status.data?.online) && seats.length > 0 && running === seats.length;

  const logout = async () => {
    await auth.logout();
    navigate("/login", { replace: true });
  };

  return (
    <div className={styles.shell}>
      <aside className={styles.sidebar}>
        <Brand />
        <nav className={styles.nav} aria-label="Primary">
          {NAV.map((item) => {
            const Icon = item.icon;
            return (
              <NavLink
                key={item.to}
                to={item.to}
                end={item.end}
                className={({ isActive }) =>
                  `${styles.navLink}${isActive ? ` ${styles.navLinkActive}` : ""}`
                }
              >
                <Icon size={18} />
                <span>{item.label}</span>
              </NavLink>
            );
          })}
        </nav>
        <div className={styles.sidebarFoot}>
          <span className="mono">v1.0.0</span>
          <span>loopback only</span>
        </div>
      </aside>

      <div className={styles.main}>
        <header className={styles.topbar}>
          <div className={styles.mobileBrand}>
            <Brand />
          </div>
          <div className={styles.topMeta}>
            <span
              className={styles.health}
              title={status.data ? `Seats running: ${running}/${seats.length}` : "API offline"}
            >
              <span
                className={`dot ${
                  healthy ? "dot-online" : status.isError ? "dot-offline" : "dot-unknown"
                }`}
                aria-hidden="true"
              />
              <span className="hide-mobile">
                {status.isError
                  ? "API offline"
                  : status.data
                    ? `${running}/${seats.length} seats`
                    : "connecting…"}
              </span>
              <span className="sr-only">Supervisor health</span>
            </span>
            <span className={`${styles.user} hide-mobile`}>{auth.user ?? "admin"}</span>
            <button type="button" className="btn btn-sm btn-ghost" onClick={logout}>
              <SignOut size={16} />
              Log out
            </button>
          </div>
        </header>

        <main className={styles.content}>
          <Outlet />
        </main>

        <footer className={styles.signoff}>
          Produced 2026-12-13 20:23 UTC by <strong>DeepSeek V4.1 Flash (opencode)</strong>.
        </footer>
      </div>

      <nav className={styles.bottomNav} aria-label="Primary">
        {NAV.map((item) => {
          const Icon = item.icon;
          return (
            <NavLink
              key={item.to}
              to={item.to}
              end={item.end}
              className={({ isActive }) =>
                `${styles.bottomLink}${isActive ? ` ${styles.bottomLinkActive}` : ""}`
              }
            >
              <Icon size={21} />
              <span>{item.label}</span>
            </NavLink>
          );
        })}
      </nav>
    </div>
  );
}
