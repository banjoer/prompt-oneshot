import { useState, type FormEvent } from "react";
import { Link, useNavigate, useParams } from "react-router";
import { useQuery } from "@tanstack/react-query";
import {
  ArrowLeft,
  Eye,
  EyeSlash,
  GitBranch,
  GitMerge,
  PencilSimple,
  WarningCircle,
} from "@phosphor-icons/react";
import {
  commandProblem,
  fetchAllDevices,
  fetchDevice,
  mergeDevice,
  patchDevice,
  runCommand,
  splitDevice,
} from "../../lib/data/client";
import type {
  CommandView,
  DeviceDetail,
  DeviceKind,
  DeviceSummary,
  EventView,
  InterfaceSummary,
} from "../../lib/data/contracts";
import {
  formatDateTime,
  formatRelative,
  KIND_LABEL,
} from "../../lib/data/models";
import { queryKeys } from "../../lib/query/keys";
import { queryClient } from "../../lib/query/client";
import { useModalAwareInterval, useNow } from "../../lib/hooks";
import {
  CommandProgress,
  CopyButton,
  DeviceGlyph,
  EmptyState,
  ErrorState,
  ForwardPill,
  Spinner,
  StatePill,
} from "../../components/ui/Bits";
import { Modal } from "../../components/ui/Modal";
import styles from "./DeviceDetailPage.module.css";

