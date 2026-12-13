import { useEffect, useMemo, useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { Link } from "react-router";
import {
  ArrowClockwise,
  MagnifyingGlass,
  Question,
  WarningCircle,
} from "@phosphor-icons/react";
import { api } from "../../lib/data/client";
import type {
  CollectorsResponse,
  DeviceListResponse,
  StatusResponse,
} from "../../lib/data/contracts";
import {
  KIND_OPTIONS,
  STATE_OPTIONS,
  dotClass,
  fmtDateTime,
  secondsAgo,
  stateClass,
} from "../../lib/data/models";
import { keys } from "../../lib/query/keys";
import { Empty, ErrorBox, Loading } from "../../components/PageState";
import styles from "./Dashboard.module.css";

const SEGMENTS = ["home", "vps", "other"] as const;
const SORTS = [
  { value: "last_seen", label: "Last seen" },
  { value: "name", label: "Name" },
  { value: "state", label: "State" },
];

export function DashboardPage() {
  const [q, setQ] = useState("");
  const [state, setState] = useState("");
  const [segment, setSegment] = useState("");
  const [kind, setKind] = useState("");
  const [sort, setSort] = useState("last_seen");
  const [now, setNow] = useState(Date.now());

  useEffect(() => {
    const timer = window.setInterval(() => setNow(Date.now()), 1000);
    return () => window.clearInterval(timer);
  }, []);

  const queryString = useMemo(() => {
    const params = new URLSearchParams();
    if (q.trim()) params.set("q", q.trim());
    if (state) params.set("state", state);
    if (segment) params.set("segment", segment);
    if (kind) params.set("kind", kind);
    params.set("sort", sort);
    params.set("limit", "200");
    return params.toString();
  }, [q, state, segment, kind, sort]);

  const devicesQuery = useQuery({
    queryKey: keys.devices(queryString),
    queryFn: () => api.get<DeviceListResponse>(`/devices?${queryString}`),
    refetchInterval: 15_000,
  });
  const statusQuery = useQuery({
    queryKey: keys.status,
    queryFn: () => api.get<StatusResponse>("/status"),
    refetchInterval: 15_000,
  });
  const collectorsQuery = useQuery({
    queryKey: keys.collectors,
    queryFn: () => api.get<CollectorsResponse>("/collectors"),
    refetchInterval: 15_000,
  });

  const items = devicesQuery.data?.items ?? [];
  const unknown = items.filter((device) => device.needsReview || device.kind === "unknown");
  const counts = statusQuery.data?.counts;
  const updatedAgo = devicesQuery.dataUpdatedAt
    ? secondsAgo(new Date(devicesQuery.dataUpdatedAt).toISOString(), now)
    : "never";
  const hasFilters = Boolean(q || state || segment || kind);

  function clearFilters() {
    setQ("");
    setState("");
    setSegment("");
    setKind("");
  }

  return (
    <div className="pageStack">
      <div className={styles.pageHead}>
        <div>
          <h1>Devices — every device, one list</h1>
          <p className="muted">
            One screen for everything you own: addresses, presence, segments and forward counts.
          </p>
        </div>
        <div className={styles.updated}>
          <span className="small muted">Updated {updatedAgo}</span>
          <button
            type="button"
            className="btn btnSm"
            onClick={() => devicesQuery.refetch()}
            disabled={devicesQuery.isFetching}
          >
            <ArrowClockwise size={14} aria-hidden="true" />
            {devicesQuery.isFetching ? "Refreshing…" : "Refresh"}
          </button>
        </div>
      </div>

      {collectorsQuery.data?.banner ? (
        <div className="noticeBox" role="status">
          {collectorsQuery.data.banner}
        </div>
      ) : null}

      <section className={styles.summaryGrid} aria-label="Summary">
        <SummaryCard label="Online" value={counts?.online ?? "—"} tone="online" />
        <SummaryCard label="Offline" value={counts?.offline ?? "—"} tone="offline" />
        <SummaryCard
          label="Unknown"
          value={counts?.unknown ?? "—"}
          tone="unknown"
          hint={counts ? `${counts.unknownDevices} unclaimed · ${counts.needsReview} to review` : undefined}
        />
        <SummaryCard
          label="Active forwards"
          value={counts?.activeForwards ?? "—"}
          tone="accent"
          hint={counts ? `${counts.forwards} declared in total` : undefined}
        />
      </section>

      <section className={`card ${styles.toolbar}`} aria-label="Filters">
        <div className={styles.searchRow}>
          <span className={styles.searchIcon} aria-hidden="true">
            <MagnifyingGlass size={16} />
          </span>
          <input
            className={`input ${styles.search}`}
            type="search"
            value={q}
            onChange={(event) => setQ(event.target.value)}
            placeholder="Search name, IP, MAC or notes"
            aria-label="Search devices"
          />
          <select
            className={`select ${styles.compact}`}
            value={sort}
            onChange={(event) => setSort(event.target.value)}
            aria-label="Sort devices"
          >
            {SORTS.map((option) => (
              <option key={option.value} value={option.value}>
                Sort: {option.label}
              </option>
            ))}
          </select>
        </div>

        <div className={styles.filterRow}>
          <FilterGroup label="State">
            <FilterChip active={!state} onClick={() => setState("")}>
              All
            </FilterChip>
            {STATE_OPTIONS.map((value) => (
              <FilterChip key={value} active={state === value} onClick={() => setState(value)}>
                {value}
              </FilterChip>
            ))}
          </FilterGroup>
          <FilterGroup label="Segment">
            <FilterChip active={!segment} onClick={() => setSegment("")}>
              All
            </FilterChip>
            {SEGMENTS.map((value) => (
              <FilterChip key={value} active={segment === value} onClick={() => setSegment(value)}>
                {value}
              </FilterChip>
            ))}
          </FilterGroup>
          <FilterGroup label="Kind">
            <select
              className={`select ${styles.compact}`}
              value={kind}
              onChange={(event) => setKind(event.target.value)}
              aria-label="Filter by kind"
            >
              <option value="">All kinds</option>
              {KIND_OPTIONS.map((value) => (
                <option key={value} value={value}>
                  {value}
                </option>
              ))}
            </select>
          </FilterGroup>
          {hasFilters ? (
            <button type="button" className="btn btnSm btnGhost" onClick={clearFilters}>
              Clear filters
            </button>
          ) : null}
        </div>
      </section>

      {devicesQuery.isLoading ? (
        <Loading label="Loading devices…" />
      ) : devicesQuery.isError ? (
        <ErrorBox error={devicesQuery.error} onRetry={() => devicesQuery.refetch()} />
      ) : items.length === 0 ? (
        <Empty title="No devices match" action={<button type="button" className="btn" onClick={clearFilters}>Clear filters</button>}>
          Try a different search, state, segment or kind.
        </Empty>
      ) : (
        <>
          <div className={`card ${styles.tableCard}`}>
            <div className="tableWrap">
              <table className="table">
                <thead>
                  <tr>
                    <th>Device</th>
                    <th>Kind</th>
                    <th>Addresses</th>
                    <th>Segment</th>
                    <th>Last seen</th>
                    <th>Flags</th>
                    <th style={{ textAlign: "right" }}>Forwards</th>
                  </tr>
                </thead>
                <tbody>
                  {items.map((device) => (
                    <tr key={device.id}>
                      <td>
                        <div className={styles.deviceCell}>
                          <span className={`dot ${dotClass(device.state)}`} aria-hidden="true" />
                          <div>
                            <Link to={`/devices/${device.id}`} className={styles.deviceName}>
                              {device.name}
                            </Link>
                            <div className="small muted">
                              {device.state}
                              {device.ignored ? " · ignored" : ""}
                            </div>
                          </div>
                        </div>
                      </td>
                      <td>
                        <span className="chip">{device.kind}</span>
                      </td>
                      <td>
                        <div className={styles.ipList}>
                          {device.interfaces.slice(0, 3).map((iface) => (
                            <span key={iface.id} className="chip chipMono">
                              {iface.ip}
                            </span>
                          ))}
                          {device.interfaces.length > 3 ? (
                            <span className="chip">+{device.interfaces.length - 3}</span>
                          ) : null}
                          {device.interfaces.length === 0 ? <span className="muted small">no addresses</span> : null}
                        </div>
                      </td>
                      <td>
                        <span className="chip">{device.segment}</span>
                      </td>
                      <td>
                        <div className="small">{secondsAgo(device.lastSeen, now)}</div>
                        <div className="small muted">{fmtDateTime(device.lastSeen)}</div>
                      </td>
                      <td>
                        <div className={styles.flags}>
                          {device.intermittent ? (
                            <span className="badge badgeWarn" title="Only cellular or SSH interfaces are fresh">
                              intermittent
                            </span>
                          ) : null}
                          {device.needsReview ? (
                            <span className="badge badgeWarn" title="Identity confidence below 100%">
                              <WarningCircle size={12} aria-hidden="true" /> review
                            </span>
                          ) : null}
                          {!device.intermittent && !device.needsReview ? (
                            <span className="muted small">—</span>
                          ) : null}
                        </div>
                      </td>
                      <td style={{ textAlign: "right" }}>
                        <span className="mono">{device.forwardCount}</span>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </div>

          <div className={styles.cardList} aria-label="Device cards">
            {items.map((device) => (
              <Link key={device.id} to={`/devices/${device.id}`} className={`card ${styles.deviceCard}`}>
                <div className={styles.cardTop}>
                  <div className={styles.deviceCell}>
                    <span className={`dot ${dotClass(device.state)}`} aria-hidden="true" />
                    <strong>{device.name}</strong>
                  </div>
                  <span className={`badge ${stateClass(device.state)}`}>{device.state}</span>
                </div>
                <div className={styles.ipList}>
                  {device.interfaces.map((iface) => (
                    <span key={iface.id} className="chip chipMono">
                      {iface.ip}
                    </span>
                  ))}
                  {device.interfaces.length === 0 ? <span className="muted small">no addresses</span> : null}
                </div>
                <div className={styles.cardMeta}>
                  <span className="chip">{device.kind}</span>
                  <span className="chip">{device.segment}</span>
                  <span className="small muted">{secondsAgo(device.lastSeen, now)}</span>
                  <span className="small muted">{device.forwardCount} fwd</span>
                </div>
                {device.intermittent || device.needsReview ? (
                  <div className={styles.flags}>
                    {device.intermittent ? <span className="badge badgeWarn">intermittent</span> : null}
                    {device.needsReview ? <span className="badge badgeWarn">review</span> : null}
                  </div>
                ) : null}
              </Link>
            ))}
          </div>
        </>
      )}

      <section className="pageStack" aria-label="Unknown devices">
        <div className="row" style={{ justifyContent: "space-between" }}>
          <h2>
            <Question size={16} aria-hidden="true" /> Unknown &amp; needs review
          </h2>
          <span className="small muted">{unknown.length} device(s)</span>
        </div>
        {unknown.length === 0 ? (
          <div className="empty">
            <p className="muted">Every device has a confident identity. Nothing waits for review.</p>
          </div>
        ) : (
          <div className={styles.unknownGrid}>
            {unknown.map((device) => (
              <Link key={device.id} to={`/devices/${device.id}`} className={`card ${styles.unknownCard}`}>
                <div className={styles.cardTop}>
                  <strong>{device.name}</strong>
                  <span className={`dot ${dotClass(device.state)}`} aria-hidden="true" />
                </div>
                <div className="small muted">
                  {device.kind} · {device.segment} · {device.interfaces.map((iface) => iface.ip).join(", ") || "no IP"}
                </div>
                <div className={styles.flags}>
                  <span className="badge badgeWarn">
                    {device.kind === "unknown" ? "unclaimed" : "low confidence"}
                  </span>
                  <span className="small muted">seen {secondsAgo(device.lastSeen, now)}</span>
                </div>
              </Link>
            ))}
          </div>
        )}
      </section>
    </div>
  );
}

function SummaryCard({
  label,
  value,
  tone,
  hint,
}: {
  label: string;
  value: number | string;
  tone: "online" | "offline" | "unknown" | "accent";
  hint?: string;
}) {
  return (
    <div className={`card ${styles.summaryCard}`}>
      <div className={styles.summaryLabel}>
        <span className={`dot ${tone === "online" ? "dotOnline" : tone === "offline" ? "dotOffline" : tone === "unknown" ? "dotUnknown" : ""}`} aria-hidden="true" />
        {label}
      </div>
      <div className={styles.summaryValue}>{value}</div>
      {hint ? <div className="small muted">{hint}</div> : null}
    </div>
  );
}

function FilterGroup({ label, children }: { label: string; children: React.ReactNode }) {
  return (
    <div className={styles.filterGroup}>
      <span className="label">{label}</span>
      <div className={styles.chipRow}>{children}</div>
    </div>
  );
}

function FilterChip({
  active,
  onClick,
  children,
}: {
  active: boolean;
  onClick: () => void;
  children: React.ReactNode;
}) {
  return (
    <button
      type="button"
      className={active ? `${styles.filterChip} ${styles.filterChipActive}` : styles.filterChip}
      onClick={onClick}
      aria-pressed={active}
    >
      {children}
    </button>
  );
}
