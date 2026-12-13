import { useEffect, useState } from "react";
import { WarningCircle } from "@phosphor-icons/react";
import { api, isProblemError } from "../../lib/data/client";
import type {
  DeviceSummary,
  DryRunResponse,
  ProblemBody,
} from "../../lib/data/contracts";
import { useRunCommand } from "../../lib/query/useRunCommand";
import { Button } from "../../components/Button";
import { CommandBanner } from "../../components/CommandBanner";
import { CopyButton } from "../../components/CopyButton";
import { Modal } from "../../components/Modal";
import styles from "./ForwardModal.module.css";

const DIRECTIONS = [
  { value: "remote", label: "Remote (-R)" },
  { value: "local", label: "Local (-L)" },
];

interface FormState {
  deviceId: string;
  direction: string;
  bindAddr: string;
  bindPort: string;
  targetHost: string;
  targetPort: string;
  protocol: string;
  enabled: boolean;
}

function freshForm(initialPort: number | null, devices: DeviceSummary[]): FormState {
  return {
    deviceId: devices[0]?.id ?? "",
    direction: "remote",
    bindAddr: "127.0.0.1",
    bindPort: initialPort ? String(initialPort) : "20010",
    targetHost: "127.0.0.1",
    targetPort: "8080",
    protocol: "tcp",
    enabled: true,
  };
}

