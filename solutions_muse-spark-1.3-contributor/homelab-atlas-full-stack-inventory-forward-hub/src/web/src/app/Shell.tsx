import { useEffect } from "react";
import { NavLink, Outlet, useLocation, useNavigate } from "react-router";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import {
  Broadcast,
  ClipboardText,
  Flask,
  Plugs,
  SignOut,
  SquaresFour,
} from "@phosphor-icons/react";
import { api, setCsrfToken } from "../lib/data/client";
import { formatOffset } from "../lib/data/models";
import { keys } from "../lib/query/keys";
import { useStatus } from "../lib/query/hooks";
import { Signoff } from "../components/Signoff";
import styles from "./Shell.module.css";

const NAV = [
  { to: "/", label: "Devices", icon: SquaresFour, end: true },
  { to: "/forwards", label: "Forwards", icon: Plugs, end: false },
  { to: "/collectors", label: "Collectors", icon: Broadcast, end: false },
  { to: "/audit", label: "Audit", icon: ClipboardText, end: false },
  { to: "/lab", label: "Lab", icon: Flask, end: false },
];

function pageMeta(pathname: string): { title: string; crumb: string } {
  if (pathname.startsWith("/devices/")) return { title: "Device detail", crumb: "Devices" };
  if (pathname.startsWith("/forwards")) return { title: "Forwards", crumb: "Operations" };
  if (pathname.startsWith("/collectors")) return { title: "Collectors", crumb: "Operations" };
  if (pathname.startsWith("/audit")) return { title: "Audit", crumb: "Operations" };
  if (pathname.startsWith("/lab")) return { title: "Lab", crumb: "Operations" };
  return { title: "Devices", crumb: "Operations" };
}

export function Shell() {
  const location = useLocation();
  const navigate = useNavigate();
  const queryClient = useQueryClient();
  const { data: status, isError } = useStatus();
  const meta = pageMeta(location.pathname);

  const logout = useMutation({
    mutationFn: () => api.post<null>("/auth/logout"),
    onSettled: () => {
      setCsrfToken(null);
      queryClient.setQueryData(keys.me, null);
      queryClient.clear();
      navigate("/login", { replace: true });
    },
  });

  useEffect(() => {
    document.title = `${meta.title} · Homelab Atlas`;
  }, [meta.title]);

  const seatsReady =
    status?.seats?.length === 2 && status.seats.every((seat) => seat.state === "ready");
  const offset = status?.demoClockOffsetSeconds ?? 0;

  return (
    <div className={styles.app}>
      <a href="#main-content" className={styles.skip}>
        Skip to content
      </a>
      <aside className={styles.sidebar} aria-label="Primary navigation">
        <NavLink to="/" className={styles.brand} aria-label="Homelab Atlas home">
          <span className={styles.brandMark} aria-hidden="true">
            <SquaresFour size={19} weight="fill" />
          </span>
          <span className={styles.brandText}>
            <strong>Homelab Atlas</strong>
            <small>local operations</small>
          </span>
        </NavLink>
        <nav className={styles.nav}>
          {NAV.map((item) => (
            <NavLink
              key={item.to}
              to={item.to}
              end={item.end}
              className={({ isActive }) => `${styles.navLink} ${isActive ? styles.active : ""}`}
            >
              <item.icon size={18} weight="regular" aria-hidden="true" />
              <span>{item.label}</span>
            </NavLink>
          ))}
        </nav>
        <div className={styles.sideFoot}>
          <div className={styles.seatState}>
            <span
              className={`${styles.seatDot} ${isError ? styles.seatBad : seatsReady ? styles.seatOk : styles.seatWarn}`}
              aria-hidden="true"
            />
            <span>{isError ? "API offline" : seatsReady ? "Seats ready" : "Seats starting"}</span>
          </div>
          <button
            type="button"
            className={styles.logout}
            onClick={() => logout.mutate()}
            disabled={logout.isPending}
          >
            <SignOut size={17} aria-hidden="true" />
            <span>{logout.isPending ? "Signing out…" : "Sign out"}</span>
          </button>
        </div>
      </aside>

      <div className={styles.main}>
        <header className={styles.topbar}>
          <div className={styles.titleBlock}>
            <span className={styles.crumb}>{meta.crumb}</span>
            <h1>{meta.title}</h1>
          </div>
          <div className={styles.topActions}>
            {offset ? (
              <span className={styles.clock} title="Demo clock offset applied to all computed times">
                {formatOffset(offset)}
              </span>
            ) : null}
            <span className={styles.version}>v{status?.appVersion ?? "—"}</span>
            <button
              type="button"
              className={styles.topLogout}
              onClick={() => logout.mutate()}
              aria-label="Sign out"
              title="Sign out"
            >
              <SignOut size={18} />
            </button>
          </div>
        </header>

        <main id="main-content" className={styles.content} tabIndex={-1}>
          <Outlet />
        </main>
      </div>
      <Signoff fixed />

      <nav className={styles.bottomNav} aria-label="Primary navigation">
        {NAV.map((item) => (
          <NavLink
            key={item.to}
            to={item.to}
            end={item.end}
            className={({ isActive }) => `${styles.bottomLink} ${isActive ? styles.bottomActive : ""}`}
          >
            <item.icon size={20} aria-hidden="true" />
            <span>{item.label}</span>
          </NavLink>
        ))}
      </nav>
    </div>
  );
}
