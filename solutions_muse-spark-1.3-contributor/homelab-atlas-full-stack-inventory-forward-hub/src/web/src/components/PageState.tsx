import type { ReactNode } from "react";
import { WarningCircle } from "@phosphor-icons/react";
import { isProblemError } from "../lib/data/client";
import styles from "./PageState.module.css";

export function LoadingState({ label = "Loading…", rows = 6 }: { label?: string; rows?: number }) {
  return (
    <div className={styles.loading} role="status" aria-live="polite" aria-label={label}>
      <span className={styles.loadingLabel}>{label}</span>
      <div className={styles.skeletonStack} aria-hidden="true">
        {Array.from({ length: rows }).map((_, index) => (
          <div key={index} className={styles.skeleton} />
        ))}
      </div>
    </div>
  );
}

export function EmptyState({
  title,
  detail,
  action,
  icon,
}: {
  title: string;
  detail?: string;
  action?: ReactNode;
  icon?: ReactNode;
}) {
  return (
    <div className={styles.empty}>
      {icon ? <div className={styles.icon}>{icon}</div> : null}
      <h3>{title}</h3>
      {detail ? <p>{detail}</p> : null}
      {action ? <div className={styles.action}>{action}</div> : null}
    </div>
  );
}

export function ErrorState({ error, onRetry }: { error: unknown; onRetry?: () => void }) {
  let detail = error instanceof Error ? error.message : "An unexpected error occurred.";
  let code = "";
  if (isProblemError(error)) {
    detail = error.problem.detail;
    code = error.problem.code;
  }
  return (
    <div className={styles.error} role="alert">
      <WarningCircle size={22} aria-hidden="true" />
      <div>
        <h3>Could not load this view</h3>
        <p>{detail}</p>
        {code ? <code>{code}</code> : null}
      </div>
      {onRetry ? (
        <button type="button" className={styles.retry} onClick={onRetry}>
          Try again
        </button>
      ) : null}
    </div>
  );
}
