import { useQuery } from "@tanstack/react-query";
import { ArrowClockwise, Broadcast, HardDrives, Laptop, WarningCircle } from "@phosphor-icons/react";
import { fetchCollectors } from "../../lib/data/client";
import type { CollectorView } from "../../lib/data/contracts";
import { formatDateTime, formatRelative, collectorTone } from "../../lib/data/models";
import { queryKeys } from "../../lib/query/keys";
import { useNow } from "../../lib/hooks";
import { CollectorPill, EmptyState, ErrorState, Spinner } from "../../components/ui/Bits";
import styles from "./CollectorsPage.module.css";

export function CollectorsPage() {
  const now = useNow(1000);
  const collectors = useQuery({
    queryKey: queryKeys.collectors,
    queryFn: fetchCollectors,
    refetchInterval: 15_000,
  });

  const items = collectors.data?.items ?? [];
  const banner = collectors.data?.banner;

  return (
    <div className="page">
      <header className="pageHeader">
        <div>
          <div className="pageEyebrow">Collectors</div>
          <h1 className="pageTitle">Who is still reporting</h1>
          <p className="pageSubtitle">
            The home collector, the VPS self-collector and every agent. Health is measured against
            each collector&apos;s own interval.
          </p>
        </div>
        <div className="actions">
          <span className={styles.updated}>
            {collectors.isFetching ? <Spinner size={13} /> : null}
            Updated {formatRelative(new Date(collectors.dataUpdatedAt || Date.now()).toISOString(), now)}
          </span>
          <button
            type="button"
            className="btn btnSm"
            onClick={() => void collectors.refetch()}
          >
            <ArrowClockwise size={14} /> Refresh
          </button>
        </div>
      </header>

      {banner?.visible ? (
        <div className="warnBox" role="alert">
          <WarningCircle size={18} style={{ flex: "none", marginTop: 1 }} />
          <div className="stack" style={{ gap: 2 }}>
            <strong>The home collector is not healthy</strong>
            <span>{banner.message}. Presence data may be stale until the next scan.</span>
          </div>
        </div>
      ) : null}

      {collectors.isPending ? (
        <div className={styles.grid}>
          {Array.from({ length: 3 }).map((_, index) => (
            <div key={index} className={styles.card}>
              <span className="skeleton" style={{ width: 120, height: 14 }} />
              <span className="skeleton" style={{ width: 180, height: 12 }} />
              <span className="skeleton" style={{ width: "100%", height: 60 }} />
            </div>
          ))}
        </div>
      ) : collectors.isError ? (
        <ErrorState
          title="Could not load collectors"
          message={(collectors.error as Error).message}
          action={
            <button type="button" className="btn btnSm" onClick={() => void collectors.refetch()}>
              Try again
            </button>
          }
        />
      ) : items.length === 0 ? (
        <div className="panel">
          <EmptyState
            title="No collectors registered"
            description="Seeding creates the home collector, the VPS self-collector and the MacBook agent."
          />
        </div>
      ) : (
        <div className={styles.grid}>
          {items.map((collector) => (
            <CollectorCard key={collector.id} collector={collector} now={now} />
          ))}
        </div>
      )}

      <section className="panel">
        <div className="panelHeader">
          <div className="sectionTitle">Health rules</div>
        </div>
        <div className="panelBody">
          <div className={styles.rules}>
            <div className={styles.rule}>
              <span className="dot" data-tone="online" />
              <div>
                <strong>Healthy</strong>
                <p>Last seen within three intervals.</p>
              </div>
            </div>
            <div className={styles.rule}>
              <span className="dot" data-tone="warn" />
              <div>
                <strong>Stale</strong>
                <p>Last seen within five intervals; a banner appears on the dashboard.</p>
              </div>
            </div>
            <div className={styles.rule}>
              <span className="dot" data-tone="danger" />
              <div>
                <strong>Offline</strong>
                <p>Silent beyond five intervals. Its last error stays visible.</p>
              </div>
            </div>
          </div>
        </div>
      </section>
    </div>
  );
}

function CollectorCard({ collector, now }: { collector: CollectorView; now: number }) {
  const tone = collectorTone(collector.status);
  const Icon =
    collector.kind === "self" ? HardDrives : collector.kind === "agent" ? Laptop : Broadcast;
  return (
    <article className={styles.card} data-state={collector.status}>
      <div className={styles.cardTop}>
        <div className={styles.glyph} data-tone={tone}>
          <Icon size={20} />
        </div>
        <CollectorPill status={collector.status} />
      </div>
      <div>
        <h2 className={styles.name}>{collector.name}</h2>
        <div className={styles.id}>
          {collector.id} · {collector.kind}
        </div>
      </div>
      <dl className={styles.facts}>
        <div>
          <dt>Interval</dt>
          <dd>{collector.intervalS}s</dd>
        </div>
        <div>
          <dt>Last seen</dt>
          <dd title={collector.lastSeenAt || undefined}>
            {collector.lastSeenAt ? formatRelative(collector.lastSeenAt, now) : "never"}
          </dd>
        </div>
        <div>
          <dt>Age</dt>
          <dd>{collector.ageSeconds === null ? "—" : `${collector.ageSeconds}s`}</dd>
        </div>
        <div>
          <dt>Checked at</dt>
          <dd>{formatDateTime(collector.lastSeenAt)}</dd>
        </div>
      </dl>
      <div className={styles.error} data-empty={!collector.lastError}>
        <span className={styles.errorLabel}>Last error</span>
        <span className={collector.lastError ? styles.errorText : "muted"}>
          {collector.lastError || "None reported"}
        </span>
      </div>
    </article>
  );
}
