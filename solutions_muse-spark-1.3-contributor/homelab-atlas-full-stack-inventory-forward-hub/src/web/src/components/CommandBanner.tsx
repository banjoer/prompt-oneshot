import { CheckCircle, CircleNotch, WarningCircle } from "@phosphor-icons/react";
import styles from "./CommandBanner.module.css";

export type RunStatus = "idle" | "running" | "applied" | "failed";

export function CommandBanner({
  status,
  message,
  detail,
}: {
  status: RunStatus;
  message?: string;
  detail?: string | null;
}) {
  if (status === "idle") {
    return <div className={styles.live} role="status" aria-live="polite" />;
  }
  const text =
    message ||
    (status === "running"
      ? "Applying command…"
      : status === "applied"
        ? "Command applied."
        : "Command failed.");
  return (
    <div className={`${styles.banner} ${styles[status]}`} role="status" aria-live="polite">
      {status === "running" ? (
        <CircleNotch size={17} className={styles.spin} aria-hidden="true" />
      ) : status === "applied" ? (
        <CheckCircle size={17} aria-hidden="true" />
      ) : (
        <WarningCircle size={17} aria-hidden="true" />
      )}
      <div>
        <strong>{text}</strong>
        {detail ? <span>{detail}</span> : null}
      </div>
    </div>
  );
}
