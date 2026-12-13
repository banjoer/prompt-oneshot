import type { DeviceState, ForwardStatus } from "./contracts";

export const PRODUCED_AT = "2026-12-13T20:22:51Z";
export const PRODUCED_BY = "DeepSeek V4.1 Flash 1017";

export const KIND_OPTIONS = [
  "phone",
  "printer",
  "laptop",
  "server",
  "vps",
  "shelly",
  "iot",
  "other",
  "unknown",
];

export const STATE_OPTIONS: DeviceState[] = ["online", "offline", "unknown"];

export function fmtDateTime(value: string | null | undefined): string {
  if (!value) return "—";
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return value;
  return date.toLocaleString(undefined, {
    year: "numeric",
    month: "short",
    day: "2-digit",
    hour: "2-digit",
    minute: "2-digit",
  });
}

export function fmtTime(value: string | null | undefined): string {
  if (!value) return "—";
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return value;
  return date.toLocaleTimeString(undefined, { hour: "2-digit", minute: "2-digit" });
}

export function secondsAgo(value: string | null | undefined, now: number = Date.now()): string {
  if (!value) return "never";
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return "unknown";
  const seconds = Math.max(0, Math.round((now - date.getTime()) / 1000));
  if (seconds < 60) return `${seconds}s ago`;
  const minutes = Math.floor(seconds / 60);
  if (minutes < 60) return `${minutes}m ago`;
  const hours = Math.floor(minutes / 60);
  if (hours < 48) return `${hours}h ago`;
  return `${Math.floor(hours / 24)}d ago`;
}

export function durationAgo(iso: string | null | undefined): string {
  return secondsAgo(iso);
}

export function stateClass(state: DeviceState | string): string {
  if (state === "online") return "badgeOnline";
  if (state === "offline") return "badgeOffline";
  return "badgeUnknown";
}

export function dotClass(state: DeviceState | string): string {
  if (state === "online") return "dotOnline";
  if (state === "offline") return "dotOffline";
  return "dotUnknown";
}

export function forwardStatusClass(status: ForwardStatus | string): string {
  switch (status) {
    case "active":
      return "badgeOnline";
    case "pending":
      return "badgeAccent";
    case "unverified":
      return "badgeWarn";
    case "still_listening":
      return "badgeDanger";
    case "conflict":
      return "badgeDanger";
    default:
      return "badgeOffline";
  }
}

export function confidenceLabel(value: number): string {
  return `${Math.round(value * 100)}%`;
}

export function pretty(value: unknown): string {
  if (value === null || value === undefined) return "—";
  try {
    return JSON.stringify(value, null, 2);
  } catch {
    return String(value);
  }
}

export function clockOffsetLabel(seconds: number): string {
  if (!seconds) return "none";
  const sign = seconds > 0 ? "+" : "−";
  const abs = Math.abs(seconds);
  const hours = Math.floor(abs / 3600);
  const minutes = Math.floor((abs % 3600) / 60);
  const rest = abs % 60;
  const parts = [];
  if (hours) parts.push(`${hours}h`);
  if (minutes) parts.push(`${minutes}m`);
  if (rest || parts.length === 0) parts.push(`${rest}s`);
  return `${sign}${parts.join(" ")}`;
}
