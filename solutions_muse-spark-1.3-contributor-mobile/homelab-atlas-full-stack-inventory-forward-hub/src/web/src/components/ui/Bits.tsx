import { useEffect, useRef, useState, type ReactNode } from "react";
import {
  Check,
  CircleNotch,
  Cloud,
  Copy,
  DeviceMobile,
  HardDrives,
  Laptop,
  Lightbulb,
  Printer,
  Question,
  WarningCircle,
} from "@phosphor-icons/react";
import type {
  CommandView,
  DeviceKind,
  DeviceState,
  ForwardStatus,
} from "../../lib/data/contracts";
import { commandProblem } from "../../lib/data/client";
import {
  copyText,
  cx,
  forwardLabel,
  forwardTone,
  STATE_TONE,
  stateLabel,
} from "../../lib/data/models";

export function Spinner({ size = 15 }: { size?: number }) {
  return <CircleNotch size={size} className="btnSpinner" aria-hidden="true" />;
}

const STATE_LABEL: Record<DeviceState, string> = {
  online: "Online",
  offline: "Offline",
  unknown: "Unknown",
};

export function StatePill({ state, className }: { state: DeviceState; className?: string }) {
  return (
    <span className={cx("statusChip", className)} data-tone={STATE_TONE[state]}>
      <span className="dot" data-tone={STATE_TONE[state]} aria-hidden="true" />
      {STATE_LABEL[state] ?? stateLabel(state)}
    </span>
  );
}

export function ForwardPill({ status }: { status: ForwardStatus }) {
  return (
    <span className="statusChip" data-tone={forwardTone(status)}>
      <span className="dot" data-tone={forwardTone(status)} aria-hidden="true" />
      {forwardLabel(status)}
    </span>
  );
}

export function CollectorPill({ status }: { status: string }) {
  const tone = status === "healthy" ? "online" : status === "stale" ? "warn" : "danger";
  const label = status.charAt(0).toUpperCase() + status.slice(1);
  return (
    <span className="statusChip" data-tone={tone}>
      <span className="dot" data-tone={tone} aria-hidden="true" />
      {label}
    </span>
  );
}

export function DeviceGlyph({ kind, size = 18 }: { kind: DeviceKind; size?: number }) {
  const props = { size, weight: "regular" as const, "aria-hidden": true as const };
  switch (kind) {
    case "server":
      return <HardDrives {...props} />;
    case "vps":
      return <Cloud {...props} />;
    case "laptop":
      return <Laptop {...props} />;
    case "phone":
      return <DeviceMobile {...props} />;
    case "printer":
      return <Printer {...props} />;
    case "shelly":
    case "iot":
      return <Lightbulb {...props} />;
    default:
      return <Question {...props} />;
  }
}

export function CommandProgress({
  command,
  error,
  successLabel = "Applied",
}: {
  command: CommandView | null;
  error: string | null;
  successLabel?: string;
}) {
  if (!command && !error) return null;
  if (error) {
    return (
      <div className="errorBox" role="status" aria-live="polite">
        <WarningCircle size={17} style={{ flex: "none", marginTop: 1 }} />
        <span>{error}</span>
      </div>
    );
  }
  if (command?.status === "failed") {
    return (
      <div className="errorBox" role="status" aria-live="polite">
        <WarningCircle size={17} style={{ flex: "none", marginTop: 1 }} />
        <span>{commandProblem(command)}</span>
      </div>
    );
  }
  if (command?.status === "applied") {
    return (
      <div
        className="inline"
        role="status"
        aria-live="polite"
        style={{ color: "var(--online)", fontSize: 13, fontWeight: 600 }}
      >
        <Check size={16} />
        {successLabel}
      </div>
    );
  }
  return (
    <div className="inline" role="status" aria-live="polite" style={{ color: "var(--muted)" }}>
      <Spinner />
      <span style={{ fontSize: 13 }}>
        {command ? `Command ${command.status}…` : "Sending command…"}
      </span>
    </div>
  );
}

export function EmptyState({
  icon,
  title,
  description,
  action,
}: {
  icon?: ReactNode;
  title: string;
  description?: string;
  action?: ReactNode;
}) {
  return (
    <div className="empty">
      {icon ? <div className="emptyIcon">{icon}</div> : null}
      <div className="emptyTitle">{title}</div>
      {description ? <div style={{ maxWidth: 420 }}>{description}</div> : null}
      {action ? <div style={{ marginTop: 8 }}>{action}</div> : null}
    </div>
  );
}

export function ErrorState({
  title = "Something went wrong",
  message,
  action,
}: {
  title?: string;
  message: string;
  action?: ReactNode;
}) {
  return (
    <div className="errorBox" role="alert">
      <WarningCircle size={18} style={{ flex: "none", marginTop: 1 }} />
      <div className="stack" style={{ gap: 6 }}>
        <strong>{title}</strong>
        <span>{message}</span>
        {action}
      </div>
    </div>
  );
}

export function CopyButton({
  text,
  label = "Copy",
  className,
}: {
  text: string;
  label?: string;
  className?: string;
}) {
  const [copied, setCopied] = useState(false);
  const timer = useRef<number | null>(null);
  useEffect(
    () => () => {
      if (timer.current) window.clearTimeout(timer.current);
    },
    [],
  );
  async function copy() {
    const ok = await copyText(text);
    setCopied(ok);
    if (timer.current) window.clearTimeout(timer.current);
    timer.current = window.setTimeout(() => setCopied(false), 1800);
  }
  return (
    <button type="button" className={cx("btn", "btnSm", className)} onClick={copy}>
      {copied ? <Check size={14} /> : <Copy size={14} />}
      {copied ? "Copied" : label}
    </button>
  );
}
