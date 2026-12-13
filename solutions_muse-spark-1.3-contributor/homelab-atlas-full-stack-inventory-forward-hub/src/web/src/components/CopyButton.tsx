import { useState } from "react";
import { Check, Copy } from "@phosphor-icons/react";
import styles from "./CopyButton.module.css";

export function CopyButton({
  value,
  label = "Copy snippet",
  small = false,
}: {
  value: string;
  label?: string;
  small?: boolean;
}) {
  const [copied, setCopied] = useState(false);

  async function copy() {
    try {
      await navigator.clipboard.writeText(value);
    } catch {
      const textarea = document.createElement("textarea");
      textarea.value = value;
      textarea.setAttribute("readonly", "");
      textarea.style.position = "fixed";
      textarea.style.opacity = "0";
      document.body.appendChild(textarea);
      textarea.select();
      document.execCommand("copy");
      document.body.removeChild(textarea);
    }
    setCopied(true);
    window.setTimeout(() => setCopied(false), 1600);
  }

  return (
    <button
      type="button"
      className={`${styles.copy} ${small ? styles.small : ""}`}
      onClick={copy}
      aria-label={copied ? "Copied" : label}
    >
      {copied ? <Check size={14} weight="bold" /> : <Copy size={14} />}
      <span>{copied ? "Copied" : label}</span>
    </button>
  );
}
