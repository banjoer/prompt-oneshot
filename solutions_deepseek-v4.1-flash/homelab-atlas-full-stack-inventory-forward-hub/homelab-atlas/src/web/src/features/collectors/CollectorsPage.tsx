import { useQuery } from "@tanstack/react-query";
import { Broadcast, Desktop, Robot } from "@phosphor-icons/react";

import { api } from "../../lib/data/client";
import { relativeTime } from "../../lib/data/models";
import { keys } from "../../lib/query/keys";
import { useClockOffset } from "../../lib/query/hooks";
import styles from "./CollectorsPage.module.css";

const TONE: Record<string, string> = {
  healthy: "chip-online",
  stale: "chip-warn",
  offline: "chip-offline",
};

export function CollectorsPage() {
  const offset = useClockOffset();
  const query = useQuery({
    queryKey: keys.collectors,
    queryFn: api.collectors,
    refetchInterval: 15_000,
  });

  const items = query.data?.items ?? [];
  const banner = query.data?.banner;

  return (
    <div className="page">
      <header className="page-head">
        <div>
          <h1>Collectors</h1>
          <p>
            Healthy within three intervals, stale within five, offline beyond that. The home
            collector feeds LAN presence.
          </p>
        </div>
      </header>

      {banner ? (
        <div className="banner" role="status">
          <Broadcast size={18} aria-hidden="true" />
          <div>
            <strong>Home collector degraded.</strong> {banner.message}
          </div>
        </div>
      ) : null}

      {query.isLoading ? (
        <div className="loading">Loading collectors…</div>
      ) : query.isError ? (
        <div className="error-state" role="alert">
          <p>{(query.error as Error).message}</p>
          <button type="button" className="btn" onClick={() => void query.refetch()}>
            Try again
          </button>
        </div>
      ) : items.length === 0 ? (
        <div className="empty">No collectors have registered.</div>
      ) : (
        <div className={styles.grid}>
          {items.map((collector) => {
            const Icon = collector.kind === "agent" ? Robot : collector.kind === "self" ? Desktop : Broadcast;
            return (
              <article className={`card card-pad ${styles.card}`} key={collector.id}>
                <div className={styles.cardHead}>
                  <span className={styles.icon} aria-hidden="true">
                    <Icon size={20} />
                  </span>
                  <div>
                    <h2>{collector.name}</h2>
                    <div className="muted small mono">{collector.id}</div>
                  </div>
                  <span className={`chip ${TONE[collector.status] ?? "chip-offline"}`}>
                    {collector.status}
                  </span>
                </div>
                <div className="kv-grid">
                  <div>
                    <div className="kv-label">Kind</div>
                    <div className="kv-value" style={{ textTransform: "capitalize" }}>
                      {collector.kind}
                    </div>
                  </div>
                  <div>
                    <div className="kv-label">Interval</div>
                    <div className="kv-value">{collector.intervalSeconds}s</div>
                  </div>
                  <div>
                    <div className="kv-label">Last seen</div>
                    <div className="kv-value">{relativeTime(collector.lastSeenAt, offset)}</div>
                  </div>
                </div>
                <div>
                  <div className="kv-label">Last error</div>
                  <div className={collector.lastError ? styles.errorText : "muted small"}>
                    {collector.lastError ?? "none"}
                  </div>
                </div>
              </article>
            );
          })}
        </div>
      )}
    </div>
  );
}
