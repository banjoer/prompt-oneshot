import { useEffect, useState } from "react";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { CheckCircle, WarningCircle } from "@phosphor-icons/react";
import { api, describeError } from "../../lib/data/client";
import type {
  CommandView,
  DeviceSummary,
  DryRunResponse,
} from "../../lib/data/contracts";
import { fmtDateTime, pretty } from "../../lib/data/models";
import { keys } from "../../lib/query/keys";
import { CommandWatcher } from "../../components/CommandWatcher";
import { CopyButton } from "../../components/CopyButton";
import { Modal } from "../../components/Modal";
import styles from "./NewForward.module.css";

interface Props {
  open: boolean;
  prefillPort: number | null;
  devices: DeviceSummary[];
  onClose: () => void;
}

export function NewForwardModal({ open, prefillPort, devices, onClose }: Props) {
  const queryClient = useQueryClient();
  const [step, setStep] = useState(1);
  const [deviceId, setDeviceId] = useState("");
  const [bindPort, setBindPort] = useState("");
  const [targetHost, setTargetHost] = useState("127.0.0.1");
  const [targetPort, setTargetPort] = useState("");
  const [protocol, setProtocol] = useState("tcp");
  const [formError, setFormError] = useState<string | null>(null);
  const [preview, setPreview] = useState<DryRunResponse | null>(null);
  const [commandId, setCommandId] = useState<string | null>(null);

  useEffect(() => {
    if (!open) return;
    setStep(1);
    setDeviceId("");
    setBindPort(prefillPort ? String(prefillPort) : "");
    setTargetHost("127.0.0.1");
    setTargetPort("");
    setProtocol("tcp");
    setFormError(null);
    setPreview(null);
    setCommandId(null);
  }, [open, prefillPort]);

  const declaration = {
    deviceId,
    direction: "remote",
    bindAddr: "127.0.0.1",
    bindPort: Number(bindPort),
    targetHost,
    targetPort: Number(targetPort),
    protocol,
    enabled: true,
  };

  const dryRun = useMutation({
    mutationFn: () => api.post<DryRunResponse>("/forwards/dry-run", declaration),
    onSuccess: (result) => {
      setPreview(result);
      setStep(2);
    },
  });

  const create = useMutation({
    mutationFn: () => api.post<{ commandId: string }>("/forwards", declaration),
    onSuccess: (result) => {
      setCommandId(result.commandId);
      setStep(3);
    },
  });

  function validate(): string | null {
    if (!deviceId) return "Choose the device that owns this forward.";
    const bind = Number(bindPort);
    if (!Number.isInteger(bind) || bind < 20000 || bind > 29999) {
      return "Bind port must be between 20000 and 29999.";
    }
    const target = Number(targetPort);
    if (!Number.isInteger(target) || target < 1 || target > 65535) {
      return "Target port must be between 1 and 65535.";
    }
    if (!targetHost.trim()) return "Target host must not be empty.";
    return null;
  }

  function next() {
    const error = validate();
    setFormError(error);
    if (error) return;
    dryRun.mutate();
  }

  function settled(command: CommandView) {
    if (command.status === "applied") {
      queryClient.invalidateQueries({ queryKey: ["forwards"] });
      queryClient.invalidateQueries({ queryKey: ["device"] });
      queryClient.invalidateQueries({ queryKey: ["audit"] });
      onClose();
    }
  }

  const footer =
    step === 1 ? (
      <>
        <button type="button" className="btn" onClick={onClose}>
          Cancel
        </button>
        <button type="button" className="btn btnPrimary" onClick={next} disabled={dryRun.isPending}>
          {dryRun.isPending ? "Checking…" : "Dry-run"}
        </button>
      </>
    ) : step === 2 ? (
      <>
        <button type="button" className="btn" onClick={() => setStep(1)}>
          Back
        </button>
        <button
          type="button"
          className="btn btnPrimary"
          onClick={() => create.mutate()}
          disabled={create.isPending}
        >
          {create.isPending ? "Creating…" : "Create forward"}
        </button>
      </>
    ) : (
      <button type="button" className="btn" onClick={onClose} disabled={Boolean(commandId)}>
        Working…
      </button>
    );

  return (
    <Modal open={open} title="New forward" onClose={onClose} wide footer={footer}>
      <div className={styles.steps} aria-label="Progress">
        {["Form", "Dry-run preview", "Create"].map((label, index) => {
          const number = index + 1;
          return (
            <div
              key={label}
              className={
                number === step
                  ? `${styles.step} ${styles.stepActive}`
                  : number < step
                    ? `${styles.step} ${styles.stepDone}`
                    : styles.step
              }
            >
              <span className={styles.stepNumber}>{number}</span>
              {label}
            </div>
          );
        })}
      </div>

      {step === 1 ? (
        <>
          <div className="field">
            <label className="label" htmlFor="nf-device">
              Device
            </label>
            <select
              id="nf-device"
              className="select"
              value={deviceId}
              onChange={(event) => setDeviceId(event.target.value)}
            >
              <option value="">Choose a device…</option>
              {devices.map((device) => (
                <option key={device.id} value={device.id}>
                  {device.name} ({device.kind})
                </option>
              ))}
            </select>
          </div>
          <div className={styles.gridTwo}>
            <div className="field">
              <label className="label" htmlFor="nf-bind-addr">
                Bind address
              </label>
              <input id="nf-bind-addr" className="input mono" value="127.0.0.1" readOnly />
            </div>
            <div className="field">
              <label className="label" htmlFor="nf-bind-port">
                Bind port (20000–29999)
              </label>
              <input
                id="nf-bind-port"
                className="input mono"
                inputMode="numeric"
                value={bindPort}
                onChange={(event) => setBindPort(event.target.value)}
                placeholder="20010"
              />
            </div>
          </div>
          <div className={styles.gridTwo}>
            <div className="field">
              <label className="label" htmlFor="nf-target-host">
                Target host
              </label>
              <input
                id="nf-target-host"
                className="input mono"
                value={targetHost}
                onChange={(event) => setTargetHost(event.target.value)}
              />
            </div>
            <div className="field">
              <label className="label" htmlFor="nf-target-port">
                Target port (1–65535)
              </label>
              <input
                id="nf-target-port"
                className="input mono"
                inputMode="numeric"
                value={targetPort}
                onChange={(event) => setTargetPort(event.target.value)}
                placeholder="8080"
              />
            </div>
          </div>
          <div className="field">
            <label className="label" htmlFor="nf-protocol">
              Protocol
            </label>
            <select
              id="nf-protocol"
              className="select"
              value={protocol}
              onChange={(event) => setProtocol(event.target.value)}
            >
              <option value="tcp">tcp</option>
              <option value="http">http</option>
            </select>
          </div>
          {formError ? <div className="errorBox">{formError}</div> : null}
          {dryRun.error ? <div className="errorBox">{describeError(dryRun.error)}</div> : null}
          <p className="small muted">
            The command is never a write by itself: dry-run reads declarations and listeners, then the
            create is applied by the atlas-apply seat.
          </p>
        </>
      ) : null}

      {step === 2 && preview ? (
        <>
          <div className={preview.ok ? styles.okBox : "noticeBox"} role="status">
            {preview.ok ? (
              <span className="row">
                <CheckCircle size={16} aria-hidden="true" /> No collision. Ready to declare.
              </span>
            ) : (
              <span className="row">
                <WarningCircle size={16} aria-hidden="true" /> {preview.collision?.reason}
              </span>
            )}
          </div>

          <div>
            <h3>Diff</h3>
            <ul className={styles.diff}>
              {preview.diff.map((line, index) => (
                <li
                  key={`${line}-${index}`}
                  className={
                    line.startsWith("+")
                      ? styles.diffAdd
                      : line.startsWith("!")
                        ? styles.diffWarn
                        : styles.diffEqual
                  }
                >
                  <code>{line}</code>
                </li>
              ))}
            </ul>
          </div>

          {preview.listener ? (
            <div className="card" style={{ padding: 12 }}>
              <div className="row" style={{ justifyContent: "space-between" }}>
                <strong>Observed listener</strong>
                <span className="badge badgeWarn">already bound</span>
              </div>
              <div className="small muted">
                {preview.listener.sshUser ?? "unknown"} · session{" "}
                <span className="mono">{preview.listener.sessionId ?? "none"}</span> · pid{" "}
                {preview.listener.pid ?? "—"} · {fmtDateTime(preview.listener.observedAt)}
              </div>
            </div>
          ) : null}

          <div>
            <div className="row" style={{ justifyContent: "space-between" }}>
              <h3>SSH snippet</h3>
              <CopyButton value={preview.snippet} />
            </div>
            <pre className={styles.snippet}>{preview.snippet}</pre>
          </div>

          <div>
            <h3>Termius fields</h3>
            <table className="table">
              <tbody>
                <tr>
                  <td className="muted">Host</td>
                  <td className="mono">{preview.termius.host}</td>
                </tr>
                <tr>
                  <td className="muted">Port</td>
                  <td className="mono">{preview.termius.port}</td>
                </tr>
                <tr>
                  <td className="muted">Remote forward</td>
                  <td className="mono">{preview.termius.remoteForward}</td>
                </tr>
              </tbody>
            </table>
          </div>

          <details>
            <summary className="small muted">Declaration JSON</summary>
            <pre className={styles.snippet}>{pretty(preview.declaration)}</pre>
          </details>

          {create.error ? <div className="errorBox">{describeError(create.error)}</div> : null}
        </>
      ) : null}

      {step === 3 ? (
        <>
          <CommandWatcher commandId={commandId} onSettled={settled} label="Create forward:" />
          <p className="small muted">
            The forward starts as <strong>pending</strong>. It becomes active only when a listener is
            observed on its bind address and port.
          </p>
          {preview ? (
            <div>
              <div className="row" style={{ justifyContent: "space-between" }}>
                <h3>Snippet</h3>
                <CopyButton value={preview.snippet} />
              </div>
              <pre className={styles.snippet}>{preview.snippet}</pre>
            </div>
          ) : null}
        </>
      ) : null}
    </Modal>
  );
}
