import { useState } from "react";
import { useInfiniteQuery } from "@tanstack/react-query";
import { ArrowClockwise, CaretRight, MagnifyingGlass, Scroll } from "@phosphor-icons/react";
import { fetchAudit } from "../../lib/data/client";
import type { AuditEntry } from "../../lib/data/contracts";
import { formatDateTime, formatRelative } from "../../lib/data/models";
import { queryKeys } from "../../lib/query/keys";
import { useDebounced, useNow } from "../../lib/hooks";
import { EmptyState, ErrorState, Spinner } from "../../components/ui/Bits";
import styles from "./AuditPage.module.css";

const ACTIONS = [
  "seed",
  "rename",
  "ignore",
  "update",
  "merge",
  "split",
  "forward.create",
  "forward.disable",
  "forward.delete",
  "listener.attach",
  "listener.detach",
];

export function AuditPage() {
  const now = useNow(1000);
  const [entity, setEntity] = useState("");
  const [action, setAction] = useState("");
  const debouncedEntity = useDebounced(entity, 250);
  const [expanded, setExpanded] = useState<Set<number>>(new Set());

  const audit = useInfiniteQuery({
    queryKey: queryKeys.audit({ entity: debouncedEntity, action }),
    queryFn: ({ pageParam }) =>
      fetchAudit({
        limit: 50,
        cursor: (pageParam as string | null) ?? null,
        entity: debouncedEntity || undefined,
        action: action || undefined,
      }),
    initialPageParam: null as string | null,
    getNextPageParam: (last) => last.nextCursor,
  });

  const entries = audit.data?.pages.flatMap((page) => page.items) ?? [];
  const total = audit.data?.pages[0]?.total ?? 0;

  function toggle(id: number) {
    setExpanded((current) => {
      const next = new Set(current);
      if (next.has(id)) next.delete(id);
      else next.add(id);
      return next;
    });
  }

  return (
    <div className="page">
      <header className="pageHeader">
        <div>
          <div className="pageEyebrow">Audit</div>
          <h1 className="pageTitle">Audit trail</h1>
          <p className="pageSubtitle">
            Every merge, split, rename, ignore, forward change and credential update, with
            before/after JSON.
          </p>
        </div>
        <div className="actions">
          <span className={styles.updated}>
            {audit.isFetching ? <Spinner size={13} /> : null}
            {total} entr{total === 1 ? "y" : "ies"}
          </span>
          <button type="button" className="btn btnSm" onClick={() => void audit.refetch()}>
            <ArrowClockwise size={14} /> Refresh
          </button>
        </div>
      </header>

      <section className={styles.filters}>
        <div className="search">
          <MagnifyingGlass size={17} className="searchIcon" />
          <label className="srOnly" htmlFor="audit-entity">
            Filter audit by entity
          </label>
          <input
            id="audit-entity"
            className="input"
            type="search"
            placeholder="Filter by entity, e.g. device:dev-kamino"
            value={entity}
            onChange={(event) => setEntity(event.target.value)}
          />
        </div>
        <label className={styles.select}>
          <span>Action</span>
          <select className="select" value={action} onChange={(event) => setAction(event.target.value)}>
            <option value="">All actions</option>
            {ACTIONS.map((value) => (
              <option key={value} value={value}>
                {value}
              </option>
            ))}
          </select>
        </label>
        <button
          type="button"
          className="btn btnSm"
          onClick={() => {
            setEntity("");
            setAction("");
          }}
          disabled={!entity && !action}
        >
          Clear filters
        </button>
      </section>

      <section className="panel">
        {audit.isPending ? (
          <div className={styles.skeletonList} aria-busy="true">
            {Array.from({ length: 7 }).map((_, index) => (
              <div key={index} className={styles.skeletonRow}>
                <span className="skeleton" style={{ width: 140, height: 12 }} />
                <span className="skeleton" style={{ width: 90, height: 12 }} />
                <span className="skeleton" style={{ width: 260, height: 12 }} />
              </div>
            ))}
          </div>
        ) : audit.isError ? (
          <div className="panelBody">
            <ErrorState
              title="Could not load audit entries"
              message={(audit.error as Error).message}
              action={
                <button type="button" className="btn btnSm" onClick={() => void audit.refetch()}>
                  Try again
                </button>
              }
            />
          </div>
        ) : entries.length === 0 ? (
          <EmptyState
            icon={<Scroll size={20} />}
            title="No audit entries match"
            description="Merges, splits, renames and forward lifecycle changes will appear here."
            action={
              entity || action ? (
                <button
                  type="button"
                  className="btn btnSm"
                  onClick={() => {
                    setEntity("");
                    setAction("");
                  }}
                >
                  Clear filters
                </button>
              ) : undefined
            }
          />
        ) : (
          <>
            <div className="tableWrap">
              <table className="table">
                <thead>
                  <tr>
                    <th style={{ width: 36 }} />
                    <th>Time</th>
                    <th>Actor</th>
                    <th>Action</th>
                    <th>Entity</th>
                    <th>Change</th>
                  </tr>
                </thead>
                <tbody>
                  {entries.map((entry) => (
                    <AuditRow
                      key={entry.id}
                      entry={entry}
                      now={now}
                      expanded={expanded.has(entry.id)}
                      onToggle={() => toggle(entry.id)}
                    />
                  ))}
                </tbody>
              </table>
            </div>
            <div className={styles.pager}>
              <span>
                Showing {entries.length} of {total}
              </span>
              {audit.hasNextPage ? (
                <button
                  type="button"
                  className="btn btnSm"
                  onClick={() => void audit.fetchNextPage()}
                  disabled={audit.isFetchingNextPage}
                >
                  {audit.isFetchingNextPage ? <Spinner size={13} /> : null}
                  Load older entries
                </button>
              ) : (
                <span className="muted">End of trail</span>
              )}
            </div>
          </>
        )}
      </section>
    </div>
  );
}

