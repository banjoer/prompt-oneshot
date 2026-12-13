import type { ReactNode } from "react";
import { describeError } from "../lib/data/client";

export function Loading({ label = "Loading…" }: { label?: string }) {
  return (
    <div className="card empty" role="status" aria-live="polite">
      <div className="row" style={{ justifyContent: "center" }}>
        <span className="spinner" aria-hidden="true" />
        <span>{label}</span>
      </div>
    </div>
  );
}

export function ErrorBox({ error, onRetry }: { error: unknown; onRetry?: () => void }) {
  return (
    <div className="errorBox" role="alert">
      <div className="row" style={{ justifyContent: "space-between" }}>
        <span>{describeError(error)}</span>
        {onRetry ? (
          <button type="button" className="btn btnSm" onClick={onRetry}>
            Try again
          </button>
        ) : null}
      </div>
    </div>
  );
}

export function Empty({
  title,
  children,
  action,
}: {
  title: string;
  children?: ReactNode;
  action?: ReactNode;
}) {
  return (
    <div className="empty">
      <h3>{title}</h3>
      {children ? <p className="muted" style={{ marginTop: 6 }}>{children}</p> : null}
      {action ? <div style={{ marginTop: 14 }}>{action}</div> : null}
    </div>
  );
}
