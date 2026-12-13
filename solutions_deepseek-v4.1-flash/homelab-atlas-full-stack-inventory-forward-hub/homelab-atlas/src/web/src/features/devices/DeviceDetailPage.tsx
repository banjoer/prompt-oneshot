import { useMemo, useState, type FormEvent } from "react";
import { Link, useNavigate, useParams } from "react-router";
import { useQuery } from "@tanstack/react-query";
import {
  ArrowLeft,
  ArrowsLeftRight,
  Eye,
  EyeSlash,
  GitFork,
  GitMerge,
  PencilSimple,
} from "@phosphor-icons/react";

import { api } from "../../lib/data/client";
import type { DeviceDetail, EventView, ForwardView, InterfaceView } from "../../lib/data/contracts";
import {
  absoluteTime,
  forwardStatusLabel,
  forwardTone,
  kindLabel,
  relativeTime,
  stateTone,
} from "../../lib/data/models";
import { keys } from "../../lib/query/keys";
import { useClockOffset } from "../../lib/query/hooks";
import { useCommands } from "../../lib/query/commands";
import { StateDot } from "../../components/StateChip";
import { Modal } from "../../components/Modal";
import styles from "./DeviceDetailPage.module.css";

type ModalKind = "rename" | "merge" | "split" | null;

