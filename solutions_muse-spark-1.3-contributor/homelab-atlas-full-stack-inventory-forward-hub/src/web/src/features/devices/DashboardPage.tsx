import { useEffect, useMemo, useState, type ReactNode } from "react";
import { Link } from "react-router";
import { useQuery } from "@tanstack/react-query";
import {
  ArrowsClockwise,
  Broadcast,
  MagnifyingGlass,
  Plugs,
  Question,
  SquaresFour,
  WarningCircle,
  WifiHigh,
} from "@phosphor-icons/react";
import { api } from "../../lib/data/client";
import type {
  CollectorListResponse,
  DeviceListResponse,
  DeviceState,
  DeviceSummary,
} from "../../lib/data/contracts";
import {
  formatAge,
  formatTimestamp,
  kindLabel,
  segmentLabel,
  stateLabel,
} from "../../lib/data/models";
import { keys } from "../../lib/query/keys";
import { useStatus } from "../../lib/query/hooks";
import { Button } from "../../components/Button";
import { EmptyState, ErrorState, LoadingState } from "../../components/PageState";
import { StateDot, StatusPill } from "../../components/StatusPill";
import styles from "./DashboardPage.module.css";

const STATE_FILTERS: Array<{ value: string; label: string }> = [
  { value: "", label: "All" },
  { value: "online", label: "Online" },
  { value: "offline", label: "Offline" },
  { value: "unknown", label: "Unknown" },
];

const SEGMENT_FILTERS: Array<{ value: string; label: string }> = [
  { value: "", label: "All" },
  { value: "home", label: "Home" },
  { value: "vps", label: "VPS" },
  { value: "other", label: "Other" },
];

const KIND_OPTIONS = [
  "phone",
  "printer",
  "laptop",
  "server",
  "vps",
  "shelly",
  "iot",
  "other",
  "unknown",
];

