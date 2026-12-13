import { useEffect, useMemo, useState } from "react";
import { Link } from "react-router";
import { useQuery } from "@tanstack/react-query";
import {
  ArrowClockwise,
  ArrowsLeftRight,
  MagnifyingGlass,
  Plugs,
  Plus,
  WifiSlash,
} from "@phosphor-icons/react";

import { api } from "../../lib/data/client";
import type { DeviceSummary } from "../../lib/data/contracts";
import { relativeTime, kindLabel, stateTone } from "../../lib/data/models";
import { keys } from "../../lib/query/keys";
import { useClockOffset } from "../../lib/query/hooks";
import { StateDot } from "../../components/StateChip";
import { NewForwardModal } from "../forwards/NewForwardModal";
import styles from "./DevicesPage.module.css";

const STATES = ["all", "online", "offline", "unknown"] as const;
const SEGMENTS = [
  { value: "", label: "All segments" },
  { value: "home", label: "Home" },
  { value: "vps", label: "VPS" },
  { value: "other", label: "Other" },
];
const KINDS = [
  { value: "", label: "All kinds" },
  { value: "server", label: "Server" },
  { value: "laptop", label: "Laptop" },
  { value: "phone", label: "Phone" },
  { value: "printer", label: "Printer" },
  { value: "shelly", label: "Shelly" },
  { value: "iot", label: "IoT" },
  { value: "vps", label: "VPS" },
  { value: "other", label: "Other" },
  { value: "unknown", label: "Unknown" },
];
const SORTS = [
  { value: "last_seen", label: "Last seen" },
  { value: "name", label: "Name" },
  { value: "state", label: "State" },
];

