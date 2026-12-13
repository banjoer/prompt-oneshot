import { useState } from "react";
import { useInfiniteQuery } from "@tanstack/react-query";
import { CaretDown, CaretRight, ClockCounterClockwise } from "@phosphor-icons/react";

import { api } from "../../lib/data/client";
import type { AuditEntry } from "../../lib/data/contracts";
import { absoluteTime } from "../../lib/data/models";
import { keys } from "../../lib/query/keys";
import { useClockOffset } from "../../lib/query/hooks";
import { relativeTime } from "../../lib/data/models";
import styles from "./AuditPage.module.css";

const ACTIONS = [
  { value: "", label: "All actions" },
  { value: "seed", label: "seed" },
  { value: "device.rename", label: "device.rename" },
  { value: "device.ignore", label: "device.ignore" },
  { value: "device.unignore", label: "device.unignore" },
  { value: "device.merge", label: "device.merge" },
  { value: "device.split", label: "device.split" },
  { value: "forward.create", label: "forward.create" },
  { value: "forward.disable", label: "forward.disable" },
  { value: "forward.delete", label: "forward.delete" },
];

function pretty(value: unknown): string {
  return JSON.stringify(value ?? null, null, 2);
}

function changedLines(before: string, after: string) {
  const beforeLines = before.split("\n");
  const afterLines = after.split("\n");
  const beforeSet = new Set(beforeLines);
  const afterSet = new Set(afterLines);
  return {
    before: beforeLines.map((line) => ({ line, changed: !afterSet.has(line) })),
    after: afterLines.map((line) => ({ line, changed: !beforeSet.has(line) })),
  };
}

export function AuditPage() {
  const offset = useClockOffset();
  const [entity, setEntity] = useState("");
  const [action, setAction] = useState("");
  const [expanded, setExpanded] = useState<Set<number>>(new Set());

  const filters = { entity: entity.trim() || undefined, action: action || undefined, limit: 50 };
  const query = useInfiniteQuery({
    queryKey: keys.audit(filters),
    queryFn: ({ pageParam }) => api.audit({ ...filters, cursor: pageParam }),
    initialPageParam: undefined as string | undefined,
    getNextPageParam: (last) => last.nextCursor ?? undefined,
  });

  const items = query.data?.pages.flatMap((page) => page.items) ?? [];

  const toggle = (id: number) => {
    setExpanded((current) => {
      const next = new Set(current);
      if (next.has(id)) next.delete(id);
      else next.add(id);
      return next;
    });
  };

  return (
    <div className="page">
      <header className="page-head">
        <div>
          <h1>Audit</h1>
          <p>Every merge, split, rename, ignore, forward lifecycle and credential change.</p>
        </div>
      </header>

      <section className="card card-pad">
        <div className="toolbar">
          <div className="grow">
            <label className="sr-only" htmlFor="audit-entity">
              Filter by entity
            </label>
            <input
              id="audit-entity"
              className="input"
              placeholder="Filter by entity (device id, forward id, database)…"
              value={entity}
              onChange={(event) => setEntity(event.target.value)}
            />
          </div>
          <label className="sr-only" htmlFor="audit-action">
            Filter by action
          </label>
          <select
            id="audit-action"
            className="select"
            style={{ width: "auto" }}
            value={action}
            onChange={(event) => setAction(event.target.value)}
          >
            {ACTIONS.map((option) => (
              <option key={option.value} value={option.value}>
                {option.label}
              </option>
            ))}
          </select>
          {entity || action ? (
            <button
              type="button"
              className="btn btn-sm btn-ghost"
              onClick={() => {
                setEntity("");
                setAction("");
              }}
            >
              Clear
            </button>
          ) : null}
        </div>
      </section>

      {query.isLoading ? (
        <div className="loading">Loading audit…</div>
      ) : query.isError ? (
        <div className="error-state" role="alert">
          <p>{(query.error as Error).message}</p>
          <button type="button" className="btn" onClick={() => void query.refetch()}>
            Try again
          </button>
        </div>
      ) : items.length === 0 ? (
        <div className="empty">
          <ClockCounterClockwise size={22} aria-hidden="true" />
          <p>No audit entries match these filters.</p>
        </div>
      ) : (
        <>
          <div className={styles.list}>
            {items.map((entry) => (
              <AuditRow
                key={entry.id}
                entry={entry}
                offset={offset}
                open={expanded.has(entry.id)}
                onToggle={() => toggle(entry.id)}
              />
            ))}
          </div>
          <div className="toolbar" style={{ justifyContent: "center" }}>
            {query.hasNextPage ? (
              <button
                type="button"
                className="btn"
                onClick={() => void query.fetchNextPage()}
                disabled={query.isFetchingNextPage}
              >
                {query.isFetchingNextPage ? "Loading…" : "Load more"}
              </button>
            ) : (
              <span className="muted small">End of audit log</span>
            )}
          </div>
        </>
      )}
    </div>
  );
}

function AuditRow({
  entry,
  offset,
  open,
  onToggle,
}: {
  entry: AuditEntry;
  offset: number;
  open: boolean;
  onToggle: () => void;
}) {
  const before = pretty(entry.before);
  const after = pretty(entry.after);
  const diff = changedLines(before, after);
  return (
    <article className={styles.entry}>
      <button type="button" className={styles.summary} onClick={onToggle} aria-expanded={open}>
        <span className={styles.caret} aria-hidden="true">
          {open ? <CaretDown size={14} /> : <CaretRight size={14} />}
        </span>
        <span className={styles.time} title={absoluteTime(entry.at)}>
          {relativeTime(entry.at, offset)}
        </span>
        <span className={`chip ${styles.actionChip}`}>{entry.action}</span>
        <span className={styles.entity}>{entry.entity}</span>
        <span className="muted small">{entry.actor}</span>
      </button>
      {open ? (
        <div className={styles.diffGrid}>
          <div>
            <div className="kv-label">Before</div>
            <pre className={styles.json}>
              {diff.before.map((item, index) => (
                <div key={index} className={item.changed ? styles.changedBefore : undefined}>
                  {item.line}
                </div>
              ))}
            </pre>
          </div>
          <div>
            <div className="kv-label">After</div>
            <pre className={styles.json}>
              {diff.after.map((item, index) => (
                <div key={index} className={item.changed ? styles.changedAfter : undefined}>
                  {item.line}
                </div>
              ))}
            </pre>
          </div>
        </div>
      ) : null}
    </article>
  );
}
