import { useState } from "react";
import { Copy } from "@phosphor-icons/react";

export function CopyButton({ value, label = "Copy snippet" }: { value: string; label?: string }) {
  const [copied, setCopied] = useState(false);

  async function copy() {
    try {
      if (navigator.clipboard?.writeText) {
        await navigator.clipboard.writeText(value);
      } else {
        const area = document.createElement("textarea");
        area.value = value;
        area.style.position = "fixed";
        area.style.opacity = "0";
        document.body.appendChild(area);
        area.select();
        document.execCommand("copy");
        document.body.removeChild(area);
      }
      setCopied(true);
      window.setTimeout(() => setCopied(false), 1800);
    } catch {
      setCopied(false);
    }
  }

  return (
    <button type="button" className="btn btnSm" onClick={copy} aria-live="polite">
      <Copy size={14} aria-hidden="true" />
      {copied ? "Copied" : label}
    </button>
  );
}
