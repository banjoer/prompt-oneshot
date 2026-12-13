import { useState } from "react";
import { Link, useNavigate } from "react-router";
import { useQuery } from "@tanstack/react-query";
import {
  ArrowClockwise,
  MagnifyingGlass,
  WarningCircle,
  WifiSlash,
} from "@phosphor-icons/react";
import { fetchCollectors, fetchDevices, fetchStatus } from "../../lib/data/client";
import type { DeviceKind, DeviceSummary } from "../../lib/data/contracts";
import {
  formatRelative,
  KIND_LABEL,
  plural,
  STATE_TONE,
} from "../../lib/data/models";
import { queryKeys } from "../../lib/query/keys";
import { useDebounced, useModalAwareInterval, useNow } from "../../lib/hooks";
import { EmptyState, ErrorState, Spinner } from "../../components/ui/Bits";
import styles from "./DashboardPage.module.css";

const STATE_FILTERS = [
  { value: "", label: "All" },
  { value: "online", label: "Online" },
  { value: "offline", label: "Offline" },
  { value: "unknown", label: "Unknown" },
];

const KINDS: DeviceKind[] = [
  "server",
  "laptop",
  "phone",
  "printer",
  "vps",
  "shelly",
  "iot",
  "other",
  "unknown",
];

export function DashboardPage() {
  const navigate = useNavigate();
  const [search, setSearch] = useState("");
  const [state, setState] = useState("");
  const [segment, setSegment] = useState("");
  const [kind, setKind] = useState("");
  const [sort, setSort] = useState("last_seen");
  const q = useDebounced(search, 250);
  const now = useNow(1000);
  const interval = useModalAwareInterval(15_000);

  const filters = { q, state, segment, kind, sort };
  const devices = useQuery({
    queryKey: queryKeys.devices(filters),
    queryFn: () => fetchDevices({ ...filters, limit: 200 }),
    refetchInterval: interval,
  });
  const status = useQuery({
    queryKey: queryKeys.status,
    queryFn: fetchStatus,
    refetchInterval: interval,
  });
  const collectors = useQuery({
    queryKey: queryKeys.collectors,
    queryFn: fetchCollectors,
    refetchInterval: interval,
  });

  const counts = status.data?.counts;
  const banner = collectors.data?.banner;
  const updated = devices.dataUpdatedAt
    ? formatRelative(new Date(devices.dataUpdatedAt).toISOString(), now)
    : "—";

  function clearFilters() {
    setSearch("");
    setState("");
    setSegment("");
    setKind("");
  }

  return (
    <div className="page">
      <header className="pageHeader">
        <div>
          <div className="pageEyebrow">Dashboard</div>
          <h1 className="pageTitle">Devices — every device, one list</h1>
          <p className="pageSubtitle">
            {devices.data
              ? `${plural(devices.data.total, "device")} · identity, presence and forward reachability at a glance`
              : "Identity, presence and forward reachability at a glance"}
          </p>
        </div>
        <div className={styles.updated}>
          <span className={styles.updatedText}>
            {devices.isFetching ? <Spinner size={13} /> : null}
            Updated {updated}
          </span>
          <button
            type="button"
            className="btn btnSm"
            onClick={() => {
              void devices.refetch();
              void status.refetch();
              void collectors.refetch();
            }}
          >
            <ArrowClockwise size={14} />
            Refresh
          </button>
        </div>
      </header>

      {banner?.visible ? (
        <div className="warnBox" role="status">
          <WarningCircle size={18} style={{ flex: "none", marginTop: 1 }} />
          <span>
            {banner.message}.{" "}
            <Link to="/collectors" className={styles.inlineLink}>
              Open collectors
            </Link>
          </span>
        </div>
      ) : null}

      <section className={styles.summary} aria-label="Fleet summary">
        <SummaryCard
          tone="online"
          label="Online"
          value={counts?.online}
          hint="seen within 5 minutes"
        />
        <SummaryCard
          tone="offline"
          label="Offline"
          value={counts?.offline}
          hint="stale or silent"
        />
        <SummaryCard
          tone="unknown"
          label="Unknown"
          value={counts?.unknown}
          hint="no interfaces yet"
        />
        <SummaryCard
          tone="accent"
          label="Active forwards"
          value={counts?.activeForwards}
          hint={
            counts ? `${counts.forwards} declared · ${counts.unknownListeners} unknown listeners` : ""
          }
        />
      </section>

      <section className={styles.toolbar} aria-label="Find devices">
        <div className="search">
          <MagnifyingGlass size={17} className="searchIcon" />
          <label className="srOnly" htmlFor="device-search">
            Search devices by name, IP, MAC or notes
          </label>
          <input
            id="device-search"
            className="input"
            placeholder="Search name, IP, MAC or notes…"
            value={search}
            onChange={(event) => setSearch(event.target.value)}
            type="search"
          />
        </div>
        <div className={styles.filters} role="group" aria-label="State filter">
          {STATE_FILTERS.map((filter) => (
            <button
              key={filter.value}
              type="button"
              className={`${styles.filterChip} ${state === filter.value ? styles.filterActive : ""}`}
              aria-pressed={state === filter.value}
              onClick={() => setState(filter.value)}
            >
              {filter.value ? (
                <span
                  className="dot"
                  data-tone={STATE_TONE[filter.value as "online" | "offline" | "unknown"]}
                  aria-hidden="true"
                />
              ) : null}
              {filter.label}
            </button>
          ))}
        </div>
        <label className={styles.select}>
          <span>Segment</span>
          <select
            className="select"
            value={segment}
            onChange={(event) => setSegment(event.target.value)}
          >
            <option value="">All</option>
            <option value="home">Home</option>
            <option value="vps">VPS</option>
            <option value="other">Other</option>
          </select>
        </label>
        <label className={styles.select}>
          <span>Kind</span>
          <select className="select" value={kind} onChange={(event) => setKind(event.target.value)}>
            <option value="">All</option>
            {KINDS.map((value) => (
              <option key={value} value={value}>
                {KIND_LABEL[value]}
              </option>
            ))}
          </select>
        </label>
        <label className={styles.select}>
          <span>Sort</span>
          <select className="select" value={sort} onChange={(event) => setSort(event.target.value)}>
            <option value="last_seen">Last seen</option>
            <option value="name">Name</option>
            <option value="state">State</option>
          </select>
        </label>
      </section>

      <section className="panel">
        {devices.isPending ? (
          <div className={styles.skeletonTable} aria-busy="true" aria-label="Loading devices">
            {Array.from({ length: 9 }).map((_, index) => (
              <div key={index} className={styles.skeletonRow}>
                <span className="skeleton" style={{ width: 70, height: 12 }} />
                <span className="skeleton" style={{ width: 160, height: 14 }} />
                <span className="skeleton" style={{ width: 180, height: 14 }} />
                <span className="skeleton" style={{ width: 90, height: 12 }} />
              </div>
            ))}
          </div>
        ) : devices.isError ? (
          <div className="panelBody">
            <ErrorState
              title="Could not load devices"
              message={(devices.error as Error).message}
              action={
                <button type="button" className="btn btnSm" onClick={() => void devices.refetch()}>
                  Try again
                </button>
              }
            />
          </div>
        ) : devices.data.items.length === 0 ? (
          <EmptyState
            icon={<WifiSlash size={20} />}
            title="No devices match these filters"
            description="Clear the search and filters, or run the canned home scan from Lab mode."
            action={
              <div className="inline">
                <button type="button" className="btn btnSm" onClick={clearFilters}>
                  Clear filters
                </button>
                <Link className="btn btnSm btnPrimary" to="/lab">
                  Open Lab
                </Link>
              </div>
            }
          />
        ) : (
          <>
            <div className={styles.desktopTable}>
              <div className="tableWrap">
                <table className="table">
                  <thead>
                    <tr>
                      <th>State</th>
                      <th>Device</th>
                      <th>Kind</th>
                      <th>Addresses</th>
                      <th>Segment</th>
                      <th>Last seen</th>
                      <th>Flags</th>
                      <th className="num">Forwards</th>
                    </tr>
                  </thead>
                  <tbody>
                    {devices.data.items.map((device) => (
                      <tr
                        key={device.id}
                        className="rowLink"
                        tabIndex={0}
                        role="link"
                        aria-label={`Open ${device.name}`}
                        onClick={() => navigate(`/devices/${device.id}`)}
                        onKeyDown={(event) => {
                          if (event.key === "Enter" || event.key === " ") {
                            event.preventDefault();
                            navigate(`/devices/${device.id}`);
                          }
                        }}
                      >
                        <td>
                          <span className="inline">
                            <span className="dot" data-tone={STATE_TONE[device.state]} />
                            <span className={styles.stateText}>{device.state}</span>
                          </span>
                        </td>
                        <td>
                          <div className={styles.deviceCell}>
                            <Link
                              to={`/devices/${device.id}`}
                              className={styles.deviceName}
                              onClick={(event) => event.stopPropagation()}
                            >
                              {device.name}
                            </Link>
                            <span className={styles.deviceId}>{device.id}</span>
                          </div>
                        </td>
                        <td>
                          <span className={styles.kind}>{KIND_LABEL[device.kind]}</span>
                        </td>
                        <td>
                          <div className="monoList">
                            {device.interfaces.map((iface) => (
                              <span key={iface.id} className="monoChip">
                                {iface.ip}
                              </span>
                            ))}
                          </div>
                        </td>
                        <td>
                          <span className="chip" data-tone="muted">
                            {device.segment}
                          </span>
                        </td>
                        <td>
                          <span title={device.lastSeen}>{formatRelative(device.lastSeen, now)}</span>
                        </td>
                        <td>
                          <div className={styles.flags}>
                            {device.intermittent ? (
                              <span className="chip" data-tone="warn">
                                intermittent
                              </span>
                            ) : null}
                            {device.needsReview ? (
                              <span className="chip" data-tone="accent">
                                review
                              </span>
                            ) : null}
                            {device.ignored ? (
                              <span className="chip" data-tone="muted">
                                ignored
                              </span>
                            ) : null}
                            {!device.intermittent && !device.needsReview && !device.ignored ? (
                              <span className="muted">—</span>
                            ) : null}
                          </div>
                        </td>
                        <td className="num">
                          {device.forwardCount ? (
                            <span className="chip" data-tone="accent">
                              {device.forwardCount}
                            </span>
                          ) : (
                            <span className="muted">—</span>
                          )}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </div>

            <div className={styles.mobileCards}>
              {devices.data.items.map((device) => (
                <DeviceCard key={device.id} device={device} now={now} />
              ))}
            </div>
          </>
        )}
      </section>

      {devices.data && devices.data.items.length > 0 ? (
        <div className={styles.footnote}>
          <span>
            Showing {devices.data.items.length} of {devices.data.total} matching devices
          </span>
          <span>Auto-refresh every 15s · pauses while a dialog is open</span>
        </div>
      ) : null}
    </div>
  );
}

function SummaryCard({
  label,
  value,
  hint,
  tone,
}: {
  label: string;
  value: number | undefined;
  hint: string;
  tone: "online" | "offline" | "unknown" | "accent";
}) {
  return (
    <div className={styles.summaryCard}>
      <div className={styles.summaryTop}>
        <span className="dot" data-tone={tone} aria-hidden="true" />
        <span className={styles.summaryLabel}>{label}</span>
      </div>
      <div className={styles.summaryValue}>{value ?? "—"}</div>
      <div className={styles.summaryHint}>{hint}</div>
    </div>
  );
}

function DeviceCard({ device, now }: { device: DeviceSummary; now: number }) {
  return (
    <Link to={`/devices/${device.id}`} className={styles.card}>
      <div className={styles.cardTop}>
        <div className={styles.cardNameRow}>
          <span className="dot" data-tone={STATE_TONE[device.state]} />
          <span className={styles.cardName}>{device.name}</span>
        </div>
        <span className="chip" data-tone="muted">
          {KIND_LABEL[device.kind]}
        </span>
      </div>
      <div className="monoList">
        {device.interfaces.length ? (
          device.interfaces.map((iface) => (
            <span key={iface.id} className="monoChip">
              {iface.ip}
            </span>
          ))
        ) : (
          <span className="muted">No interfaces</span>
        )}
      </div>
      <div className={styles.cardMeta}>
        <span>{device.state}</span>
        <span>·</span>
        <span>{device.segment}</span>
        <span>·</span>
        <span>{formatRelative(device.lastSeen, now)}</span>
        {device.forwardCount ? <span className={styles.cardForwards}>{device.forwardCount} fwd</span> : null}
      </div>
      {device.intermittent || device.needsReview || device.ignored ? (
        <div className={styles.flags}>
          {device.intermittent ? <span className="chip" data-tone="warn">intermittent</span> : null}
          {device.needsReview ? <span className="chip" data-tone="accent">review</span> : null}
          {device.ignored ? <span className="chip" data-tone="muted">ignored</span> : null}
        </div>
      ) : null}
    </Link>
  );
}