export function DashboardPage() {
  const [search, setSearch] = useState("");
  const [query, setQuery] = useState("");
  const [state, setState] = useState("");
  const [segment, setSegment] = useState("");
  const [kind, setKind] = useState("");
  const [sort, setSort] = useState("last_seen");
  const { data: status } = useStatus();
  const offset = status?.demoClockOffsetSeconds ?? 0;

  useEffect(() => {
    const timer = window.setTimeout(() => setQuery(search.trim()), 250);
    return () => window.clearTimeout(timer);
  }, [search]);

  const params = useMemo(
    () => ({
      limit: "200",
      ...(query ? { q: query } : {}),
      ...(state ? { state } : {}),
      ...(segment ? { segment } : {}),
      ...(kind ? { kind } : {}),
      sort,
    }),
    [query, state, segment, kind, sort],
  );

  const devicesQuery = useQuery({
    queryKey: keys.devices(params),
    queryFn: () => {
      const searchParams = new URLSearchParams(params);
      return api.get<DeviceListResponse>(`/devices?${searchParams.toString()}`);
    },
    refetchInterval: 15000,
  });

  const collectorsQuery = useQuery({
    queryKey: keys.collectors,
    queryFn: () => api.get<CollectorListResponse>("/collectors"),
    refetchInterval: 15000,
  });
  const collectorBanner = collectorsQuery.data?.banner;

  const [, setTick] = useState(0);
  useEffect(() => {
    const timer = window.setInterval(() => setTick((value) => value + 1), 1000);
    return () => window.clearInterval(timer);
  }, []);

  const items = devicesQuery.data?.items ?? [];
  const counts = status?.counts;
  const summary = {
    online: counts?.online ?? 0,
    offline: counts?.offline ?? 0,
    unknown: counts?.unknown ?? 0,
    activeForwards: counts?.activeForwards ?? 0,
  };

  const unfiltered = !query && !state && !segment && !kind;
  const unknownDevices = unfiltered
    ? items.filter((item) => item.kind === "unknown" || item.needsReview)
    : [];
  const updatedSeconds = devicesQuery.dataUpdatedAt
    ? Math.max(0, Math.round((Date.now() - devicesQuery.dataUpdatedAt) / 1000))
    : 0;

  return (
    <div className={styles.page}>
      <header className={styles.header}>
        <div>
          <h2 className={styles.title}>Devices — every device, one list</h2>
          <p className={styles.subtitle}>
            Presence from the lab adapter, addresses from every interface, and the forwards that
            make each host reachable.
          </p>
        </div>
        <div className={styles.refreshBlock}>
          <span className={styles.updated} aria-live="off">
            Updated {updatedSeconds < 2 ? "just now" : `${updatedSeconds}s ago`}
          </span>
          <Button
            size="sm"
            icon={<ArrowsClockwise size={15} />}
            onClick={() => devicesQuery.refetch()}
            loading={devicesQuery.isFetching}
          >
            Refresh
          </Button>
        </div>
      </header>

      <section className={styles.summary} aria-label="Fleet summary">
        <SummaryCard
          icon={<WifiHigh size={17} weight="bold" />}
          label="Online"
          value={summary.online}
          tone="online"
        />
        <SummaryCard
          icon={<SquaresFour size={17} />}
          label="Offline"
          value={summary.offline}
          tone="offline"
        />
        <SummaryCard
          icon={<Question size={17} weight="bold" />}
          label="Unknown"
          value={summary.unknown}
          tone="unknown"
        />
        <SummaryCard
          icon={<Plugs size={17} weight="bold" />}
          label="Active forwards"
          value={summary.activeForwards}
          tone="active"
        />
      </section>

      {collectorBanner ? (
        <div className={styles.banner} role="status">
          <WarningCircle size={19} aria-hidden="true" />
          <div>
            <strong>Home collector is {collectorsQuery.data?.items.find((item) => item.id === "home")?.status ?? "unhealthy"}</strong>
            <p>{collectorBanner.message}</p>
          </div>
        </div>
      ) : null}

      <section className={styles.toolbar} aria-label="Device filters">
        <div className={styles.toolbarTop}>
          <label className={styles.search}>
            <MagnifyingGlass size={17} aria-hidden="true" />
            <span className="srOnly">Search devices</span>
            <input
              type="search"
              value={search}
              onChange={(event) => setSearch(event.target.value)}
              placeholder="Search name, IP, MAC, notes…"
            />
          </label>
          <div className={styles.sortBlock}>
            <label htmlFor="device-sort">Sort</label>
            <select id="device-sort" value={sort} onChange={(event) => setSort(event.target.value)}>
              <option value="last_seen">Last seen</option>
              <option value="name">Name</option>
              <option value="state">State</option>
            </select>
          </div>
        </div>
        <div className={styles.filters}>
          <ChipGroup label="State" options={STATE_FILTERS} value={state} onChange={setState} />
          <ChipGroup
            label="Segment"
            options={SEGMENT_FILTERS}
            value={segment}
            onChange={setSegment}
          />
          <div className={styles.kindBlock}>
            <span className={styles.filterLabel}>Kind</span>
            <select value={kind} onChange={(event) => setKind(event.target.value)}>
              <option value="">All kinds</option>
              {KIND_OPTIONS.map((option) => (
                <option key={option} value={option}>
                  {kindLabel(option)}
                </option>
              ))}
            </select>
          </div>
        </div>
      </section>

      {unknownDevices.length > 0 ? (
        <section className={styles.unknown} aria-labelledby="unknown-heading">
          <div className={styles.sectionHead}>
            <h3 id="unknown-heading">Unknown &amp; review</h3>
            <span className={styles.sectionCount}>{unknownDevices.length}</span>
          </div>
          <div className={styles.unknownGrid}>
            {unknownDevices.map((device) => (
              <Link key={device.id} to={`/devices/${device.id}`} className={styles.unknownCard}>
                <div className={styles.unknownTop}>
                  <span className={styles.unknownName}>{device.name}</span>
                  <StatusPill status="review" />
                </div>
                <div className={styles.unknownIps}>
                  {device.interfaces.map((iface) => (
                    <code key={iface.id}>{iface.ip}</code>
                  ))}
                </div>
                <span className={styles.unknownMeta}>
                  {kindLabel(device.kind)} · last seen {formatAge(device.lastSeen, offset)}
                </span>
              </Link>
            ))}
          </div>
        </section>
      ) : null}

      {devicesQuery.isLoading ? (
        <LoadingState label="Reading devices from app.db…" rows={8} />
      ) : devicesQuery.isError ? (
        <ErrorState error={devicesQuery.error} onRetry={() => devicesQuery.refetch()} />
      ) : items.length === 0 ? (
        <EmptyState
          icon={<Broadcast size={22} />}
          title="No devices match"
          detail="Adjust the search or filters. If the library is new, run the home scan from Lab."
          action={
            <Button
              onClick={() => {
                setSearch("");
                setState("");
                setSegment("");
                setKind("");
              }}
            >
              Clear filters
            </Button>
          }
        />
      ) : (
        <section className={styles.tableCard} aria-label="Devices">
          <table className={styles.table}>
            <thead>
              <tr>
                <th scope="col">State</th>
                <th scope="col">Name</th>
                <th scope="col">Kind</th>
                <th scope="col">Addresses</th>
                <th scope="col">Segment</th>
                <th scope="col">Last seen</th>
                <th scope="col">Flags</th>
                <th scope="col" className={styles.num}>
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
        </section>
      )}

      {!devicesQuery.isLoading && items.length > 0 ? (
        <p className={styles.footnote}>
          {items.length} devices shown · auto-refresh every 15s · all times{" "}
          {offset ? "on the demo clock" : "UTC"}
        </p>
      ) : null}
    </div>
  );
}

