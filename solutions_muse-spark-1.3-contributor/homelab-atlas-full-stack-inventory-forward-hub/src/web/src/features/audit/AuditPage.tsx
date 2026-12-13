import { Fragment, useEffect, useState } from "react";
import { useInfiniteQuery, useQuery } from "@tanstack/react-query";
import { CaretDown, CaretUp, ClipboardText, MagnifyingGlass } from "@phosphor-icons/react";
import { api } from "../../lib/data/client";
import type { AuditListResponse } from "../../lib/data/contracts";
import { actionLabel, formatAge, formatTimestamp } from "../../lib/data/models";
import { keys } from "../../lib/query/keys";
import { useClockOffset } from "../../lib/query/hooks";
import { Button } from "../../components/Button";
import { EmptyState, ErrorState, LoadingState } from "../../components/PageState";
import { JsonDiff } from "../../components/JsonDiff";
import styles from "./AuditPage.module.css";

export function AuditPage() {
  const [entity, setEntity] = useState("");
  const [entityQuery, setEntityQuery] = useState("");
  const [action, setAction] = useState("");
  const [open, setOpen] = useState<number | null>(null);
  const offset = useClockOffset();

  useEffect(() => {
    const timer = window.setTimeout(() => setEntityQuery(entity.trim()), 250);
    return () => window.clearTimeout(timer);
  }, [entity]);

  const actions = useQuery({
    queryKey: keys.auditActions,
    queryFn: () => api.get<{ items: string[] }>("/audit/actions"),
  });

  const audit = useInfiniteQuery({
    queryKey: keys.audit({ entity: entityQuery, action }),
    initialPageParam: "",
    queryFn: ({ pageParam }) => {
      const params = new URLSearchParams({ limit: "50" });
      if (entityQuery) params.set("entity", entityQuery);
      if (action) params.set("action", action);
      if (pageParam) params.set("cursor", pageParam);
      return api.get<AuditListResponse>(`/audit?${params.toString()}`);
    },
    getNextPageParam: (last) => last.nextCursor ?? undefined,
  });

  const items = audit.data?.pages.flatMap((page) => page.items) ?? [];

  return (
    <div className={styles.page}>
      <header className={styles.header}>
        <div>
          <h2 className={styles.title}>Audit trail</h2>
          <p className={styles.subtitle}>
            Every merge, split, rename, ignore, and forward lifecycle change, with before/after
            JSON. Newest first.
          </p>
        </div>
      </header>

      <div className={styles.filters}>
        <label className={styles.search}>
          <MagnifyingGlass size={17} aria-hidden="true" />
          <span className="srOnly">Filter by entity or action</span>
          <input
            type="search"
            placeholder="Filter entity or action…"
            value={entity}
            onChange={(event) => setEntity(event.target.value)}
          />
        </label>
        <label className={styles.actionFilter}>
          <span>Action</span>
          <select value={action} onChange={(event) => setAction(event.target.value)}>
            <option value="">All actions</option>
            {(actions.data?.items ?? []).map((option) => (
              <option key={option} value={option}>
                {actionLabel(option)}
              </option>
            ))}
          </select>
        </label>
        {entity || action ? (
          <Button
            size="sm"
            variant="ghost"
            onClick={() => {
              setEntity("");
              setAction("");
            }}
          >
            Clear filters
          </Button>
        ) : null}
      </div>

      {audit.isLoading ? (
        <LoadingState label="Reading audit rows…" rows={8} />
      ) : audit.isError ? (
        <ErrorState error={audit.error} onRetry={() => audit.refetch()} />
      ) : items.length === 0 ? (
        <EmptyState
          icon={<ClipboardText size={22} />}
          title="No audit entries match"
          detail="Seed writes one row. Rename a device, merge two, or create a forward to add more."
          action={
            entity || action ? (
              <Button
                onClick={() => {
                  setEntity("");
                  setAction("");
                }}
              >
                Clear filters
              </Button>
            ) : undefined
          }
        />
      ) : (
        <section className={styles.tableCard} aria-label="Audit entries">
          <table className={styles.table}>
            <thead>
              <tr>
                <th scope="col">Time</th>
                <th scope="col">Actor</th>
                <th scope="col">Action</th>
                <th scope="col">Entity</th>
                <th scope="col" className={styles.expandHead}>
                  Diff
                </th>
              </tr>
            </thead>
            <tbody>
              {items.map((entry) => {
                const expanded = open === entry.id;
                return (
                  <Fragment key={entry.id}>
                    <tr className={expanded ? styles.openRow : undefined}>
                      <td data-label="Time">
                        <span className={styles.time} title={formatTimestamp(entry.at, offset)}>
                          {formatAge(entry.at, offset)}
                        </span>
                        <span className={styles.timeExact}>
                          {formatTimestamp(entry.at, offset)}
                        </span>
                      </td>
                      <td data-label="Actor">{entry.actor}</td>
                      <td data-label="Action">
                        <span className={styles.action}>{actionLabel(entry.action)}</span>
                      </td>
                      <td data-label="Entity">
                        <code className={styles.entity}>{entry.entity}</code>
                      </td>
                      <td data-label="Diff" className={styles.expandCell}>
                        <button
                          type="button"
                          className={styles.expandButton}
                          aria-expanded={expanded}
                          onClick={() => setOpen(expanded ? null : entry.id)}
                        >
                          {expanded ? <CaretUp size={14} /> : <CaretDown size={14} />}
                          <span>{expanded ? "Hide" : "Before / after"}</span>
                        </button>
                      </td>
                    </tr>
                    {expanded ? (
                      <tr className={styles.diffRow}>
                        <td colSpan={5}>
                          <JsonDiff before={entry.before} after={entry.after} />
                        </td>
                      </tr>
                    ) : null}
                  </Fragment>
                );
              })}
            </tbody>
          </table>
        </section>
      )}

      {audit.hasNextPage ? (
        <div className={styles.more}>
          <Button
            onClick={() => audit.fetchNextPage()}
            loading={audit.isFetchingNextPage}
          >
            Load more
          </Button>
        </div>
      ) : null}
    </div>
  );
}
