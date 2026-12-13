import { useState } from "react";
import { useInfiniteQuery } from "@tanstack/react-query";
import { ArrowClockwise } from "@phosphor-icons/react";
import { api } from "../../lib/data/client";
import type { AuditResponse } from "../../lib/data/contracts";
import { fmtDateTime, pretty } from "../../lib/data/models";
import { keys } from "../../lib/query/keys";
import { Empty, ErrorBox, Loading } from "../../components/PageState";
import styles from "./Audit.module.css";

const ACTIONS = [
  "seed",
  "rename",
  "ignore",
  "merge",
  "split",
  "forward.create",
  "forward.disable",
  "forward.delete",
  "credential.change",
];

export function AuditPage() {
  const [entity, setEntity] = useState("");
  const [action, setAction] = useState("");

  const query = useInfiniteQuery({
    queryKey: keys.audit(entity, action),
    initialPageParam: "",
    queryFn: ({ pageParam }) => {
      const params = new URLSearchParams({ limit: "50" });
      if (entity.trim()) params.set("entity", entity.trim());
      if (action) params.set("action", action);
      if (pageParam) params.set("cursor", pageParam);
      return api.get<AuditResponse>(`/audit?${params.toString()}`);
    },
    getNextPageParam: (last) => last.nextCursor ?? undefined,
    refetchInterval: 15_000,
  });

  const items = query.data?.pages.flatMap((page) => page.items) ?? [];

  return (
    <div className="pageStack">
      <div className={styles.pageHead}>
        <div>
          <h1>Audit</h1>
          <p className="muted">
            Every merge, split, rename, ignore and forward change, with before/after JSON.
          </p>
        </div>
        <button type="button" className="btn btnSm" onClick={() => query.refetch()} disabled={query.isFetching}>
          <ArrowClockwise size={14} aria-hidden="true" /> Refresh
        </button>
      </div>

      <section className={`card ${styles.filters}`} aria-label="Audit filters">
        <div className="field">
          <label className="label" htmlFor="audit-entity">
            Entity
          </label>
          <input
            id="audit-entity"
            className="input mono"
            value={entity}
            onChange={(event) => setEntity(event.target.value)}
            placeholder="dev-kamino or forward id"
          />
        </div>
        <div className="field">
          <label className="label" htmlFor="audit-action">
            Action
          </label>
          <select
            id="audit-action"
            className="select"
            value={action}
            onChange={(event) => setAction(event.target.value)}
          >
            <option value="">All actions</option>
            {ACTIONS.map((value) => (
              <option key={value} value={value}>
                {value}
              </option>
            ))}
          </select>
        </div>
        <div className="field">
          <span className="label">Rows</span>
          <span className="small muted" style={{ paddingTop: 9 }}>
            {items.length} loaded
          </span>
        </div>
      </section>

      {query.isLoading ? (
        <Loading label="Loading audit…" />
      ) : query.isError ? (
        <ErrorBox error={query.error} onRetry={() => query.refetch()} />
      ) : items.length === 0 ? (
        <Empty title="No audit rows match">Change the entity or action filter, or perform a mutation.</Empty>
      ) : (
        <div className={`card ${styles.tableCard}`}>
          <div className="tableWrap">
            <table className="table">
              <thead>
                <tr>
                  <th>When</th>
                  <th>Actor</th>
                  <th>Action</th>
                  <th>Entity</th>
                  <th>Before / after</th>
                </tr>
              </thead>
              <tbody>
                {items.map((entry) => (
                  <tr key={entry.id}>
                    <td>
                      <div className="small">{fmtDateTime(entry.at)}</div>
                      <div className="small muted">#{entry.id}</div>
                    </td>
                    <td>{entry.actor}</td>
                    <td>
                      <span className="badge badgeAccent">{entry.action}</span>
                    </td>
                    <td className="mono">{entry.entity}</td>
                    <td>
                      <details className={styles.details}>
                        <summary className="small">Expand diff</summary>
                        <div className={styles.diffGrid}>
                          <div>
                            <div className="label">Before</div>
                            <pre className={styles.pre}>{pretty(entry.before)}</pre>
                          </div>
                          <div>
                            <div className="label">After</div>
                            <pre className={styles.pre}>{pretty(entry.after)}</pre>
                          </div>
                        </div>
                      </details>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      )}

      {query.hasNextPage ? (
        <div className="row" style={{ justifyContent: "center" }}>
          <button
            type="button"
            className="btn"
            onClick={() => query.fetchNextPage()}
            disabled={query.isFetchingNextPage}
          >
            {query.isFetchingNextPage ? "Loading…" : "Load more"}
          </button>
        </div>
      ) : null}
    </div>
  );
}