function SummaryCard({
  icon,
  label,
  value,
  tone,
}: {
  icon: ReactNode;
  label: string;
  value: number;
  tone: "online" | "offline" | "unknown" | "active";
}) {
  return (
    <div className={`${styles.card} ${styles[`card_${tone}`]}`}>
      <span className={styles.cardIcon} aria-hidden="true">
        {icon}
      </span>
      <div>
        <div className={styles.cardValue}>{value}</div>
        <div className={styles.cardLabel}>{label}</div>
      </div>
    </div>
  );
}

function ChipGroup({
  label,
  options,
  value,
  onChange,
}: {
  label: string;
  options: Array<{ value: string; label: string }>;
  value: string;
  onChange: (value: string) => void;
}) {
  return (
    <div className={styles.chipGroup} role="group" aria-label={`${label} filter`}>
      <span className={styles.filterLabel}>{label}</span>
      <div className={styles.chips}>
        {options.map((option) => (
          <button
            key={option.value || "all"}
            type="button"
            className={`${styles.chip} ${value === option.value ? styles.chipActive : ""}`}
            onClick={() => onChange(option.value)}
            aria-pressed={value === option.value}
          >
            {option.label}
          </button>
        ))}
      </div>
    </div>
  );
}

function DeviceRow({ device, offset }: { device: DeviceSummary; offset: number }) {
  return (
    <tr className={styles.row}>
      <td data-label="State">
        <span className={styles.stateCell}>
          <StateDot status={device.state as DeviceState} />
          <span>{stateLabel(device.state)}</span>
        </span>
      </td>
      <td data-label="Name" className={styles.nameCell}>
        <Link to={`/devices/${device.id}`} className={styles.nameLink}>
          {device.name}
        </Link>
        {device.notes ? <span className={styles.notes}>{device.notes}</span> : null}
      </td>
      <td data-label="Kind">
        <span className={styles.kind}>{kindLabel(device.kind)}</span>
      </td>
      <td data-label="Addresses">
        <span className={styles.ips}>
          {device.interfaces.map((iface) => (
            <span key={iface.id} className={styles.ipChip} title={`${iface.type} · ${iface.source}`}>
              <span className={styles.ipType}>{iface.type}</span>
              <code>{iface.ip}</code>
            </span>
          ))}
        </span>
      </td>
      <td data-label="Segment">
        <span className={styles.segment}>{segmentLabel(device.segment)}</span>
      </td>
      <td data-label="Last seen">
        <span className={styles.lastSeen} title={formatTimestamp(device.lastSeen, offset)}>
          {formatAge(device.lastSeen, offset)}
        </span>
      </td>
      <td data-label="Flags">
        <span className={styles.flags}>
          {device.intermittent ? (
            <StatusPill status="review" label="Intermittent" />
          ) : null}
          {device.needsReview ? <StatusPill status="review" label="Review" /> : null}
          {!device.intermittent && !device.needsReview ? (
            <span className={styles.dash}>—</span>
          ) : null}
        </span>
      </td>
      <td data-label="Forwards" className={styles.num}>
        {device.forwardCount ? (
          <span className={styles.forwardCount}>{device.forwardCount}</span>
        ) : (
          <span className={styles.dash}>—</span>
        )}
      </td>
    </tr>
  );
}
