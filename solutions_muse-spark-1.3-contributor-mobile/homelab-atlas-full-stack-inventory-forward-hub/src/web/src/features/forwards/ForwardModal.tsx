import { useState, type FormEvent } from "react";
import { useQueryClient } from "@tanstack/react-query";
import { ArrowLeft, ArrowRight, Check, WarningCircle } from "@phosphor-icons/react";
import {
  ApiError,
  commandProblem,
  createForward,
  dryRun,
  runCommand,
} from "../../lib/data/client";
import type {
  CommandView,
  DeviceSummary,
  DryRun,
  ForwardDeclaration,
} from "../../lib/data/contracts";
import { CommandProgress, CopyButton, Spinner } from "../../components/ui/Bits";
import { Modal } from "../../components/ui/Modal";
import styles from "./ForwardModal.module.css";

interface Props {
  devices: DeviceSummary[];
  prefillPort?: number;
  onClose: () => void;
}

const STEPS = ["Declare", "Preview", "Create"];

export function ForwardModal({ devices, prefillPort, onClose }: Props) {
  const queryClient = useQueryClient();
  const [step, setStep] = useState(0);
  const [deviceId, setDeviceId] = useState(
    devices.find((device) => device.id === "dev-kamino")?.id || devices[0]?.id || "",
  );
  const [bindPort, setBindPort] = useState(String(prefillPort || 20010));
  const [targetHost, setTargetHost] = useState("127.0.0.1");
  const [targetPort, setTargetPort] = useState("8080");
  const [protocol, setProtocol] = useState<"tcp" | "http">("tcp");
  const [direction, setDirection] = useState<"remote" | "local">("remote");
  const [preview, setPreview] = useState<DryRun | null>(null);
  const [command, setCommand] = useState<CommandView | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  function declaration(): ForwardDeclaration {
    return {
      deviceId,
      direction,
      bindAddr: "127.0.0.1",
      bindPort: Number(bindPort),
      targetHost: targetHost.trim(),
      targetPort: Number(targetPort),
      protocol,
      enabled: true,
    };
  }

  function validate(): string | null {
    if (!deviceId) return "Choose a device.";
    const port = Number(bindPort);
    if (!Number.isInteger(port) || port < 20000 || port > 29999) {
      return "Bind port must be an integer between 20000 and 29999.";
    }
    const target = Number(targetPort);
    if (!Number.isInteger(target) || target < 1 || target > 65535) {
      return "Target port must be an integer between 1 and 65535.";
    }
    if (!targetHost.trim()) return "Target host is required.";
    return null;
  }

  async function runPreview(event: FormEvent) {
    event.preventDefault();
    const invalid = validate();
    if (invalid) {
      setError(invalid);
      return;
    }
    setBusy(true);
    setError(null);
    try {
      const result = await dryRun(declaration());
      setPreview(result);
      setStep(1);
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : (err as Error).message);
    } finally {
      setBusy(false);
    }
  }

  async function confirmCreate() {
    if (!preview) return;
    setBusy(true);
    setError(null);
    setStep(2);
    try {
      const { commandId } = await createForward(preview.declaration);
      const result = await runCommand(commandId, setCommand);
      if (result.status === "failed") throw new Error(commandProblem(result));
      await Promise.all([
        queryClient.invalidateQueries({ queryKey: ["forwards"] }),
        queryClient.invalidateQueries({ queryKey: ["devices"] }),
        queryClient.invalidateQueries({ queryKey: ["device"] }),
        queryClient.invalidateQueries({ queryKey: ["status"] }),
        queryClient.invalidateQueries({ queryKey: ["audit"] }),
      ]);
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : (err as Error).message);
    } finally {
      setBusy(false);
    }
  }

  const done = command?.status === "applied";

  return (
    <Modal
      title={done ? "Forward created" : "New forward"}
      subtitle={
        done
          ? "The declaration exists. It stays pending until its listener is observed."
          : "Declare, dry-run, then confirm. Nothing is written until the dry-run is accepted."
      }
      size="lg"
      onClose={onClose}
      busy={busy && !done}
      footer={
        done ? (
          <button type="button" className="btn btnPrimary" onClick={onClose}>
            Done
          </button>
        ) : step === 0 ? (
          <>
            <button type="button" className="btn" onClick={onClose} disabled={busy}>
              Cancel
            </button>
            <button
              type="submit"
              form="forward-form"
              className="btn btnPrimary"
              disabled={busy}
            >
              {busy ? <Spinner /> : null}
              Dry run <ArrowRight size={14} />
            </button>
          </>
        ) : step === 1 ? (
          <>
            <button type="button" className="btn" onClick={() => setStep(0)} disabled={busy}>
              <ArrowLeft size={14} /> Back
            </button>
            <button
              type="button"
              className="btn btnPrimary"
              onClick={confirmCreate}
              disabled={busy}
            >
              {busy ? <Spinner /> : null}
              Create forward
            </button>
          </>
        ) : (
          <button type="button" className="btn" onClick={onClose} disabled={busy}>
            Close
          </button>
        )
      }
    >
      <ol className={styles.steps} aria-label="New forward steps">
        {STEPS.map((label, index) => (
          <li
            key={label}
            className={`${styles.step} ${index === step ? styles.stepActive : ""} ${
              index < step ? styles.stepDone : ""
            }`}
            aria-current={index === step ? "step" : undefined}
          >
            <span className={styles.stepNum}>
              {index < step ? <Check size={12} /> : index + 1}
            </span>
            {label}
          </li>
        ))}
      </ol>

      {step === 0 ? (
        <form id="forward-form" onSubmit={runPreview} className={styles.form} noValidate>
          <label className="field">
            <span className="label">Device</span>
            <select
              className="select"
              value={deviceId}
              onChange={(event) => setDeviceId(event.target.value)}
              data-autofocus
              required
            >
              <option value="">Choose a device…</option>
              {devices.map((device) => (
                <option key={device.id} value={device.id}>
                  {device.name} · {device.id}
                </option>
              ))}
            </select>
          </label>

          <div className={styles.twoCol}>
            <label className="field">
              <span className="label">Bind address</span>
              <input className="input mono" value="127.0.0.1" readOnly aria-readonly="true" />
              <span className="hint">Loopback only</span>
            </label>
            <label className="field">
              <span className="label">Bind port</span>
              <input
                className="input mono"
                inputMode="numeric"
                value={bindPort}
                onChange={(event) => setBindPort(event.target.value)}
                placeholder="20010"
              />
              <span className="hint">20000–29999</span>
            </label>
          </div>

          <div className={styles.twoCol}>
            <label className="field">
              <span className="label">Target host</span>
              <input
                className="input mono"
                value={targetHost}
                onChange={(event) => setTargetHost(event.target.value)}
                placeholder="127.0.0.1"
              />
            </label>
            <label className="field">
              <span className="label">Target port</span>
              <input
                className="input mono"
                inputMode="numeric"
                value={targetPort}
                onChange={(event) => setTargetPort(event.target.value)}
                placeholder="8080"
              />
              <span className="hint">1–65535</span>
            </label>
          </div>

          <div className={styles.twoCol}>
            <label className="field">
              <span className="label">Direction</span>
              <select
                className="select"
                value={direction}
                onChange={(event) => setDirection(event.target.value as "remote" | "local")}
              >
                <option value="remote">Remote (-R)</option>
                <option value="local">Local (-L)</option>
              </select>
            </label>
            <label className="field">
              <span className="label">Protocol</span>
              <select
                className="select"
                value={protocol}
                onChange={(event) => setProtocol(event.target.value as "tcp" | "http")}
              >
                <option value="tcp">tcp</option>
                <option value="http">http</option>
              </select>
            </label>
          </div>

          <div className={styles.loopbackNote}>
            The declaration binds <span className="mono">127.0.0.1</span>. The VPS reaches it over
            SSH; nothing is exposed publicly.
          </div>
          {error ? <div className="errorBox">{error}</div> : null}
        </form>
      ) : null}

      {step >= 1 && preview ? (
        <div className={styles.preview}>
          <div className={styles.previewHead}>
            <div>
              <div className={styles.previewTitle}>
                {preview.declaration.bindAddr}:{preview.declaration.bindPort} →{" "}
                {preview.declaration.targetHost}:{preview.declaration.targetPort}
              </div>
              <div className="sectionHint">
                {devices.find((device) => device.id === preview.declaration.deviceId)?.name ||
                  preview.declaration.deviceId}{" "}
                · {preview.declaration.direction} · {preview.declaration.protocol}
              </div>
            </div>
            <span className="chip" data-tone={preview.collision ? "warn" : "online"}>
              {preview.collision ? "listener present" : "no collision"}
            </span>
          </div>

          {preview.collision ? (
            <div className="warnBox">
              <WarningCircle size={17} style={{ flex: "none", marginTop: 1 }} />
              <span>
                A listener already exists at this port without a declaration. Creating the
                definition adopts the observed listener; it is not a declared conflict.
              </span>
            </div>
          ) : null}

          <div className={styles.block}>
            <div className={styles.blockTitle}>Diff</div>
            <ul className={styles.diff}>
              {preview.diff.map((line) => (
                <li
                  key={line}
                  className={line.startsWith("+") ? styles.add : line.startsWith("!") ? styles.warn : styles.same}
                >
                  <span className={styles.diffMark}>{line.slice(0, 1)}</span>
                  <span className="mono">{line.slice(2)}</span>
                </li>
              ))}
            </ul>
          </div>

          <div className={styles.block}>
            <div className={styles.blockHead}>
              <div className={styles.blockTitle}>SSH command</div>
              <CopyButton text={preview.snippet} />
            </div>
            <pre className="codeBlock">{preview.snippet}</pre>
          </div>

          <div className={styles.block}>
            <div className={styles.blockTitle}>Termius</div>
            <dl className={styles.termius}>
              <div>
                <dt>Host</dt>
                <dd className="mono">{preview.termius.host}</dd>
              </div>
              <div>
                <dt>Port</dt>
                <dd className="mono">{preview.termius.port}</dd>
              </div>
              <div>
                <dt>Remote forward</dt>
                <dd className="mono">{preview.termius.remoteForward}</dd>
              </div>
            </dl>
          </div>

          {preview.listener ? (
            <div className={styles.block}>
              <div className={styles.blockTitle}>Observed listener</div>
              <div className={styles.listenerCard}>
                <span className="mono">
                  {preview.listener.bindAddr}:{preview.listener.port}
                </span>
                <span>pid {preview.listener.pid ?? "—"}</span>
                <span>{preview.listener.sshUser || "unknown user"}</span>
                <span>session {preview.listener.sessionId || "—"}</span>
                <span>{preview.listener.sourceIp || "no source IP"}</span>
              </div>
            </div>
          ) : null}

          {step === 2 ? (
            <div className={styles.createStatus}>
              <CommandProgress
                command={command}
                error={error}
                successLabel="Forward declared. Status is pending until a listener appears."
              />
            </div>
          ) : null}
          {error && step !== 2 ? <div className="errorBox">{error}</div> : null}
        </div>
      ) : null}
    </Modal>
  );
}
