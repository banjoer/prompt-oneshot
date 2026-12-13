import styles from "./StatusPill.module.css";

export type PillStatus =
  | "online"
  | "offline"
  | "unknown"
  | "active"
  | "pending"
  | "unverified"
  | "down"
  | "still_listening"
  | "conflict"
  | "healthy"
  | "stale"
  | "neutral"
  | "review";

const LABELS: Record<PillStatus, string> = {
  online: "Online",
  offline: "Offline",
  unknown: "Unknown",
  active: "Active",
  pending: "Pending",
  unverified: "Unverified",
  down: "Down",
  still_listening: "Still listening",
  conflict: "Conflict",
  healthy: "Healthy",
  stale: "Stale",
  neutral: "Neutral",
  review: "Review",
};

export function StatusPill({
  status,
  label,
  compact = false,
}: {
  status: PillStatus;
  label?: string;
  compact?: boolean;
}) {
  return (
    <span className={`${styles.pill} ${styles[status]} ${compact ? styles.compact : ""}`}>
      <span className={styles.dot} aria-hidden="true" />
      <span>{label ?? LABELS[status]}</span>
    </span>
  );
}

export function StateDot({ status }: { status: PillStatus }) {
  return (
    <span className={`${styles.dot} ${styles[status]}`} aria-hidden="true" title={LABELS[status]} />
  );
}
