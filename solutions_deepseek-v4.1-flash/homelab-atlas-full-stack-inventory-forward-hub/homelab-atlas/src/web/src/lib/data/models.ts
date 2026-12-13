import type { DeviceState, ForwardStatus } from "./contracts";

export function relativeTime(iso: string | null | undefined, offsetSeconds = 0): string {
  if (!iso) return "never";
  const then = new Date(iso).getTime();
  if (Number.isNaN(then)) return "unknown";
  const now = Date.now() + offsetSeconds * 1000;
  let seconds = Math.round((now - then) / 1000);
  if (seconds < 0) seconds = 0;
  if (seconds < 5) return "just now";
  if (seconds < 60) return `${seconds}s ago`;
  const minutes = Math.floor(seconds / 60);
  if (minutes < 60) return `${minutes}m ago`;
  const hours = Math.floor(minutes / 60);
  if (hours < 48) return `${hours}h ago`;
  const days = Math.floor(hours / 24);
  return `${days}d ago`;
}

export function absoluteTime(iso: string | null | undefined): string {
  if (!iso) return "—";
  const date = new Date(iso);
  if (Number.isNaN(date.getTime())) return "—";
  return date.toLocaleString(undefined, {
    year: "numeric",
    month: "short",
    day: "2-digit",
    hour: "2-digit",
    minute: "2-digit",
    second: "2-digit",
  });
}

export function stateTone(state: DeviceState): string {
  if (state === "online") return "chip-online";
  if (state === "offline") return "chip-offline";
  return "chip-warn";
}

export function forwardTone(status: ForwardStatus): string {
  switch (status) {
    case "active":
      return "chip-online";
    case "pending":
      return "chip-warn";
    case "still_listening":
    case "conflict":
      return "chip-danger";
    case "down":
      return "chip-offline";
    default:
      return "chip-offline";
  }
}

export function forwardStatusLabel(status: ForwardStatus): string {
  switch (status) {
    case "still_listening":
      return "still listening";
    case "unverified":
      return "unverified";
    case "pending":
      return "pending";
    case "active":
      return "active";
    case "down":
      return "down";
    case "conflict":
      return "conflict";
    default:
      return status;
  }
}

export function kindLabel(kind: string): string {
  if (kind === "vps") return "VPS";
  if (kind === "iot") return "IoT";
  return kind.charAt(0).toUpperCase() + kind.slice(1);
}

export function yesNo(value: boolean): string {
  return value ? "yes" : "no";
}
