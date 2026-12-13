import {
  ClipboardText,
  Desktop,
  Flask,
  HardDrives,
  Pulse,
  SignOut,
  ArrowsLeftRight,
} from "@phosphor-icons/react";
import { NavLink, Outlet, useLocation, useNavigate } from "react-router";
import { PRODUCED_AT, PRODUCED_BY, fmtDateTime } from "../lib/data/models";
import { LogoutButton } from "../features/auth/LogoutButton";
import { useLogout } from "../features/auth/useAuth";
import styles from "./Shell.module.css";

const NAV = [
  { to: "/", label: "Devices", icon: Desktop, end: true },
  { to: "/forwards", label: "Forwards", icon: ArrowsLeftRight, end: false },
  { to: "/collectors", label: "Collectors", icon: Pulse, end: false },
  { to: "/audit", label: "Audit", icon: ClipboardText, end: false },
  { to: "/lab", label: "Lab", icon: Flask, end: false },
];

function titleFor(pathname: string): string {
  if (pathname.startsWith("/devices/")) return "Device detail";
  if (pathname.startsWith("/forwards")) return "Forwards";
  if (pathname.startsWith("/collectors")) return "Collectors";
  if (pathname.startsWith("/audit")) return "Audit";
  if (pathname.startsWith("/lab")) return "Lab mode";
  return "Devices";
}

export function Shell() {
  const location = useLocation();
  const navigate = useNavigate();
  const logout = useLogout();
  const title = titleFor(location.pathname);

  function signOut() {
    logout.mutate(undefined, {
      onSettled: () => navigate("/login", { replace: true }),
    });
  }

  return (
    <div className={styles.shell}>
      <aside className={styles.sidebar} aria-label="Primary navigation">
        <div className={styles.brand}>
          <HardDrives size={22} weight="duotone" aria-hidden="true" />
          <div>
            <div className={styles.brandName}>Homelab Atlas</div>
            <div className={styles.brandSub}>inventory · presence · forwards</div>
          </div>
        </div>
        <nav className={styles.nav}>
          {NAV.map((item) => {
            const Icon = item.icon;
            return (
              <NavLink
                key={item.to}
                to={item.to}
                end={item.end}
                className={({ isActive }) =>
                  isActive ? `${styles.navLink} ${styles.navLinkActive}` : styles.navLink
                }
              >
                <Icon size={18} aria-hidden="true" />
                <span>{item.label}</span>
              </NavLink>
            );
          })}
        </nav>
        <div className={styles.sidebarFoot}>
          <span className="chip">loopback · 127.0.0.1</span>
        </div>
      </aside>

      <div className={styles.mainColumn}>
        <header className={styles.topbar}>
          <div>
            <div className={styles.topTitle}>{title}</div>
            <div className={styles.topSub}>Local-first operations console</div>
          </div>
          <div className={styles.topActions}>
            <span className="chip">
              <span className="dot dotOnline" aria-hidden="true" /> session live
            </span>
            <LogoutButton />
          </div>
        </header>

        <main className={styles.main}>
          <Outlet />
        </main>

        <footer className={styles.footer}>
          <span>
            Produced {fmtDateTime(PRODUCED_AT)} ({PRODUCED_AT}) by {PRODUCED_BY}
          </span>
          <span className={styles.footerMuted}>Homelab Atlas · local-first</span>
        </footer>
      </div>

      <nav className={styles.bottomNav} aria-label="Mobile navigation">
        {NAV.map((item) => {
          const Icon = item.icon;
          return (
            <NavLink
              key={item.to}
              to={item.to}
              end={item.end}
              className={({ isActive }) =>
                isActive ? `${styles.bottomLink} ${styles.bottomActive}` : styles.bottomLink
              }
            >
              <Icon size={20} aria-hidden="true" />
              <span>{item.label}</span>
            </NavLink>
          );
        })}
        <button
          type="button"
          className={styles.bottomLink}
          onClick={signOut}
          disabled={logout.isPending}
          aria-label="Sign out"
        >
          <SignOut size={20} aria-hidden="true" />
          <span>Sign out</span>
        </button>
      </nav>
    </div>
  );
}