export function DeviceDetailPage() {
  const { id = "" } = useParams();
  const navigate = useNavigate();
  const offset = useClockOffset();
  const { runCommand } = useCommands();
  const [modal, setModal] = useState<ModalKind>(null);
  const [busy, setBusy] = useState(false);
  const [actionError, setActionError] = useState<string | null>(null);

  const detailQuery = useQuery({
    queryKey: keys.device(id),
    queryFn: () => api.device(id),
    enabled: Boolean(id),
  });

  const detail = detailQuery.data;
  const device = detail?.device;

  const firstSeen = useMemo(() => {
    if (!detail) return null;
    const times = detail.interfaces.map((iface) => iface.firstSeen).filter(Boolean);
    times.push(detail.device.createdAt);
    return times.sort()[0] ?? null;
  }, [detail]);

  const toggleIgnored = async () => {
    if (!device) return;
    setBusy(true);
    setActionError(null);
    try {
      const response = await api.patchDevice(id, { ignored: !device.ignored });
      const command = await runCommand(response.commandId, device.ignored ? "Unignore device" : "Ignore device");
      if (command.status !== "applied") {
        setActionError(command.problem?.detail || "The change did not apply.");
      }
    } catch (exc) {
      setActionError(exc instanceof Error ? exc.message : "Request failed.");
    } finally {
      setBusy(false);
    }
  };

  if (detailQuery.isLoading) {
    return (
      <div className="page">
        <div className="loading">Loading device…</div>
      </div>
    );
  }

  if (detailQuery.isError || !detail || !device) {
    return (
      <div className="page">
        <div className="breadcrumb">
          <Link to="/">Devices</Link>
          <span>/</span>
          <span>{id}</span>
        </div>
        <div className="error-state" role="alert">
          <p>{detailQuery.error?.message ?? "Device not found."}</p>
          <Link className="btn" to="/">
            Back to devices
          </Link>
        </div>
      </div>
    );
  }

  return (
    <div className="page">
      <div className="breadcrumb">
        <Link to="/">
          <ArrowLeft size={13} /> Devices
        </Link>
        <span>/</span>
        <span>{device.name}</span>
      </div>

      <header className={`card card-pad ${styles.head}`}>
        <div>
          <div className={styles.titleRow}>
            <h1>{device.name}</h1>
            <span className={`chip ${stateTone(device.state)}`}>
              <StateDot state={device.state} />
              {device.state}
            </span>
            {device.ignored ? <span className="chip chip-offline">ignored</span> : null}
            {device.needsReview ? <span className="chip chip-review">needs review</span> : null}
            {device.intermittent ? <span className="chip chip-warn">intermittent</span> : null}
          </div>
          <p className="muted small mono">{device.id}</p>
          {device.notes ? <p className={styles.notes}>{device.notes}</p> : null}
        </div>
        <div className={styles.actions}>
          <button type="button" className="btn btn-sm" onClick={() => setModal("rename")} disabled={busy}>
            <PencilSimple size={15} /> Rename
          </button>
          <button type="button" className="btn btn-sm" onClick={() => setModal("merge")} disabled={busy}>
            <GitMerge size={15} /> Merge
          </button>
          <button type="button" className="btn btn-sm" onClick={() => setModal("split")} disabled={busy}>
            <GitFork size={15} /> Split
          </button>
          <button type="button" className="btn btn-sm" onClick={toggleIgnored} disabled={busy}>
            {device.ignored ? <Eye size={15} /> : <EyeSlash size={15} />}
            {device.ignored ? "Unignore" : "Ignore"}
          </button>
        </div>
      </header>

      {actionError ? (
        <div className="error-state" role="alert">
          {actionError}
        </div>
      ) : null}

      <section className="card card-pad">
        <div className="kv-grid">
          <div>
            <div className="kv-label">Kind</div>
            <div className="kv-value">{kindLabel(device.kind)}</div>
          </div>
          <div>
            <div className="kv-label">Segment</div>
            <div className="kv-value" style={{ textTransform: "capitalize" }}>
              {device.segment}
            </div>
          </div>
          <div>
            <div className="kv-label">First seen</div>
            <div className="kv-value">{firstSeen ? absoluteTime(firstSeen) : "—"}</div>
          </div>
          <div>
            <div className="kv-label">Last seen</div>
            <div className="kv-value">
              {device.lastSeen ? `${relativeTime(device.lastSeen, offset)} · ${absoluteTime(device.lastSeen)}` : "never"}
            </div>
          </div>
          <div>
            <div className="kv-label">Forwards</div>
            <div className="kv-value">{detail.forwards.length}</div>
          </div>
          <div>
            <div className="kv-label">Services</div>
            <div className="kv-value">{detail.services.length}</div>
          </div>
        </div>
      </section>

      <section className="card card-pad">
        <div className="section-head">
          <h2>Interfaces</h2>
          <span className="muted small">{detail.interfaces.length}</span>
        </div>
        {detail.interfaces.length === 0 ? (
          <div className="empty">No interfaces observed yet.</div>
        ) : (
          <div className="table-wrap">
            <table>
              <thead>
                <tr>
                  <th scope="col">Type</th>
                  <th scope="col">IP</th>
                  <th scope="col">MAC</th>
                  <th scope="col">Segment</th>
                  <th scope="col">Source</th>
                  <th scope="col">Confidence</th>
                  <th scope="col">Last seen</th>
                </tr>
              </thead>
              <tbody>
                {detail.interfaces.map((iface) => (
                  <InterfaceRow key={iface.id} iface={iface} offset={offset} />
                ))}
              </tbody>
            </table>
          </div>
        )}
      </section>

      <div className={styles.twoCol}>
        <section className="card card-pad">
          <div className="section-head">
            <h2>Services</h2>
            <span className="muted small">{detail.services.length}</span>
          </div>
          {detail.services.length === 0 ? (
            <div className="empty">No services recorded.</div>
          ) : (
            <div className="table-wrap">
              <table>
                <thead>
                  <tr>
                    <th scope="col">Name</th>
                    <th scope="col">Local</th>
                    <th scope="col">VPS</th>
                    <th scope="col">Proto</th>
                  </tr>
                </thead>
                <tbody>
                  {detail.services.map((service) => (
                    <tr key={service.id}>
                      <td>
                        {service.name}
                        {service.healthPath ? (
                          <div className="muted small mono">{service.healthPath}</div>
                        ) : null}
                      </td>
                      <td className="mono">
                        {service.localHost}:{service.localPort}
                      </td>
                      <td className="mono">{service.vpsPort ?? "—"}</td>
                      <td>{service.protocol}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </section>

        <section className="card card-pad">
          <div className="section-head">
            <h2>
              <ArrowsLeftRight size={17} aria-hidden="true" /> Forwards
            </h2>
            <Link className="small" to="/forwards">
              Manage
            </Link>
          </div>
          {detail.forwards.length === 0 ? (
            <div className="empty">No forward declarations.</div>
          ) : (
            <div className={styles.forwardList}>
              {detail.forwards.map((forward) => (
                <ForwardLine key={forward.id} forward={forward} offset={offset} />
              ))}
            </div>
          )}
        </section>
      </div>

      <section className="card card-pad">
        <div className="section-head">
          <h2>Activity</h2>
          <span className="muted small">{detail.events.length} event(s)</span>
        </div>
        {detail.events.length === 0 ? (
          <div className="empty">No transitions recorded.</div>
        ) : (
          <div className="timeline">
            {detail.events.map((event) => (
              <EventRow key={event.id} event={event} offset={offset} />
            ))}
          </div>
        )}
      </section>

      {modal === "rename" ? (
        <RenameModal
          current={device.name}
          onClose={() => setModal(null)}
          onSubmit={async (name) => {
            const response = await api.patchDevice(id, { name });
            const command = await runCommand(response.commandId, "Rename device");
            if (command.status === "applied") setModal(null);
          }}
        />
      ) : null}

      {modal === "merge" ? (
        <MergeModal
          source={device}
          onClose={() => setModal(null)}
          onSubmit={async (targetId) => {
            const response = await api.mergeDevice(targetId, id);
            const command = await runCommand(response.commandId, "Merge device");
            if (command.status === "applied") {
              setModal(null);
              navigate(`/devices/${targetId}`);
            }
          }}
        />
      ) : null}

      {modal === "split" ? (
        <SplitModal
          device={device}
          interfaces={detail.interfaces}
          onClose={() => setModal(null)}
          onSubmit={async (body) => {
            const response = await api.splitDevice(id, body);
            const command = await runCommand(response.commandId, "Split interface");
            if (command.status === "applied") {
              setModal(null);
              const newId =
                typeof command.result?.deviceId === "string" ? command.result.deviceId : null;
              if (newId) navigate(`/devices/${newId}`);
            }
          }}
        />
      ) : null}
    </div>
  );
}

function InterfaceRow({ iface, offset }: { iface: InterfaceView; offset: number }) {
  return (
    <tr>
      <td style={{ textTransform: "capitalize" }}>{iface.type}</td>
      <td className="mono">{iface.ip}</td>
      <td className="mono">{iface.mac ?? "—"}</td>
      <td style={{ textTransform: "capitalize" }}>{iface.segment}</td>
      <td>{iface.source}</td>
      <td>
        <span className={`chip ${iface.confidence < 1 ? "chip-review" : ""}`}>
          {iface.confidence.toFixed(2)}
        </span>
      </td>
      <td className="nowrap">{relativeTime(iface.lastSeen, offset)}</td>
    </tr>
  );
}

function ForwardLine({ forward, offset }: { forward: ForwardView; offset: number }) {
  return (
    <div className={styles.forwardLine}>
      <div>
        <div className="mono">
          {forward.bindAddr}:{forward.bindPort} → {forward.targetHost}:{forward.targetPort}
        </div>
        <div className="muted small">
          {forward.listener
            ? `listener ${forward.listener.sshUser ?? "unknown"} · ${forward.listener.sessionId ?? "no session"}`
            : "no listener observed"}
        </div>
      </div>
      <div className={styles.forwardMeta}>
        <span className={`chip ${forwardTone(forward.status)}`}>
          {forwardStatusLabel(forward.status)}
        </span>
        <span className="muted small">{relativeTime(forward.updatedAt, offset)}</span>
      </div>
    </div>
  );
}

function EventRow({ event, offset }: { event: EventView; offset: number }) {
  const tone =
    event.eventType === "online" ? "online" : event.eventType === "offline" ? "offline" : "";
  return (
    <div className="timeline-item">
      <span className={`timeline-dot ${tone}`} aria-hidden="true" />
      <div>
        <div style={{ fontWeight: 550 }}>{event.eventType}</div>
        {event.detail ? (
          <div className="muted small mono">{JSON.stringify(event.detail)}</div>
        ) : null}
      </div>
      <div className="muted small nowrap" title={absoluteTime(event.at)}>
        {relativeTime(event.at, offset)}
      </div>
    </div>
  );
}

function RenameModal({
  current,
  onClose,
  onSubmit,
}: {
  current: string;
  onClose: () => void;
  onSubmit: (name: string) => Promise<void>;
}) {
  const [name, setName] = useState(current);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const submit = async (event: FormEvent) => {
    event.preventDefault();
    if (!name.trim()) {
      setError("Name cannot be empty.");
      return;
    }
    setBusy(true);
    setError(null);
    try {
      await onSubmit(name.trim());
    } catch (exc) {
      setError(exc instanceof Error ? exc.message : "Rename failed.");
    } finally {
      setBusy(false);
    }
  };

  return (
    <Modal
      title="Rename device"
      subtitle="The display name changes; the id never does."
      onClose={busy ? () => undefined : onClose}
      footer={
        <>
          <button type="button" className="btn" onClick={onClose} disabled={busy}>
            Cancel
          </button>
          <button type="submit" form="rename-form" className="btn btn-primary" disabled={busy}>
            {busy ? "Applying…" : "Rename"}
          </button>
        </>
      }
    >
      <form id="rename-form" onSubmit={submit} className="field">
        <label htmlFor="rename-name">Display name</label>
        <input
          id="rename-name"
          className="input"
          value={name}
          onChange={(event) => setName(event.target.value)}
        />
        {error ? <div className="error-state">{error}</div> : null}
      </form>
    </Modal>
  );
}

function MergeModal({
  source,
  onClose,
  onSubmit,
}: {
  source: DeviceDetail["device"];
  onClose: () => void;
  onSubmit: (targetId: string) => Promise<void>;
}) {
  const [target, setTarget] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const devicesQuery = useQuery({
    queryKey: keys.devices({ scope: "merge-options" }),
    queryFn: () => api.devices({ limit: 200, sort: "name" }),
  });

  const submit = async (event: FormEvent) => {
    event.preventDefault();
    if (!target) {
      setError("Pick a target device.");
      return;
    }
    setBusy(true);
    setError(null);
    try {
      await onSubmit(target);
    } catch (exc) {
      setError(exc instanceof Error ? exc.message : "Merge failed.");
    } finally {
      setBusy(false);
    }
  };

  return (
    <Modal
      title="Merge device"
      subtitle={`Move everything from “${source.name}” into a surviving device.`}
      onClose={busy ? () => undefined : onClose}
      footer={
        <>
          <button type="button" className="btn" onClick={onClose} disabled={busy}>
            Cancel
          </button>
          <button type="submit" form="merge-form" className="btn btn-primary" disabled={busy}>
            {busy ? "Merging…" : "Merge"}
          </button>
        </>
      }
    >
      <form id="merge-form" onSubmit={submit} className="field">
        <label htmlFor="merge-target">Surviving device</label>
        <select
          id="merge-target"
          className="select"
          value={target}
          onChange={(event) => setTarget(event.target.value)}
        >
          <option value="">Choose a device…</option>
          {(devicesQuery.data?.items ?? [])
            .filter((device) => device.id !== source.id)
            .map((device) => (
              <option key={device.id} value={device.id}>
                {device.name} · {device.id}
              </option>
            ))}
        </select>
        <p className="hint">
          Interfaces, services and forwards move to the target. The source row is deleted and
          later sightings of its MACs resolve to the survivor.
        </p>
        {devicesQuery.isLoading ? <div className="loading">Loading devices…</div> : null}
        {error ? <div className="error-state">{error}</div> : null}
      </form>
    </Modal>
  );
}

function SplitModal({
  device,
  interfaces,
  onClose,
  onSubmit,
}: {
  device: DeviceDetail["device"];
  interfaces: InterfaceView[];
  onClose: () => void;
  onSubmit: (body: { interfaceId: string; name: string; kind?: string }) => Promise<void>;
}) {
  const [interfaceId, setInterfaceId] = useState(interfaces[0]?.id ?? "");
  const [name, setName] = useState(`${device.name} (split)`);
  const [kind, setKind] = useState("other");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const submit = async (event: FormEvent) => {
    event.preventDefault();
    if (!interfaceId || !name.trim()) {
      setError("Pick an interface and a name.");
      return;
    }
    setBusy(true);
    setError(null);
    try {
      await onSubmit({ interfaceId, name: name.trim(), kind });
    } catch (exc) {
      setError(exc instanceof Error ? exc.message : "Split failed.");
    } finally {
      setBusy(false);
    }
  };

  return (
    <Modal
      title="Split interface"
      subtitle="Move one interface into a newly named device."
      onClose={busy ? () => undefined : onClose}
      footer={
        <>
          <button type="button" className="btn" onClick={onClose} disabled={busy}>
            Cancel
          </button>
          <button type="submit" form="split-form" className="btn btn-primary" disabled={busy}>
            {busy ? "Splitting…" : "Split"}
          </button>
        </>
      }
    >
      <form id="split-form" onSubmit={submit} className="form-grid">
        <div className="field span-2">
          <label htmlFor="split-interface">Interface</label>
          <select
            id="split-interface"
            className="select"
            value={interfaceId}
            onChange={(event) => setInterfaceId(event.target.value)}
          >
            {interfaces.map((iface) => (
              <option key={iface.id} value={iface.id}>
                {iface.type} · {iface.ip}
              </option>
            ))}
          </select>
        </div>
        <div className="field">
          <label htmlFor="split-name">New device name</label>
          <input
            id="split-name"
            className="input"
            value={name}
            onChange={(event) => setName(event.target.value)}
          />
        </div>
        <div className="field">
          <label htmlFor="split-kind">Kind</label>
          <select
            id="split-kind"
            className="select"
            value={kind}
            onChange={(event) => setKind(event.target.value)}
          >
            {["other", "server", "laptop", "phone", "printer", "shelly", "iot", "unknown"].map(
              (value) => (
                <option key={value} value={value}>
                  {value}
                </option>
              ),
            )}
          </select>
        </div>
        {error ? (
          <div className="error-state span-2" role="alert">
            {error}
          </div>
        ) : null}
      </form>
    </Modal>
  );
}
