import styles from "./JsonDiff.module.css";

function pretty(value: unknown): string {
  if (value === null || value === undefined) return "—";
  try {
    return JSON.stringify(value, null, 2);
  } catch {
    return String(value);
  }
}

export function JsonDiff({ before, after }: { before: unknown; after: unknown }) {
  const beforeText = pretty(before);
  const afterText = pretty(after);
  const changed = beforeText !== afterText;
  return (
    <div className={styles.diff}>
      <div className={styles.pane}>
        <div className={styles.paneHeader}>
          <span>Before</span>
          {beforeText === "—" ? <span className={styles.none}>none</span> : null}
        </div>
        <pre className={`${styles.code} ${styles.before}`}>{beforeText}</pre>
      </div>
      <div className={styles.pane}>
        <div className={styles.paneHeader}>
          <span>After</span>
          {changed ? <span className={styles.changed}>changed</span> : <span className={styles.same}>unchanged</span>}
        </div>
        <pre className={`${styles.code} ${changed ? styles.after : ""}`}>{afterText}</pre>
      </div>
    </div>
  );
}
