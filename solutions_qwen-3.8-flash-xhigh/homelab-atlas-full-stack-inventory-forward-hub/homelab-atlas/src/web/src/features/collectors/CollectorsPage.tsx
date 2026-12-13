import { useQuery } from "@tanstack/react-query";
import { ArrowClockwise, Pulse } from "@phosphor-icons/react";
import { api } from "../../lib/data/client";
import type { CollectorsResponse } from "../../lib/data/contracts";
import { fmtDateTime, secondsAgo } from "../../lib/data/models";
import { keys } from "../../lib/query/keys";
import { Empty, ErrorBox, Loading } from "../../components/PageState";
import styles from "./Collectors.module.css";

export function CollectorsPage() {
  const query = useQuery({
    queryKey: keys.collectors,
    queryFn: () => api.get<CollectorsResponse>("/collectors"),
    refetchInterval: 15_000,
  });

  const items = query.data?.items ?? [];

  return (
    <div className="pageStack">
      <div className={styles.pageHead}>
        <div>
          <h1>Collectors</h1>
          <p className="muted">
            Healthy within three intervals, stale within five, offline beyond that. Ingest refreshes these
            automatically.
          </p>
        </div>
        <button type="button" className="btn btnSm" onClick={() => query.refetch()} disabled={query.isFetching}>
          <ArrowClockwise size={14} aria-hidden="true" /> Refresh
        </button>
      </div>

      {query.data?.banner ? (
        <div className="noticeBox" role="status">
          {query.data.banner}
        </div>
      ) : null}

      {query.isLoading ? (
        <Loading label="Loading collectors…" />
      ) : query.isError ? (
        <ErrorBox error={query.error} onRetry={() => query.refetch()} />
      ) : items.length === 0 ? (
        <Empty title="No collectors registered">Run migrate and seed, then ingest a heartbeat.</Empty>
      ) : (
        <div className={styles.grid}>
          {items.map((collector) => (
            <section key={collector.id} className={`card ${styles.card}`}>
              <div className={styles.cardTop}>
                <div className="row">
                  <Pulse size={16} aria-hidden="true" />
                  <h2>{collector.name}</h2>
                </div>
                <span
                  className={
                    collector.status === "healthy"
                      ? "badge badgeOnline"
                      : collector.status === "stale"
                        ? "badge badgeWarn"
                        : "badge badgeDanger"
                  }
                >
                  <span
                    className={
                      collector.status === "healthy"
                        ? "dot dotOnline"
                        : collector.status === "stale"
                          ? "dot"
                          : "dot dotOffline"
                    }
                    aria-hidden="true"
                  />
                  {collector.status}
                </span>
              </div>
              <dl className={styles.facts}>
                <div>
                  <dt>Kind</dt>
                  <dd>{collector.kind}</dd>
                </div>
                <div>
                  <dt>Interval</dt>
                  <dd>{collector.intervalSeconds}s</dd>
                </div>
                <div>
                  <dt>Last seen</dt>
                  <dd>
                    {secondsAgo(collector.lastSeenAt)}
                    <div className="small muted">{fmtDateTime(collector.lastSeenAt)}</div>
                  </dd>
                </div>
                <div>
                  <dt>Collector id</dt>
                  <dd className="mono">{collector.id}</dd>
                </div>
              </dl>
              {collector.lastError ? (
                <div className="errorBox">Last error: {collector.lastError}</div>
              ) : (
                <div className="small muted">No errors reported.</div>
              )}
            </section>
          ))}
        </div>
      )}
    </div>
  );
}