function AuditRow({
  entry,
  now,
  expanded,
  onToggle,
}: {
  entry: AuditEntry;
  now: number;
  expanded: boolean;
  onToggle: () => void;
}) {
  return (
    <>
      <tr className="rowLink" onClick={onToggle}>
        <td>
          <button
            type="button"
            className={styles.expander}
            aria-expanded={expanded}
            aria-label={expanded ? "Collapse audit entry" : "Expand audit entry"}
            onClick={(event) => {
              event.stopPropagation();
              onToggle();
            }}
          >
            <CaretRight size={14} className={expanded ? styles.caretOpen : undefined} />
          </button>
        </td>
        <td title={formatDateTime(entry.at)}>
          <div className={styles.time}>{formatRelative(entry.at, now)}</div>
          <div className={styles.timeExact}>{formatDateTime(entry.at)}</div>
        </td>
        <td>{entry.actor}</td>
        <td>
          <span className={styles.action}>{entry.action}</span>
        </td>
        <td className="mono">{entry.entity}</td>
        <td className={styles.change}>
          {entry.before === null && entry.after === null
            ? "—"
            : `${entry.before === null ? "created" : "changed"}${entry.after === null ? " · removed" : ""}`}
        </td>
      </tr>
      {expanded ? (
        <tr className={styles.detailRow}>
          <td colSpan={6}>
            <div className={styles.diffGrid}>
              <JsonPanel title="Before" value={entry.before} tone="danger" />
              <JsonPanel title="After" value={entry.after} tone="online" />
            </div>
          </td>
        </tr>
      ) : null}
    </>
  );
}

function JsonPanel({
  title,
  value,
  tone,
}: {
  title: string;
  value: unknown;
  tone: "danger" | "online";
}) {
  return (
    <div className={styles.jsonPanel} data-tone={tone}>
      <div className={styles.jsonHead}>{title}</div>
      <pre className={styles.json}>
        {value === null || value === undefined ? "—" : JSON.stringify(value, null, 2)}
      </pre>
    </div>
  );
}
