import { useQuery } from "@tanstack/react-query";
import { ArrowsClockwise, Broadcast, WarningCircle } from "@phosphor-icons/react";
import { api } from "../../lib/data/client";
import type { CollectorListResponse } from "../../lib/data/contracts";
import { formatAge, formatTimestamp } from "../../lib/data/models";
import { keys } from "../../lib/query/keys";
import { useClockOffset } from "../../lib/query/hooks";
import { Button } from "../../components/Button";
import { EmptyState, ErrorState, LoadingState } from "../../components/PageState";
import { StatusPill } from "../../components/StatusPill";
import styles from "./CollectorsPage.module.css";

const KIND_LABEL: Record<string, string> = {
  collector: "LAN collector",
  agent: "Agent",
  self: "Self-collector",
};

export function CollectorsPage() {
  const offset = useClockOffset();
  const query = useQuery({
    queryKey: keys.collectors,
    queryFn: () => api.get<CollectorListResponse>("/collectors"),
    refetchInterval: 15000,
  });

  const items = query.data?.items ?? [];
  const banner = query.data?.banner;

  return (
    <div className={styles.page}>
      <header className={styles.header}>
        <div>
          <h2 className={styles.title}>Collectors &amp; agents</h2>
          <p className={styles.subtitle}>
            Health is measured against each collector&apos;s own interval: healthy within three,
            stale within five, offline beyond that.
          </p>
        </div>
        <Button
          size="sm"
          icon={<ArrowsClockwise size={15} />}
          onClick={() => query.refetch()}
          loading={query.isFetching}
        >
          Refresh
        </Button>
      </header>

      {banner ? (
        <div className={styles.banner} role="status">
          <WarningCircle size={19} aria-hidden="true" />
          <div>
            <strong>Home collector needs attention</strong>
            <p>{banner.message}</p>
          </div>
        </div>
      ) : null}

      {query.isLoading ? (
        <LoadingState label="Reading collector health…" rows={4} />
      ) : query.isError ? (
        <ErrorState error={query.error} onRetry={() => query.refetch()} />
      ) : items.length === 0 ? (
        <EmptyState
          icon={<Broadcast size={22} />}
          title="No collectors registered"
          detail="Seed the demo or ingest from the home collector to populate this page."
        />
      ) : (
        <>
          <section className={styles.grid} aria-label="Collectors">
            {items.map((collector) => (
              <article
                key={collector.id}
                className={`${styles.card} ${collector.id === "home" ? styles.homeCard : ""}`}
              >
                <div className={styles.cardTop}>
                  <span className={styles.kind}>{KIND_LABEL[collector.kind] ?? collector.kind}</span>
                  <StatusPill status={collector.status} />
                </div>
                <h3>{collector.name}</h3>
                <div className={styles.meta}>
                  <div>
                    <span>Interval</span>
                    <strong>{collector.intervalS}s</strong>
                  </div>
                  <div>
                    <span>Last seen</span>
                    <strong title={formatTimestamp(collector.lastSeenAt, offset)}>
                      {formatAge(collector.lastSeenAt, offset)}
                    </strong>
                  </div>
                  <div>
                    <span>Age</span>
                    <strong>{collector.ageSeconds === null ? "—" : `${collector.ageSeconds}s`}</strong>
                  </div>
                </div>
                {collector.lastError ? (
                  <div className={styles.lastError}>
                    <WarningCircle size={14} aria-hidden="true" />
                    <span>{collector.lastError}</span>
                  </div>
                ) : (
                  <div className={styles.noError}>No last error reported.</div>
                )}
              </article>
            ))}
          </section>

          <section className={styles.legend} aria-label="Health thresholds">
            <h3>Thresholds</h3>
            <div className={styles.legendGrid}>
              <div>
                <StatusPill status="healthy" />
                <span>≤ 3 intervals since last seen</span>
              </div>
              <div>
                <StatusPill status="stale" />
                <span>&gt; 3 and ≤ 5 intervals</span>
              </div>
              <div>
                <StatusPill status="offline" />
                <span>&gt; 5 intervals, or never seen</span>
              </div>
            </div>
          </section>
        </>
      )}
    </div>
  );
}