export function DevicesPage() {
  const [q, setQ] = useState("");
  const [state, setState] = useState<(typeof STATES)[number]>("all");
  const [segment, setSegment] = useState("");
  const [kind, setKind] = useState("");
  const [sort, setSort] = useState("last_seen");
  const [newForwardOpen, setNewForwardOpen] = useState(false);
  const [clock, setClock] = useState(0);
  const offset = useClockOffset();

  useEffect(() => {
    const timer = window.setInterval(() => setClock(Date.now()), 1000);
    return () => window.clearInterval(timer);
  }, []);

  const filters = useMemo(
    () => ({
      q: q.trim() || undefined,
      state: state === "all" ? undefined : state,
      segment: segment || undefined,
      kind: kind || undefined,
      sort,
      limit: 200,
    }),
    [q, state, segment, kind, sort],
  );

  const statusQuery = useQuery({
    queryKey: keys.status,
    queryFn: api.status,
    refetchInterval: 15_000,
  });
  const collectorsQuery = useQuery({
    queryKey: keys.collectors,
    queryFn: api.collectors,
    refetchInterval: 15_000,
  });
  const devicesQuery = useQuery({
    queryKey: keys.devices(filters),
    queryFn: () => api.devices(filters),
    refetchInterval: newForwardOpen ? false : 15_000,
    placeholderData: (previous) => previous,
  });

  const items = devicesQuery.data?.items ?? [];
  const counts = statusQuery.data?.counts;
  const banner = collectorsQuery.data?.banner;
  const unknown = items.filter(
    (device) => !device.ignored && (device.needsReview || device.kind === "unknown"),
  );
  const updatedSeconds = devicesQuery.dataUpdatedAt
    ? Math.max(0, Math.floor((clock - devicesQuery.dataUpdatedAt) / 1000))
    : null;
  const error = devicesQuery.error as Error | null;
  const hasFilters = Boolean(q || state !== "all" || segment || kind);

  const clearFilters = () => {
    setQ("");
    setState("all");
    setSegment("");
    setKind("");
    setSort("last_seen");
  };

  return (
    <div className="page">
      <header className="page-head">
        <div>
          <h1>Devices — every device, one list</h1>
          <p>
            Presence from observations, never optimistic. {items.length} shown
            {devicesQuery.data?.nextCursor ? " (first 200)" : ""}.
          </p>
        </div>
        <div className="toolbar">
          <span className="muted small" aria-live="polite">
            {updatedSeconds === null ? "Loading…" : `Updated ${updatedSeconds}s ago`}
          </span>
          <button
            type="button"
            className="btn btn-sm"
            onClick={() => void devicesQuery.refetch()}
            disabled={devicesQuery.isFetching}
          >
            <ArrowClockwise size={15} />
            Refresh
          </button>
          <button
            type="button"
            className="btn btn-sm btn-primary"
            onClick={() => setNewForwardOpen(true)}
          >
            <Plus size={15} />
            New forward
          </button>
        </div>
      </header>

      {banner ? (
        <div className="banner" role="status">
          <WifiSlash size={18} aria-hidden="true" />
          <div>
            <strong>Home collector degraded.</strong> {banner.message}{" "}
            <Link to="/collectors">Open collectors</Link>
          </div>
        </div>
      ) : null}

      <section className="stat-grid" aria-label="Summary">
        <SummaryCard label="Online" value={counts?.online} tone="online" />
        <SummaryCard label="Offline" value={counts?.offline} tone="offline" />
        <SummaryCard label="Unknown" value={counts?.unknown} tone="unknown" />
        <SummaryCard label="Active forwards" value={counts?.activeForwards} tone="accent" />
      </section>

      <section className="card card-pad">
        <div className="toolbar">
          <div className="grow">
            <label className="sr-only" htmlFor="device-search">
              Search devices
            </label>
            <div className={styles.searchWrap}>
              <MagnifyingGlass size={16} aria-hidden="true" />
              <input
                id="device-search"
                className="input"
                placeholder="Search name, IP, MAC or notes…"
                value={q}
                onChange={(event) => setQ(event.target.value)}
              />
            </div>
          </div>
          <div className={styles.stateChips} role="group" aria-label="Filter by state">
            {STATES.map((value) => (
              <button
                key={value}
                type="button"
                className={`${styles.chipButton} ${state === value ? styles.chipActive : ""}`}
                aria-pressed={state === value}
                onClick={() => setState(value)}
              >
                {value}
              </button>
            ))}
          </div>
          <label className="sr-only" htmlFor="segment-filter">
            Segment
          </label>
          <select
            id="segment-filter"
            className="select"
            style={{ width: "auto" }}
            value={segment}
            onChange={(event) => setSegment(event.target.value)}
          >
            {SEGMENTS.map((option) => (
              <option key={option.value} value={option.value}>
                {option.label}
              </option>
            ))}
          </select>
          <label className="sr-only" htmlFor="kind-filter">
            Kind
          </label>
          <select
            id="kind-filter"
            className="select"
            style={{ width: "auto" }}
            value={kind}
            onChange={(event) => setKind(event.target.value)}
          >
            {KINDS.map((option) => (
              <option key={option.value} value={option.value}>
                {option.label}
              </option>
            ))}
          </select>
          <label className="sr-only" htmlFor="sort-filter">
            Sort
          </label>
          <select
            id="sort-filter"
            className="select"
            style={{ width: "auto" }}
            value={sort}
            onChange={(event) => setSort(event.target.value)}
          >
            {SORTS.map((option) => (
              <option key={option.value} value={option.value}>
                {option.label}
              </option>
            ))}
          </select>
          {hasFilters ? (
            <button type="button" className="btn btn-sm btn-ghost" onClick={clearFilters}>
              Clear
            </button>
          ) : null}
        </div>
      </section>

      {devicesQuery.isLoading ? (
        <div className="card card-pad" aria-busy="true">
          <div className="loading">Loading devices…</div>
          <div className={styles.skeletons}>
            {Array.from({ length: 6 }).map((_, index) => (
              <div className="skeleton" key={index} style={{ height: 34 }} />
            ))}
          </div>
        </div>
      ) : error ? (
        <div className="error-state" role="alert">
          <p>{error.message}</p>
          <button type="button" className="btn" onClick={() => void devicesQuery.refetch()}>
            Try again
          </button>
        </div>
      ) : items.length === 0 ? (
        <div className="empty">
          <p>No devices match these filters.</p>
          {hasFilters ? (
            <button type="button" className="btn" style={{ marginTop: 10 }} onClick={clearFilters}>
              Clear filters
            </button>
          ) : null}
        </div>
      ) : (
        <>
          <div className={`table-wrap hide-mobile ${styles.table}`}>
            <table>
              <caption className="sr-only">Device inventory</caption>
              <thead>
                <tr>
                  <th scope="col">State</th>
                  <th scope="col">Name</th>
                  <th scope="col">Kind</th>
                  <th scope="col">Addresses</th>
                  <th scope="col">Segment</th>
                  <th scope="col">Last seen</th>
                  <th scope="col">Flags</th>
                  <th scope="col" style={{ textAlign: "right" }}>
                    Fwd
                  </th>
                </tr>
              </thead>
              <tbody>
                {items.map((device) => (
                  <DeviceRow key={device.id} device={device} offset={offset} />
                ))}
              </tbody>
            </table>
          </div>

          <div className={styles.mobileList}>
            {items.map((device) => (
              <DeviceCard key={device.id} device={device} offset={offset} />
            ))}
          </div>
        </>
      )}

      {unknown.length > 0 ? (
        <section className={styles.unknownSection} aria-labelledby="unknown-title">
          <div className="section-head">
            <h2 id="unknown-title">
              <Plugs size={18} aria-hidden="true" /> Unknown &amp; review
            </h2>
            <span className="muted small">{unknown.length} device(s)</span>
          </div>
          <div className={styles.unknownList}>
            {unknown.map((device) => (
              <Link key={device.id} to={`/devices/${device.id}`} className={styles.unknownItem}>
                <span className="mono">{device.interfaces[0]?.ip ?? device.name}</span>
                <span>{device.name}</span>
                <span className="chip chip-review">needs review</span>
              </Link>
            ))}
          </div>
        </section>
      ) : null}

      <p className="muted small">
        <ArrowsLeftRight size={13} aria-hidden="true" /> Forward counts come from declarations;
        listen status is read back from the lab adapter.
      </p>

      {newForwardOpen ? (
        <NewForwardModal devices={items} onClose={() => setNewForwardOpen(false)} />
      ) : null}
    </div>
  );
}

