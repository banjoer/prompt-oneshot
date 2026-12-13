import type { DeviceState, ForwardStatus } from "../data/contracts";

const KIND_LABELS: Record<string, string> = {
  phone: "phone",
  printer: "printer",
  laptop: "laptop",
  server: "server",
  vps: "vps",
  shelly: "shelly",
  iot: "iot",
  other: "other",
  unknown: "unknown",
};

export function kindLabel(kind: string): string {
  return KIND_LABELS[kind] || kind;
}

export function formatAge(iso: string | null | undefined, offsetSeconds = 0): string {
  if (!iso) return "never";
  const then = new Date(iso).getTime();
  if (Number.isNaN(then)) return "unknown";
  const now = Date.now() + offsetSeconds * 1000;
  const seconds = Math.max(0, Math.round((now - then) / 1000));
  if (seconds < 5) return "just now";
  if (seconds < 60) return `${seconds}s ago`;
  if (seconds < 3600) return `${Math.floor(seconds / 60)}m ago`;
  if (seconds < 86400) return `${Math.floor(seconds / 3600)}h ago`;
  return `${Math.floor(seconds / 86400)}d ago`;
}

export function formatTimestamp(iso: string | null | undefined, offsetSeconds = 0): string {
  if (!iso) return "—";
  const date = new Date(iso);
  if (Number.isNaN(date.getTime())) return "—";
  const shifted = new Date(date.getTime() + offsetSeconds * 1000);
  const pad = (value: number) => String(value).padStart(2, "0");
  return (
    `${shifted.getUTCFullYear()}-${pad(shifted.getUTCMonth() + 1)}-${pad(shifted.getUTCDate())} ` +
    `${pad(shifted.getUTCHours())}:${pad(shifted.getUTCMinutes())}:${pad(shifted.getUTCSeconds())} UTC`
  );
}

export function formatOffset(seconds: number): string {
  if (!seconds) return "real time";
  const sign = seconds > 0 ? "+" : "−";
  const absolute = Math.abs(seconds);
  if (absolute % 3600 === 0) return `demo clock ${sign}${absolute / 3600}h`;
  if (absolute % 60 === 0) return `demo clock ${sign}${absolute / 60}m`;
  return `demo clock ${sign}${absolute}s`;
}

export function stateLabel(state: DeviceState): string {
  if (state === "online") return "Online";
  if (state === "offline") return "Offline";
  return "Unknown";
}

export function forwardStatusLabel(status: ForwardStatus): string {
  const labels: Record<ForwardStatus, string> = {
    active: "Active",
    pending: "Pending",
    unverified: "Unverified",
    down: "Down",
    still_listening: "Still listening",
    conflict: "Conflict",
  };
  return labels[status] || status;
}

export function confidenceLabel(confidence: number): string {
  if (confidence >= 0.999) return "confirmed";
  return `${Math.round(confidence * 100)}%`;
}

export function shortId(id: string): string {
  if (id.length <= 12) return id;
  return `${id.slice(0, 8)}…${id.slice(-4)}`;
}

export function segmentLabel(segment: string): string {
  if (segment === "home") return "Home";
  if (segment === "vps") return "VPS";
  return "Other";
}

export function countLabel(count: number, singular: string, plural = `${singular}s`): string {
  return `${count} ${count === 1 ? singular : plural}`;
}

const ACTION_LABELS: Record<string, string> = {
  seed: "Seed",
  rename: "Rename",
  ignore: "Ignore",
  unignore: "Unignore",
  merge: "Merge",
  split: "Split",
  forward_create: "Forward created",
  forward_disable: "Forward disabled",
  forward_delete: "Forward deleted",
};

export function actionLabel(action: string): string {
  return ACTION_LABELS[action] || action;
}
