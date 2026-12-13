import styles from "./Signoff.module.css";

export const PRODUCED_AT = "2026-12-13T21:24:40Z";
export const PRODUCED_AT_LABEL = "2026-12-13 21:24 UTC";
export const AUTHOR_IDENTITY = "DeepSeek V4.1 Flash 1017";

export function Signoff({ fixed = false }: { fixed?: boolean }) {
  return (
    <footer
      className={`${styles.signoff} ${fixed ? styles.fixed : ""}`}
      aria-label="Build sign-off"
    >
      <span>Homelab Atlas</span>
      <span aria-hidden="true">·</span>
      <span>produced {PRODUCED_AT_LABEL}</span>
      <span aria-hidden="true">·</span>
      <span>{AUTHOR_IDENTITY}</span>
    </footer>
  );
}
