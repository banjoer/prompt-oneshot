import type { DeviceKind, DeviceState, ForwardStatus } from "./contracts";

export function cx(...parts: Array<string | false | null | undefined>): string {
  return parts.filter(Boolean).join(" ");
}

export function parseTime(iso: string | null | undefined): number | null {
  if (!iso) return null;
  const value = Date.parse(iso);
  return Number.isFinite(value) ? value : null;
}

export function formatRelative(iso: string | null | undefined, now = Date.now()): string {
  const ts = parseTime(iso);
  if (ts === null) return "never";
  const delta = Math.round((now - ts) / 1000);
  // Observations can be slightly in the future relative to the browser because
  // of the demo clock. They are still "fresh" in the library's own time.
  if (delta < 5) return "just now";
  const abs = delta;
  if (abs < 60) return `${abs}s ago`;
  if (abs < 3600) return `${Math.floor(abs / 60)}m ago`;
  if (abs < 86400) return `${Math.floor(abs / 3600)}h ago`;
  return `${Math.floor(abs / 86400)}d ago`;
}

export function formatDateTime(iso: string | null | undefined): string {
  const ts = parseTime(iso);
  if (ts === null) return "—";
  return new Date(ts).toLocaleString(undefined, {
    year: "numeric",
    month: "short",
    day: "2-digit",
    hour: "2-digit",
    minute: "2-digit",
    second: "2-digit",
  });
}

export function formatClockOffset(seconds: number): string {
  if (!seconds) return "live (0s)";
  const sign = seconds < 0 ? "−" : "+";
  const abs = Math.abs(seconds);
  const h = Math.floor(abs / 3600);
  const m = Math.floor((abs % 3600) / 60);
  const s = abs % 60;
  const bits: string[] = [];
  if (h) bits.push(`${h}h`);
  if (m) bits.push(`${m}m`);
  if (s && !h) bits.push(`${s}s`);
  return `${sign}${bits.join(" ")}`;
}

export const STATE_TONE: Record<DeviceState, "online" | "offline" | "unknown"> = {
  online: "online",
  offline: "offline",
  unknown: "unknown",
};

export function stateLabel(state: DeviceState): string {
  return state.charAt(0).toUpperCase() + state.slice(1);
}

export const KIND_LABEL: Record<DeviceKind, string> = {
  phone: "Phone",
  printer: "Printer",
  laptop: "Laptop",
  server: "Server",
  vps: "VPS",
  shelly: "Shelly",
  iot: "IoT",
  other: "Other",
  unknown: "Unknown",
};

export function forwardTone(status: ForwardStatus): "online" | "warn" | "danger" | "muted" | "accent" {
  switch (status) {
    case "active":
      return "online";
    case "pending":
      return "accent";
    case "still_listening":
      return "danger";
    case "unverified":
      return "warn";
    case "conflict":
      return "danger";
    default:
      return "muted";
  }
}

export function forwardLabel(status: ForwardStatus): string {
  return status === "still_listening" ? "still listening" : status;
}

export function collectorTone(status: string): "online" | "warn" | "danger" {
  if (status === "healthy") return "online";
  if (status === "stale") return "warn";
  return "danger";
}

export async function copyText(text: string): Promise<boolean> {
  try {
    if (navigator.clipboard && window.isSecureContext) {
      await navigator.clipboard.writeText(text);
      return true;
    }
  } catch {
    /* fall through to the textarea path */
  }
  try {
    const area = document.createElement("textarea");
    area.value = text;
    area.setAttribute("readonly", "");
    area.style.position = "fixed";
    area.style.opacity = "0";
    document.body.appendChild(area);
    area.select();
    const ok = document.execCommand("copy");
    document.body.removeChild(area);
    return ok;
  } catch {
    return false;
  }
}

export function plural(count: number, one: string, many = `${one}s`): string {
  return `${count} ${count === 1 ? one : many}`;
}