export function ForwardModal({
  open,
  onClose,
  devices,
  devicesLoading,
  initialPort,
}: {
  open: boolean;
  onClose: () => void;
  devices: DeviceSummary[];
  devicesLoading: boolean;
  initialPort: number | null;
}) {
  const [step, setStep] = useState(1);
  const [form, setForm] = useState<FormState>(() => freshForm(initialPort, devices));
  const [dryRun, setDryRun] = useState<DryRunResponse | null>(null);
  const [problem, setProblem] = useState<ProblemBody | null>(null);
  const [fieldError, setFieldError] = useState<string | null>(null);
  const [dryLoading, setDryLoading] = useState(false);
  const runner = useRunCommand();

  useEffect(() => {
    if (!open) return;
    setStep(1);
    setDryRun(null);
    setProblem(null);
    setFieldError(null);
    setForm((current) => ({
      ...freshForm(initialPort, devices),
      deviceId: current.deviceId || devices[0]?.id || "",
    }));
    runner.reset();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [open, initialPort]);

  useEffect(() => {
    if (open && !form.deviceId && devices.length > 0) {
      setForm((current) => ({ ...current, deviceId: devices[0].id }));
    }
  }, [open, devices, form.deviceId]);

  function payload() {
    return {
      deviceId: form.deviceId,
      direction: form.direction,
      bindAddr: form.bindAddr,
      bindPort: Number(form.bindPort),
      targetHost: form.targetHost,
      targetPort: Number(form.targetPort),
      protocol: form.protocol,
      enabled: form.enabled,
    };
  }

  function validate(): string | null {
    if (!form.deviceId) return "Choose the owning device.";
    const bind = Number(form.bindPort);
    if (!Number.isInteger(bind) || bind < 20000 || bind > 29999) {
      return "Bind port must be an integer between 20000 and 29999.";
    }
    const target = Number(form.targetPort);
    if (!Number.isInteger(target) || target < 1 || target > 65535) {
      return "Target port must be an integer between 1 and 65535.";
    }
    if (!form.targetHost.trim()) return "Target host is required.";
    if (form.bindAddr !== "127.0.0.1") return "Bind address must be 127.0.0.1.";
    return null;
  }

  async function runDryRun() {
    const error = validate();
    if (error) {
      setFieldError(error);
      return;
    }
    setFieldError(null);
    setProblem(null);
    setDryLoading(true);
    try {
      const result = await api.post<DryRunResponse>("/forwards/dry-run", payload());
      setDryRun(result);
      setStep(2);
    } catch (caught) {
      if (isProblemError(caught)) {
        setProblem(caught.problem);
        setDryRun(null);
        setStep(2);
      } else {
        setFieldError((caught as Error).message);
      }
    } finally {
      setDryLoading(false);
    }
  }

  async function create() {
    if (!dryRun) return;
    setStep(3);
    const command = await runner.run(() => api.post<{ commandId: string }>("/forwards", payload()));
    if (command?.status === "applied") {
      // The list behind the modal refetches through useRunCommand invalidation.
    }
  }

  function close() {
    runner.reset();
    onClose();
  }

  const observed = dryRun?.observed ?? null;
  const collisions = (problem?.collisions as
    | Array<{ kind?: string; bindAddr?: string; port?: number; forwardId?: string }>
    | undefined) ?? [];

  return (
    <Modal
      open={open}
      title="New forward"
      description="Declare a loopback forward on the VPS, preview the exact diff, then confirm. Nothing is marked active until a listener is observed."
      onClose={close}
      wide
      footer={
        <>
          {step === 1 ? (
            <>
              <Button onClick={close}>Cancel</Button>
              <Button variant="primary" loading={dryLoading} onClick={runDryRun}>
                Dry run
              </Button>
            </>
          ) : null}
          {step === 2 ? (
            <>
              <Button onClick={() => setStep(1)}>Back</Button>
              {dryRun ? (
                <Button variant="primary" onClick={() => setStep(3)}>
                  Continue
                </Button>
              ) : null}
            </>
          ) : null}
          {step === 3 && runner.status !== "applied" ? (
            <>
              <Button onClick={() => setStep(2)} disabled={runner.status === "running"}>
                Back
              </Button>
              <Button
                variant="primary"
                loading={runner.status === "running"}
                onClick={create}
                disabled={!dryRun}
              >
                Create forward
              </Button>
            </>
          ) : null}
          {step === 3 && runner.status === "applied" ? (
            <Button variant="primary" onClick={close}>
              Done
            </Button>
          ) : null}
        </>
      }
    >
      <ol className={styles.steps} aria-label="New forward steps">
        <li className={step === 1 ? styles.stepActive : step > 1 ? styles.stepDone : styles.step}>
          <span>1</span> Form
        </li>
        <li className={step === 2 ? styles.stepActive : step > 2 ? styles.stepDone : styles.step}>
          <span>2</span> Preview
        </li>
        <li className={step === 3 ? styles.stepActive : styles.step}>
          <span>3</span> Create
        </li>
      </ol>

      {step === 1 ? (
        <div className={styles.formGrid}>
          <label className={styles.field}>
            <span>Device</span>
            <select
              data-autofocus
              value={form.deviceId}
              onChange={(event) => setForm({ ...form, deviceId: event.target.value })}
              disabled={devicesLoading}
            >
              <option value="">{devicesLoading ? "Loading devices…" : "Select a device"}</option>
              {devices.map((device) => (
                <option key={device.id} value={device.id}>
                  {device.name} ({device.id})
                </option>
              ))}
            </select>
          </label>
          <label className={styles.field}>
            <span>Direction</span>
            <select
              value={form.direction}
              onChange={(event) => setForm({ ...form, direction: event.target.value })}
            >
              {DIRECTIONS.map((direction) => (
                <option key={direction.value} value={direction.value}>
                  {direction.label}
                </option>
              ))}
            </select>
          </label>
          <label className={styles.field}>
            <span>Bind address</span>
            <input
              value={form.bindAddr}
              onChange={(event) => setForm({ ...form, bindAddr: event.target.value })}
            />
          </label>
          <label className={styles.field}>
            <span>Bind port (20000–29999)</span>
            <input
              type="number"
              inputMode="numeric"
              min={20000}
              max={29999}
              value={form.bindPort}
              onChange={(event) => setForm({ ...form, bindPort: event.target.value })}
            />
          </label>
          <label className={styles.field}>
            <span>Target host</span>
            <input
              value={form.targetHost}
              onChange={(event) => setForm({ ...form, targetHost: event.target.value })}
            />
          </label>
          <label className={styles.field}>
            <span>Target port (1–65535)</span>
            <input
              type="number"
              inputMode="numeric"
              min={1}
              max={65535}
              value={form.targetPort}
              onChange={(event) => setForm({ ...form, targetPort: event.target.value })}
            />
          </label>
          <label className={styles.field}>
            <span>Protocol</span>
            <select
              value={form.protocol}
              onChange={(event) => setForm({ ...form, protocol: event.target.value })}
            >
              <option value="tcp">TCP</option>
              <option value="http">HTTP</option>
            </select>
          </label>
          <label className={styles.check}>
            <input
              type="checkbox"
              checked={form.enabled}
              onChange={(event) => setForm({ ...form, enabled: event.target.checked })}
            />
            <span>Enabled</span>
          </label>
        </div>
      ) : null}

      {step === 2 ? (
        <div className={styles.preview}>
          {problem ? (
            <div className={styles.collision} role="alert">
              <WarningCircle size={19} aria-hidden="true" />
              <div>
                <strong>Collision — {problem.title}</strong>
                <p>{problem.detail}</p>
                {collisions.length > 0 ? (
                  <ul>
                    {collisions.map((collision, index) => (
                      <li key={index}>
                        {collision.kind ?? "declared"} on {collision.bindAddr}:
                        {collision.port}
                        {collision.forwardId ? ` — ${collision.forwardId}` : ""}
                      </li>
                    ))}
                  </ul>
                ) : null}
              </div>
            </div>
          ) : null}

          {dryRun ? (
            <>
              <section className={styles.previewBlock}>
                <h4>Diff</h4>
                <div className={styles.diff}>
                  {dryRun.diff.map((line, index) => (
                    <code
                      key={index}
                      className={
                        line.startsWith("+")
                          ? styles.add
                          : line.startsWith("!")
                            ? styles.warn
                            : line.startsWith("=")
                              ? styles.same
                              : styles.remove
                      }
                    >
                      {line}
                    </code>
                  ))}
                </div>
              </section>

              <section className={styles.previewBlock}>
                <h4>
                  SSH snippet <CopyButton value={dryRun.snippet} small />
                </h4>
                <pre className={styles.snippet}>{dryRun.snippet}</pre>
              </section>

              <section className={styles.previewBlock}>
                <h4>Termius fields</h4>
                <dl className={styles.termius}>
                  <div>
                    <dt>Host</dt>
                    <dd>{dryRun.termius.host}</dd>
                  </div>
                  <div>
                    <dt>Port</dt>
                    <dd>{dryRun.termius.port}</dd>
                  </div>
                  <div>
                    <dt>Remote forward</dt>
                    <dd>{dryRun.termius.remoteForward}</dd>
                  </div>
                </dl>
              </section>

              {observed ? (
                <div className={styles.observed}>
                  <strong>Listener already observed</strong>
                  <span>
                    {observed.bindAddr}:{observed.port} · session {observed.sessionId ?? "unknown"} ·{" "}
                    {observed.sshUser ?? "unknown user"}
                  </span>
                </div>
              ) : null}
              {dryRun.warnings.map((warning) => (
                <p key={warning} className={styles.warning}>
                  {warning}
                </p>
              ))}
            </>
          ) : null}
        </div>
      ) : null}

      {step === 3 ? (
        <div className={styles.confirm}>
          <h4>Confirm declaration</h4>
          <dl className={styles.summary}>
            <div>
              <dt>Bind</dt>
              <dd>
                {form.bindAddr}:{form.bindPort}
              </dd>
            </div>
            <div>
              <dt>Target</dt>
              <dd>
                {form.targetHost}:{form.targetPort}
              </dd>
            </div>
            <div>
              <dt>Protocol</dt>
              <dd>{form.protocol}</dd>
            </div>
            <div>
              <dt>Requested state</dt>
              <dd>{form.enabled ? "up" : "disabled"}</dd>
            </div>
          </dl>
          <p className={styles.note}>
            The forward starts as <strong>pending</strong> until the lab adapter observes a listener
            on the bind port. The API never marks it active optimistically.
          </p>
          <CommandBanner
            status={runner.status}
            detail={runner.detail}
            message={
              runner.status === "applied"
                ? "Forward created. Read-back will decide its status."
                : undefined
            }
          />
        </div>
      ) : null}

      {step === 1 && fieldError ? (
        <p className={styles.fieldError} role="alert">
          <WarningCircle size={15} /> {fieldError}
        </p>
      ) : null}
    </Modal>
  );
}