function SummaryCard({
  label,
  value,
  tone,
}: {
  label: string;
  value: number | undefined;
  tone: string;
}) {
  return (
    <div className="stat">
      <div className="stat-label">{label}</div>
      <div className="stat-value">
        {value === undefined ? "—" : value}
        {tone === "online" ? <span className="dot dot-online" style={{ marginLeft: 8 }} /> : null}
      </div>
    </div>
  );
}

function Flags({ device }: { device: DeviceSummary }) {
  return (
    <span className={styles.flags}>
      {device.intermittent ? <span className="chip chip-warn">intermittent</span> : null}
      {device.needsReview ? <span className="chip chip-review">review</span> : null}
      {device.ignored ? <span className="chip chip-offline">ignored</span> : null}
    </span>
  );
}

function DeviceRow({ device, offset }: { device: DeviceSummary; offset: number }) {
  return (
    <tr>
      <td>
        <span className={`chip ${stateTone(device.state)}`}>
          <StateDot state={device.state} />
          {device.state}
        </span>
      </td>
      <td>
        <Link className="row-link" to={`/devices/${device.id}`}>
          {device.name}
        </Link>
        <div className="muted small mono">{device.id}</div>
      </td>
      <td style={{ textTransform: "capitalize" }}>{kindLabel(device.kind)}</td>
      <td>
        <span className="ip-chips">
          {device.interfaces.length === 0 ? (
            <span className="muted small">no interfaces</span>
          ) : (
            device.interfaces.map((iface) => (
              <span className="ip-chip" key={iface.id} title={`${iface.type} · ${iface.source}`}>
                {iface.ip}
              </span>
            ))
          )}
        </span>
      </td>
      <td style={{ textTransform: "capitalize" }}>{device.segment}</td>
      <td className="nowrap">
        {relativeTime(device.lastSeen, offset)}
        <div className="muted small">{device.lastSeen ? "" : "no observations"}</div>
      </td>
      <td>
        <Flags device={device} />
      </td>
      <td style={{ textAlign: "right" }} className="mono">
        {device.forwardCount}
      </td>
    </tr>
  );
}

function DeviceCard({ device, offset }: { device: DeviceSummary; offset: number }) {
  return (
    <Link to={`/devices/${device.id}`} className={styles.deviceCard}>
      <div className={styles.cardTop}>
        <span className={`chip ${stateTone(device.state)}`}>
          <StateDot state={device.state} />
          {device.state}
        </span>
        <span className="muted small">{kindLabel(device.kind)}</span>
      </div>
      <div className={styles.cardName}>{device.name}</div>
      <div className="ip-chips">
        {device.interfaces.slice(0, 3).map((iface) => (
          <span className="ip-chip" key={iface.id}>
            {iface.ip}
          </span>
        ))}
      </div>
      <div className={styles.cardMeta}>
        <span>{device.segment}</span>
        <span>{relativeTime(device.lastSeen, offset)}</span>
        <span>{device.forwardCount} fwd</span>
      </div>
      <Flags device={device} />
    </Link>
  );
}