export function DeviceDetailPage() {
  const { deviceId = "" } = useParams();
  const navigate = useNavigate();
  const now = useNow(1000);
  const interval = useModalAwareInterval(15_000);
  const [dialog, setDialog] = useState<null | "rename" | "merge" | "split" | "ignore">(null);

  const detail = useQuery({
    queryKey: queryKeys.device(deviceId),
    queryFn: () => fetchDevice(deviceId),
    refetchInterval: interval,
  });

  async function refresh() {
    await Promise.all([
      queryClient.invalidateQueries({ queryKey: queryKeys.device(deviceId) }),
      queryClient.invalidateQueries({ queryKey: ["devices"] }),
      queryClient.invalidateQueries({ queryKey: queryKeys.status }),
      queryClient.invalidateQueries({ queryKey: ["forwards"] }),
      queryClient.invalidateQueries({ queryKey: ["audit"] }),
    ]);
  }

  if (detail.isPending) {
    return (
      <div className="page">
        <div className="loadingPage">
          <Spinner size={20} /> Loading device…
        </div>
      </div>
    );
  }

  if (detail.isError) {
    return (
      <div className="page">
        <Link to="/" className="btn btnSm btnGhost" style={{ alignSelf: "flex-start" }}>
          <ArrowLeft size={14} /> Devices
        </Link>
        <ErrorState
          title="Could not load this device"
          message={(detail.error as Error).message}
          action={
            <button type="button" className="btn btnSm" onClick={() => void detail.refetch()}>
              Try again
            </button>
          }
        />
      </div>
    );
  }

  const data: DeviceDetail = detail.data;
  const device = data.device;
  const firstSeen = device.firstSeen || device.createdAt;

  return (
    <div className="page">
      <nav className={styles.breadcrumb} aria-label="Breadcrumb">
        <Link to="/" className={styles.crumbLink}>
          <ArrowLeft size={14} /> Devices
        </Link>
        <span className={styles.crumbSep}>/</span>
        <span className={styles.crumbCurrent}>{device.name}</span>
      </nav>

      <header className={`panel ${styles.header}`}>
        <div className={styles.headerMain}>
          <div className={styles.identity}>
            <div className={styles.glyph} aria-hidden="true">
              <DeviceGlyph kind={device.kind} size={24} />
            </div>
            <div className={styles.titleBlock}>
              <div className={styles.titleRow}>
                <h1 className={styles.name}>{device.name}</h1>
                <StatePill state={device.state} />
              </div>
              <div className={styles.badges}>
                <span className="chip" data-tone="muted">
                  {KIND_LABEL[device.kind]}
                </span>
                <span className="chip" data-tone="accent">
                  {device.segment}
                </span>
                {device.intermittent ? (
                  <span className="chip" data-tone="warn">
                    intermittent
                  </span>
                ) : null}
                {device.needsReview ? (
                  <span className="chip" data-tone="warn">
                    needs review
                  </span>
                ) : null}
                {device.ignored ? (
                  <span className="chip" data-tone="muted">
                    ignored
                  </span>
                ) : null}
                <span className={styles.deviceId}>{device.id}</span>
              </div>
              {device.notes ? <p className={styles.notes}>{device.notes}</p> : null}
            </div>
          </div>

          <div className={styles.actions}>
            <button type="button" className="btn btnSm" onClick={() => setDialog("rename")}>
              <PencilSimple size={14} /> Rename
            </button>
            <button type="button" className="btn btnSm" onClick={() => setDialog("ignore")}>
              {device.ignored ? <Eye size={14} /> : <EyeSlash size={14} />}
              {device.ignored ? "Unignore" : "Ignore"}
            </button>
            <button type="button" className="btn btnSm" onClick={() => setDialog("merge")}>
              <GitMerge size={14} /> Merge
            </button>
            <button type="button" className="btn btnSm" onClick={() => setDialog("split")}>
              <GitBranch size={14} /> Split
            </button>
          </div>
        </div>

        <dl className={styles.meta}>
          <div>
            <dt>First seen</dt>
            <dd>{formatDateTime(firstSeen)}</dd>
          </div>
          <div>
            <dt>Last seen</dt>
            <dd>{formatRelative(device.lastSeen, now)}</dd>
          </div>
          <div>
            <dt>Interfaces</dt>
            <dd>{data.interfaces.length}</dd>
          </div>
          <div>
            <dt>Services</dt>
            <dd>{data.services.length}</dd>
          </div>
          <div>
            <dt>Forwards</dt>
            <dd>{data.forwards.length}</dd>
          </div>
          <div>
            <dt>Updated</dt>
            <dd>{formatDateTime(device.updatedAt)}</dd>
          </div>
        </dl>
      </header>

      <section className="panel">
        <div className="panelHeader">
          <div>
            <div className="sectionTitle">Interfaces</div>
            <div className="sectionHint">Every address this device has been seen at.</div>
          </div>
          <span className="chip" data-tone="muted">
            {data.interfaces.length}
          </span>
        </div>
        {data.interfaces.length === 0 ? (
          <EmptyState title="No interfaces yet" description="Presence is unknown until a sighting arrives." />
        ) : (
          <div className="tableWrap">
            <table className={`table ${styles.stackTable}`}>
              <thead>
                <tr>
                  <th>Type</th>
                  <th>Address</th>
                  <th>MAC</th>
                  <th>Segment</th>
                  <th>Source</th>
                  <th>Confidence</th>
                  <th>Last seen</th>
                </tr>
              </thead>
              <tbody>
                {data.interfaces.map((iface) => (
                  <tr key={iface.id}>
                    <td data-label="Type">
                      <span className="chip" data-tone={iface.type === "ssh" ? "accent" : "muted"}>
                        {iface.type}
                      </span>
                    </td>
                    <td className="mono" data-label="Address">{iface.ip}</td>
                    <td className="mono" data-label="MAC">{iface.mac || "—"}</td>
                    <td data-label="Segment">{iface.segment}</td>
                    <td data-label="Source">{iface.source}</td>
                    <td data-label="Confidence">
                      <span
                        className="chip"
                        data-tone={iface.confidence < 0.99 ? "warn" : "muted"}
                      >
                        {Math.round(iface.confidence * 100)}%
                      </span>
                    </td>
                    <td data-label="Last seen" title={iface.lastSeen}>{formatRelative(iface.lastSeen, now)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </section>

      <section className="panel">
        <div className="panelHeader">
          <div>
            <div className="sectionTitle">Services</div>
            <div className="sectionHint">Local services inventory for this device.</div>
          </div>
          <span className="chip" data-tone="muted">
            {data.services.length}
          </span>
        </div>
        {data.services.length === 0 ? (
          <EmptyState title="No services recorded" description="Agent or collector sightings can add services." />
        ) : (
          <div className="tableWrap">
            <table className={`table ${styles.stackTable}`}>
              <thead>
                <tr>
                  <th>Name</th>
                  <th>Local</th>
                  <th>VPS port</th>
                  <th>Protocol</th>
                  <th>Health path</th>
                </tr>
              </thead>
              <tbody>
                {data.services.map((service) => (
                  <tr key={service.id}>
                    <td data-label="Name">
                      <strong>{service.name}</strong>
                    </td>
                    <td className="mono" data-label="Local">
                      {service.localHost}:{service.localPort}
                    </td>
                    <td data-label="VPS port">{service.vpsPort ?? "—"}</td>
                    <td data-label="Protocol">{service.protocol}</td>
                    <td className="mono" data-label="Health path">{service.healthPath || "—"}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </section>

      <section className="panel">
        <div className="panelHeader">
          <div>
            <div className="sectionTitle">Forwards</div>
            <div className="sectionHint">Declared remote forwards and their observed listeners.</div>
          </div>
          <Link to={`/forwards?device=${encodeURIComponent(device.id)}`} className="btn btnSm">
            Open forwards
          </Link>
        </div>
        {data.forwards.length === 0 ? (
          <EmptyState
            title="No forward declarations"
            action={
              <Link className="btn btnSm" to="/forwards">
                Add a forward
              </Link>
            }
          />
        ) : (
          <div className="tableWrap">
            <table className={`table ${styles.stackTable}`}>
              <thead>
                <tr>
                  <th>Route</th>
                  <th>Status</th>
                  <th>Desired</th>
                  <th>Listener</th>
                  <th>Updated</th>
                  <th />
                </tr>
              </thead>
              <tbody>
                {data.forwards.map((forward) => (
                  <tr key={forward.id}>
                    <td className="mono" data-label="Route">
                      {forward.bindAddr}:{forward.bindPort} → {forward.targetHost}:{forward.targetPort}
                    </td>
                    <td data-label="Status">
                      <ForwardPill status={forward.status} />
                    </td>
                    <td data-label="Desired">{forward.desiredState}</td>
                    <td data-label="Listener">
                      {forward.listener ? (
                        <span className={styles.listener}>
                          session {forward.listener.sessionId || "unknown"}
                          <span className="muted">
                            {" "}
                            · {forward.listener.sshUser || "unknown user"}
                          </span>
                        </span>
                      ) : (
                        <span className="muted">none</span>
                      )}
                    </td>
                    <td data-label="Updated" title={forward.updatedAt}>{formatRelative(forward.updatedAt, now)}</td>
                    <td data-label="Snippet">
                      <CopyButton text={forward.snippet} label="Snippet" className="btnGhost" />
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </section>

      <section className="panel">
        <div className="panelHeader">
          <div>
            <div className="sectionTitle">Activity</div>
            <div className="sectionHint">Presence and forward transitions, newest first.</div>
          </div>
          <span className="chip" data-tone="muted">
            {data.events.length}
          </span>
        </div>
        <div className="panelBody">
          {data.events.length === 0 ? (
            <EmptyState title="No events yet" description="Presence transitions appear here." />
          ) : (
            <ol className={styles.timeline}>
              {data.events.map((event) => (
                <EventRow key={event.id} event={event} now={now} />
              ))}
            </ol>
          )}
        </div>
      </section>

      {dialog === "rename" ? (
        <RenameDialog
          device={device}
          onClose={() => setDialog(null)}
          onChanged={async () => {
            setDialog(null);
            await refresh();
          }}
        />
      ) : null}
      {dialog === "ignore" ? (
        <IgnoreDialog
          device={device}
          onClose={() => setDialog(null)}
          onChanged={async () => {
            setDialog(null);
            await refresh();
          }}
        />
      ) : null}
      {dialog === "merge" ? (
        <MergeDialog
          device={device}
          onClose={() => setDialog(null)}
          onMerged={async (targetId) => {
            setDialog(null);
            await refresh();
            navigate(`/devices/${targetId}`);
          }}
        />
      ) : null}
      {dialog === "split" ? (
        <SplitDialog
          device={device}
          interfaces={data.interfaces}
          onClose={() => setDialog(null)}
          onSplit={async (newDeviceId) => {
            setDialog(null);
            await refresh();
            if (newDeviceId) navigate(`/devices/${newDeviceId}`);
          }}
        />
      ) : null}
    </div>
  );
}

function EventRow({ event, now }: { event: EventView; now: number }) {
  const tone =
    event.eventType === "online"
      ? "online"
      : event.eventType === "offline"
        ? "offline"
        : "accent";
  const detail =
    event.detail && typeof event.detail === "object"
      ? (event.detail as Record<string, unknown>)
      : null;
  const status = detail && typeof detail.status === "string" ? detail.status : null;
  return (
    <li className={styles.event}>
      <span className={styles.eventMarker} data-tone={tone}>
        <span className="dot" data-tone={tone} />
      </span>
      <div className={styles.eventBody}>
        <div className={styles.eventTitle}>
          <span className={styles.eventType}>{event.eventType.replaceAll("_", " ")}</span>
          {status ? <span className="chip" data-tone="muted">{status}</span> : null}
          <span className={styles.eventTime} title={event.at}>
            {formatRelative(event.at, now)}
          </span>
        </div>
        <div className={styles.eventMeta}>
          {formatDateTime(event.at)}
          {detail ? (
            <span className={`mono ${styles.eventDetail}`}>
              {Object.entries(detail)
                .map(([key, value]) => `${key}=${String(value)}`)
                .join(" · ")}
            </span>
          ) : null}
        </div>
      </div>
    </li>
  );
}

function useAction() {
  const [busy, setBusy] = useState(false);
  const [command, setCommand] = useState<CommandView | null>(null);
  const [error, setError] = useState<string | null>(null);
  return { busy, setBusy, command, setCommand, error, setError };
}

function RenameDialog({
  device,
  onClose,
  onChanged,
}: {
  device: DeviceSummary;
  onClose: () => void;
  onChanged: () => Promise<void>;
}) {
  const [name, setName] = useState(device.name);
  const action = useAction();

  async function submit(event: FormEvent) {
    event.preventDefault();
    if (!name.trim() || action.busy) return;
    action.setBusy(true);
    action.setError(null);
    try {
      const { commandId } = await patchDevice(device.id, { name: name.trim() });
      const result = await runCommand(commandId, action.setCommand);
      if (result.status === "failed") throw new Error(commandProblem(result));
      await onChanged();
    } catch (error) {
      action.setError((error as Error).message);
    } finally {
      action.setBusy(false);
    }
  }

  return (
    <Modal
      title="Rename device"
      subtitle="Changes the display name only; identity stays attached to the device."
      onClose={onClose}
      busy={action.busy}
      size="sm"
      footer={
        <>
          <button type="button" className="btn" onClick={onClose} disabled={action.busy}>
            Cancel
          </button>
          <button
            type="submit"
            form="rename-form"
            className="btn btnPrimary"
            disabled={action.busy || !name.trim()}
          >
            {action.busy ? <Spinner /> : null}
            Save name
          </button>
        </>
      }
    >
      <form id="rename-form" onSubmit={submit} className="stack" style={{ gap: 12 }}>
        <label className="field">
          <span className="label">Display name</span>
          <input
            className="input"
            value={name}
            onChange={(event) => setName(event.target.value)}
            maxLength={120}
            data-autofocus
          />
        </label>
        <CommandProgress command={action.command} error={action.error} />
      </form>
    </Modal>
  );
}

function IgnoreDialog({
  device,
  onClose,
  onChanged,
}: {
  device: DeviceSummary;
  onClose: () => void;
  onChanged: () => Promise<void>;
}) {
  const action = useAction();
  async function run() {
    action.setBusy(true);
    action.setError(null);
    try {
      const { commandId } = await patchDevice(device.id, { ignored: !device.ignored });
      const result = await runCommand(commandId, action.setCommand);
      if (result.status === "failed") throw new Error(commandProblem(result));
      await onChanged();
    } catch (error) {
      action.setError((error as Error).message);
    } finally {
      action.setBusy(false);
    }
  }
  return (
    <Modal
      title={device.ignored ? "Unignore device" : "Ignore device"}
      onClose={onClose}
      busy={action.busy}
      size="sm"
      footer={
        <>
          <button type="button" className="btn" onClick={onClose} disabled={action.busy}>
            Cancel
          </button>
          <button type="button" className="btn btnPrimary" onClick={run} disabled={action.busy}>
            {action.busy ? <Spinner /> : null}
            {device.ignored ? "Unignore" : "Ignore"}
          </button>
        </>
      }
    >
      <div className="stack" style={{ gap: 12 }}>
        <p>
          {device.ignored
            ? `${device.name} will return to the dashboard and normal lists.`
            : `${device.name} will be hidden from the dashboard. Its history and forwards are kept.`}
        </p>
        <CommandProgress command={action.command} error={action.error} />
      </div>
    </Modal>
  );
}

function MergeDialog({
  device,
  onClose,
  onMerged,
}: {
  device: DeviceSummary;
  onClose: () => void;
  onMerged: (targetId: string) => Promise<void>;
}) {
  const [target, setTarget] = useState("");
  const action = useAction();
  const devices = useQuery({
    queryKey: queryKeys.allDevices,
    queryFn: fetchAllDevices,
    staleTime: 30_000,
  });
  const candidates = (devices.data || []).filter((item) => item.id !== device.id);

  async function submit(event: FormEvent) {
    event.preventDefault();
    if (!target || action.busy) return;
    action.setBusy(true);
    action.setError(null);
    try {
      const { commandId } = await mergeDevice(target, device.id);
      const result = await runCommand(commandId, action.setCommand);
      if (result.status === "failed") throw new Error(commandProblem(result));
      await onMerged(target);
    } catch (error) {
      action.setError((error as Error).message);
    } finally {
      action.setBusy(false);
    }
  }

  return (
    <Modal
      title="Merge this device"
      subtitle={`${device.name} becomes the source. Its interfaces, services and forwards move to the target.`}
      onClose={onClose}
      busy={action.busy}
      footer={
        <>
          <button type="button" className="btn" onClick={onClose} disabled={action.busy}>
            Cancel
          </button>
          <button
            type="submit"
            form="merge-form"
            className="btn btnDanger"
            disabled={action.busy || !target}
          >
            {action.busy ? <Spinner /> : null}
            Merge device
          </button>
        </>
      }
    >
      <form id="merge-form" onSubmit={submit} className="stack" style={{ gap: 12 }}>
        <label className="field">
          <span className="label">Target device</span>
          <select
            className="select"
            value={target}
            onChange={(event) => setTarget(event.target.value)}
            data-autofocus
            required
          >
            <option value="">Choose a surviving device…</option>
            {candidates.map((item) => (
              <option key={item.id} value={item.id}>
                {item.name} · {item.id}
              </option>
            ))}
          </select>
        </label>
        <div className="warnBox">
          <WarningCircle size={17} style={{ flex: "none", marginTop: 1 }} />
          <span>
            After the merge this device is deleted. Later sightings of its MAC resolve to the target.
          </span>
        </div>
        <CommandProgress command={action.command} error={action.error} />
      </form>
    </Modal>
  );
}

function SplitDialog({
  device,
  interfaces,
  onClose,
  onSplit,
}: {
  device: DeviceSummary;
  interfaces: InterfaceSummary[];
  onClose: () => void;
  onSplit: (newDeviceId: string | null) => Promise<void>;
}) {
  const [interfaceId, setInterfaceId] = useState(interfaces[0]?.id || "");
  const [name, setName] = useState("");
  const [kind, setKind] = useState<DeviceKind>("unknown");
  const action = useAction();

  async function submit(event: FormEvent) {
    event.preventDefault();
    if (!interfaceId || !name.trim() || action.busy) return;
    action.setBusy(true);
    action.setError(null);
    try {
      const { commandId } = await splitDevice(device.id, {
        interfaceId,
        name: name.trim(),
        kind,
      });
      const result = await runCommand(commandId, action.setCommand);
      if (result.status === "failed") throw new Error(commandProblem(result));
      const newId = result.result?.newDeviceId;
      await onSplit(typeof newId === "string" ? newId : null);
    } catch (error) {
      action.setError((error as Error).message);
    } finally {
      action.setBusy(false);
    }
  }

  return (
    <Modal
      title="Split an interface"
      subtitle="Move one interface into a newly named device. A split is written to audit."
      onClose={onClose}
      busy={action.busy}
      footer={
        <>
          <button type="button" className="btn" onClick={onClose} disabled={action.busy}>
            Cancel
          </button>
          <button
            type="submit"
            form="split-form"
            className="btn btnPrimary"
            disabled={action.busy || !interfaceId || !name.trim()}
          >
            {action.busy ? <Spinner /> : null}
            Create device
          </button>
        </>
      }
    >
      <form id="split-form" onSubmit={submit} className="stack" style={{ gap: 13 }}>
        <fieldset className={styles.fieldset}>
          <legend className="label">Interface to move</legend>
          {interfaces.length === 0 ? (
            <p className="muted">This device has no interfaces to split.</p>
          ) : (
            interfaces.map((iface) => (
              <label key={iface.id} className={styles.radioRow}>
                <input
                  type="radio"
                  name="split-interface"
                  value={iface.id}
                  checked={interfaceId === iface.id}
                  onChange={() => setInterfaceId(iface.id)}
                />
                <span className="mono">{iface.ip}</span>
                <span className="muted">
                  {iface.type} · {iface.mac || "no mac"}
                </span>
              </label>
            ))
          )}
        </fieldset>
        <label className="field">
          <span className="label">New device name</span>
          <input
            className="input"
            value={name}
            onChange={(event) => setName(event.target.value)}
            placeholder="e.g. camera-bridge"
            maxLength={120}
          />
        </label>
        <label className="field">
          <span className="label">Kind</span>
          <select
            className="select"
            value={kind}
            onChange={(event) => setKind(event.target.value as DeviceKind)}
          >
            {Object.entries(KIND_LABEL).map(([value, label]) => (
              <option key={value} value={value}>
                {label}
              </option>
            ))}
          </select>
        </label>
        <CommandProgress command={action.command} error={action.error} />
      </form>
    </Modal>
  );
}
