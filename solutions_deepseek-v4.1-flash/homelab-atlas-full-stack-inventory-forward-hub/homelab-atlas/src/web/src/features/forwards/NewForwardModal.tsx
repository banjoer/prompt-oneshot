import { useRef, useState } from "react";

import { ApiError, api } from "../../lib/data/client";
import type { DeviceSummary, DryRun } from "../../lib/data/contracts";
import { useCommands } from "../../lib/query/commands";
import { CopyButton } from "../../components/CopyButton";
import { Modal } from "../../components/Modal";
import styles from "./NewForwardModal.module.css";

interface Props {
  devices: DeviceSummary[];
  initialPort?: number;
  onClose: () => void;
}

interface FormState {
  deviceId: string;
  direction: "remote" | "local";
  bindAddr: string;
  bindPort: string;
  targetHost: string;
  targetPort: string;
  protocol: "tcp" | "http";
  enabled: boolean;
}

function makeKey(): string {
  if (typeof crypto !== "undefined" && "randomUUID" in crypto) {
    return crypto.randomUUID();
  }
  return `fwd-${Date.now()}-${Math.random().toString(16).slice(2)}`;
}

export function NewForwardModal({ devices, initialPort, onClose }: Props) {
  const { runCommand } = useCommands();
  const [step, setStep] = useState<1 | 2>(1);
  const [form, setForm] = useState<FormState>({
    deviceId: devices[0]?.id ?? "",
    direction: "remote",
    bindAddr: "127.0.0.1",
    bindPort: initialPort ? String(initialPort) : "20010",
    targetHost: "127.0.0.1",
    targetPort: "8080",
    protocol: "tcp",
    enabled: true,
  });
  const [preview, setPreview] = useState<DryRun | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [commandStatus, setCommandStatus] = useState<string | null>(null);
  const idempotencyKey = useRef(makeKey());

  const update = <K extends keyof FormState>(key: K, value: FormState[K]) =>
    setForm((current) => ({ ...current, [key]: value }));

  const buildBody = () => {
    const bindPort = Number(form.bindPort);
    const targetPort = Number(form.targetPort);
    if (!form.deviceId) throw new Error("Choose a device.");
    if (!Number.isInteger(bindPort) || bindPort < 20000 || bindPort > 29999) {
      throw new Error("Bind port must be an integer between 20000 and 29999.");
    }
    if (!form.targetHost.trim()) throw new Error("Target host is required.");
    if (!Number.isInteger(targetPort) || targetPort < 1 || targetPort > 65535) {
      throw new Error("Target port must be an integer between 1 and 65535.");
    }
    return {
      deviceId: form.deviceId,
      direction: form.direction,
      bindAddr: "127.0.0.1",
      bindPort,
      targetHost: form.targetHost.trim(),
      targetPort,
      protocol: form.protocol,
      enabled: form.enabled,
    };
  };

  const dryRun = async () => {
    setBusy(true);
    setError(null);
    try {
      const body = buildBody();
      const result = await api.dryRun(body);
      setPreview(result);
      setStep(2);
    } catch (exc) {
      if (exc instanceof ApiError && exc.status === 409) {
        const candidate = exc.problem as unknown as DryRun;
        if (candidate && typeof candidate.ok === "boolean") {
          setPreview(candidate);
          setStep(2);
        } else {
          setError(exc.message);
        }
      } else {
        setError(exc instanceof Error ? exc.message : "Dry-run failed.");
      }
    } finally {
      setBusy(false);
    }
  };

  const create = async () => {
    setBusy(true);
    setError(null);
    setCommandStatus("Enqueuing confirmation…");
    try {
      const body = buildBody();
      const { commandId } = await api.createForward(body, idempotencyKey.current);
      const command = await runCommand(commandId, `Create forward ${body.bindPort}`);
      setCommandStatus(`Command ${command.status}.`);
      if (command.status === "applied") {
        onClose();
      } else {
        setError(command.problem?.detail || "The command did not apply.");
      }
    } catch (exc) {
      setError(exc instanceof Error ? exc.message : "Create failed.");
      setCommandStatus(null);
    } finally {
      setBusy(false);
    }
  };

  const footer =
    step === 1 ? (
      <>
        <button type="button" className="btn" onClick={onClose} disabled={busy}>
          Cancel
        </button>
        <button type="button" className="btn btn-primary" onClick={() => void dryRun()} disabled={busy}>
          {busy ? "Validating…" : "Dry-run"}
        </button>
      </>
    ) : (
      <>
        <button
          type="button"
          className="btn"
          onClick={() => {
            setStep(1);
            setError(null);
            setCommandStatus(null);
          }}
          disabled={busy}
        >
          Back
        </button>
        <button
          type="button"
          className="btn btn-primary"
          onClick={() => void create()}
          disabled={busy || Boolean(preview?.collision)}
        >
          {busy ? "Creating…" : "Confirm create"}
        </button>
      </>
    );

  return (
    <Modal
      title="New forward"
      subtitle={
        step === 1
          ? "Step 1 of 3 — declaration"
          : "Step 2 of 3 — dry-run preview · step 3 is the confirmed command"
      }
      onClose={busy ? () => undefined : onClose}
      footer={footer}
      wide
    >
      {step === 1 ? (
        <div className="form-grid">
          <div className="field span-2">
            <label htmlFor="fwd-device">Device</label>
            <select
              id="fwd-device"
              className="select"
              value={form.deviceId}
              onChange={(event) => update("deviceId", event.target.value)}
            >
              <option value="">Choose a device…</option>
              {devices.map((device) => (
                <option key={device.id} value={device.id}>
                  {device.name} · {device.id}
                </option>
              ))}
            </select>
          </div>
          <div className="field">
            <label htmlFor="fwd-direction">Direction</label>
            <select
              id="fwd-direction"
              className="select"
              value={form.direction}
              onChange={(event) => update("direction", event.target.value as "remote" | "local")}
            >
              <option value="remote">remote (ssh -R)</option>
              <option value="local">local</option>
            </select>
          </div>
          <div className="field">
            <label htmlFor="fwd-protocol">Protocol</label>
            <select
              id="fwd-protocol"
              className="select"
              value={form.protocol}
              onChange={(event) => update("protocol", event.target.value as "tcp" | "http")}
            >
              <option value="tcp">tcp</option>
              <option value="http">http</option>
            </select>
          </div>
          <div className="field">
            <label htmlFor="fwd-bind-addr">Bind address</label>
            <input id="fwd-bind-addr" className="input mono" value="127.0.0.1" readOnly />
            <span className="hint">Loopback only.</span>
          </div>
          <div className="field">
            <label htmlFor="fwd-bind-port">Bind port</label>
            <input
              id="fwd-bind-port"
              className="input mono"
              inputMode="numeric"
              value={form.bindPort}
              onChange={(event) => update("bindPort", event.target.value)}
            />
            <span className="hint">20000–29999</span>
          </div>
          <div className="field">
            <label htmlFor="fwd-target-host">Target host</label>
            <input
              id="fwd-target-host"
              className="input mono"
              value={form.targetHost}
              onChange={(event) => update("targetHost", event.target.value)}
            />
          </div>
          <div className="field">
            <label htmlFor="fwd-target-port">Target port</label>
            <input
              id="fwd-target-port"
              className="input mono"
              inputMode="numeric"
              value={form.targetPort}
              onChange={(event) => update("targetPort", event.target.value)}
            />
            <span className="hint">1–65535</span>
          </div>
          <label className={styles.checkbox + " span-2"}>
            <input
              type="checkbox"
              checked={form.enabled}
              onChange={(event) => update("enabled", event.target.checked)}
            />
            Enabled (desired state up)
          </label>
          {error ? (
            <div className="error-state span-2" role="alert">
              {error}
            </div>
          ) : null}
        </div>
      ) : preview ? (
        <div className={styles.preview}>
          <div className={styles.stepHead}>
            <h3>Dry-run</h3>
            <span className={`chip ${preview.collision ? "chip-danger" : "chip-online"}`}>
              {preview.collision ? "collision" : "no collision"}
            </span>
          </div>
          {preview.collision ? (
            <div className="banner banner-danger" role="alert">
              <div>
                <strong>Collision:</strong> {preview.collision.detail}
                {preview.collision.id ? (
                  <span className="mono"> · {preview.collision.id}</span>
                ) : null}
              </div>
            </div>
          ) : null}

          <div>
            <div className={styles.label}>Diff</div>
            <div className="diff">
              {preview.diff.map((line, index) => (
                <div
                  key={`${index}-${line}`}
                  className={
                    line.startsWith("!")
                      ? "diff-line-bad"
                      : line.startsWith("+")
                        ? "diff-line-add"
                        : "diff-line-same"
                  }
                >
                  {line}
                </div>
              ))}
            </div>
          </div>

          <div>
            <div className={styles.labelRow}>
              <span className={styles.label}>ssh -R snippet</span>
              <CopyButton text={preview.snippet} label="Copy snippet" />
            </div>
            <pre className="snippet">{preview.snippet}</pre>
          </div>

          <div className={styles.termius}>
            <div>
              <div className={styles.label}>Termius host</div>
              <div className="mono">{preview.termius.host}</div>
            </div>
            <div>
              <div className={styles.label}>Port</div>
              <div className="mono">{preview.termius.port}</div>
            </div>
            <div>
              <div className={styles.label}>Remote forward</div>
              <div className="mono">{preview.termius.remoteForward}</div>
            </div>
          </div>

          <div className={styles.observed}>
            <div className={styles.label}>Observed listener</div>
            {preview.observedListener ? (
              <div className="small">
                <span className="mono">
                  {preview.observedListener.bindAddr}:{preview.observedListener.port}
                </span>{" "}
                · {preview.observedListener.sshUser ?? "unknown"} ·{" "}
                {preview.observedListener.sessionId ?? "no session"}
              </div>
            ) : (
              <div className="muted small">none — the new forward starts pending.</div>
            )}
          </div>

          <p className="muted small">
            Dry-run performed no writes. Confirming enqueues <code>atlas.command.apply</code> and
            polls the command.
          </p>

          {commandStatus ? (
            <div className="small" role="status" aria-live="polite">
              {commandStatus}
            </div>
          ) : null}
          {error ? (
            <div className="error-state" role="alert">
              {error}
            </div>
          ) : null}
        </div>
      ) : null}
    </Modal>
  );
}
