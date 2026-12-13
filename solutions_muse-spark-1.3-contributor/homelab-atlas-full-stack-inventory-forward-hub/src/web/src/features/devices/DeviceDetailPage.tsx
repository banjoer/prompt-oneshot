import { useEffect, useState } from "react";
import { Link, useNavigate, useParams } from "react-router";
import { useQuery } from "@tanstack/react-query";
import {
  ArrowLeft,
  ArrowsMerge,
  Eye,
  EyeSlash,
  PencilSimple,
  Scissors,
  WarningCircle,
} from "@phosphor-icons/react";
import { api } from "../../lib/data/client";
import type {
  CommandView,
  DeviceDetailResponse,
  DeviceListResponse,
  DeviceSummary,
} from "../../lib/data/contracts";
import {
  confidenceLabel,
  formatAge,
  formatTimestamp,
  kindLabel,
  segmentLabel,
} from "../../lib/data/models";
import { keys } from "../../lib/query/keys";
import { useRunCommand } from "../../lib/query/useRunCommand";
import { useClockOffset } from "../../lib/query/hooks";
import { Button } from "../../components/Button";
import { CommandBanner } from "../../components/CommandBanner";
import { EmptyState, ErrorState, LoadingState } from "../../components/PageState";
import { Modal } from "../../components/Modal";
import { StatusPill } from "../../components/StatusPill";
import styles from "./DeviceDetailPage.module.css";

const KIND_OPTIONS = [
  "unknown",
  "phone",
  "printer",
  "laptop",
  "server",
  "vps",
  "shelly",
  "iot",
  "other",
];

const EVENT_LABELS: Record<string, string> = {
  online: "Came online",
  offline: "Went offline",
  renamed: "Renamed",
  merged: "Merged into this device",
  split_out: "Interface split out",
  split_in: "Created by split",
  forward_created: "Forward created",
  forward_verified: "Forward verified",
  forward_unverified: "Forward not observed",
  forward_disabled: "Forward disabled",
  forward_deleted: "Forward deleted",
  forward_delete_blocked: "Forward delete blocked",
  listener_attached: "Listener attached",
  listener_detached: "Listener detached",
  clock_changed: "Demo clock changed",
};

function eventLabel(type: string): string {
  return EVENT_LABELS[type] || type.replaceAll("_", " ");
}

export function DeviceDetailPage() {
  const { id = "" } = useParams();
  const navigate = useNavigate();
  const offset = useClockOffset();
  const [renameOpen, setRenameOpen] = useState(false);
  const [mergeOpen, setMergeOpen] = useState(false);
  const [splitOpen, setSplitOpen] = useState(false);
  const runner = useRunCommand();

  const query = useQuery({
    queryKey: keys.device(id),
    queryFn: () => api.get<DeviceDetailResponse>(`/devices/${id}`),
    refetchInterval: renameOpen || mergeOpen || splitOpen ? false : 15000,
  });

  const allDevices = useQuery({
    queryKey: keys.allDevices,
    queryFn: () => api.get<DeviceListResponse>("/devices?limit=200"),
    enabled: mergeOpen,
  });

  if (query.isLoading) {
    return <LoadingState label="Reading device detail…" rows={7} />;
  }
  if (query.isError) {
    return <ErrorState error={query.error} onRetry={() => query.refetch()} />;
  }
  if (!query.data) {
    return <LoadingState label="Reading device detail…" rows={4} />;
  }

  const { device, interfaces, services, forwards, events } = query.data;
  const modalBusy = runner.status === "running";

  async function toggleIgnored() {
    await runner.run(() =>
      api.patch<{ commandId: string }>(`/devices/${device.id}`, { ignored: !device.ignored }),
    );
  }

  return (
    <div className={styles.page}>
      <div className={styles.breadcrumb}>
        <Link to="/">
          <ArrowLeft size={14} aria-hidden="true" /> Devices
        </Link>
        <span aria-hidden="true">/</span>
        <span>{device.name}</span>
      </div>

      <section className={styles.header}>
        <div className={styles.titleBlock}>
          <div className={styles.titleRow}>
            <h2>{device.name}</h2>
            <StatusPill status={device.state} />
            {device.ignored ? <StatusPill status="neutral" label="Ignored" /> : null}
            {device.intermittent ? <StatusPill status="review" label="Intermittent" /> : null}
          </div>
          <div className={styles.metaRow}>
            <span>{kindLabel(device.kind)}</span>
            <span className={styles.dot} aria-hidden="true" />
            <span>{segmentLabel(device.segment)} segment</span>
            <span className={styles.dot} aria-hidden="true" />
            <span>
              First seen{" "}
              <strong title={formatTimestamp(device.firstSeen, offset)}>
                {formatAge(device.firstSeen, offset)}
              </strong>
            </span>
            <span className={styles.dot} aria-hidden="true" />
            <span>
              Last seen{" "}
              <strong title={formatTimestamp(device.lastSeen, offset)}>
                {formatAge(device.lastSeen, offset)}
              </strong>
            </span>
          </div>
          {device.notes ? <p className={styles.notes}>{device.notes}</p> : null}
        </div>
        <div className={styles.actions}>
          <Button size="sm" icon={<PencilSimple size={15} />} onClick={() => setRenameOpen(true)}>
            Rename
          </Button>
          <Button
            size="sm"
            icon={device.ignored ? <Eye size={15} /> : <EyeSlash size={15} />}
            onClick={toggleIgnored}
            disabled={modalBusy}
          >
            {device.ignored ? "Unignore" : "Ignore"}
          </Button>
          <Button
            size="sm"
            icon={<ArrowsMerge size={15} />}
            onClick={() => setMergeOpen(true)}
            disabled={device.ignored}
          >
            Merge
          </Button>
          <Button
            size="sm"
            icon={<Scissors size={15} />}
            onClick={() => setSplitOpen(true)}
            disabled={device.ignored || interfaces.length === 0}
          >
            Split
          </Button>
        </div>
      </section>

      <CommandBanner status={runner.status} detail={runner.detail} />

      <section className={styles.panel} aria-labelledby="interfaces-heading">
        <div className={styles.panelHead}>
          <h3 id="interfaces-heading">Interfaces</h3>
          <span className={styles.panelCount}>{interfaces.length}</span>
        </div>
        {interfaces.length === 0 ? (
          <EmptyState title="No interfaces yet" detail="The next ingest that identifies this device will add one." />
        ) : (
          <div className={styles.tableWrap}>
            <table className={styles.table}>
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
                {interfaces.map((iface) => (
                  <tr key={iface.id}>
                    <td data-label="Type">
                      <span className={styles.ifType}>{iface.type}</span>
                    </td>
                    <td data-label="IP">
                      <code>{iface.ip}</code>
                    </td>
                    <td data-label="MAC">
                      <code>{iface.mac ?? "—"}</code>
                    </td>
                    <td data-label="Segment">{segmentLabel(iface.segment)}</td>
                    <td data-label="Source">{iface.source}</td>
                    <td data-label="Confidence">
                      <span
                        className={
                          iface.confidence < 0.999 ? styles.reviewConfidence : styles.confidence
                        }
                      >
                        {confidenceLabel(iface.confidence)}
                      </span>
                    </td>
                    <td data-label="Last seen" title={formatTimestamp(iface.lastSeen, offset)}>
                      {formatAge(iface.lastSeen, offset)}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </section>

      <div className={styles.twoCol}>
        <section className={styles.panel} aria-labelledby="services-heading">
          <div className={styles.panelHead}>
            <h3 id="services-heading">Services</h3>
            <span className={styles.panelCount}>{services.length}</span>
          </div>
          {services.length === 0 ? (
            <EmptyState title="No services" detail="Agent inventory and manual entries appear here." />
          ) : (
            <ul className={styles.list}>
              {services.map((service) => (
                <li key={service.id} className={styles.listItem}>
                  <div>
                    <strong>{service.name}</strong>
                    <div className={styles.subtle}>
                      <code>
                        {service.localHost}:{service.localPort}
                      </code>
                      {service.vpsPort ? <span> → VPS {service.vpsPort}</span> : null}
                      {service.healthPath ? <span> · {service.healthPath}</span> : null}
                    </div>
                  </div>
                  <span className={styles.tag}>{service.protocol}</span>
                </li>
              ))}
            </ul>
          )}
        </section>

        <section className={styles.panel} aria-labelledby="forwards-heading">
          <div className={styles.panelHead}>
            <h3 id="forwards-heading">Forwards</h3>
            <Link to="/forwards" className={styles.panelLink}>
              Manage
            </Link>
          </div>
          {forwards.length === 0 ? (
            <EmptyState title="No forwards" detail="Create one on the Forwards page to make a service reachable." />
          ) : (
            <ul className={styles.list}>
              {forwards.map((forward) => (
                <li key={forward.id} className={styles.listItem}>
                  <div>
                    <div className={styles.forwardLine}>
                      <code>
                        {forward.bindAddr}:{forward.bindPort}
                      </code>
                      <span aria-hidden="true">→</span>
                      <code>
                        {forward.targetHost}:{forward.targetPort}
                      </code>
                    </div>
                    <div className={styles.subtle}>
                      {forward.listener?.sessionId
                        ? `session ${forward.listener.sessionId} · ${forward.listener.sshUser ?? "unknown user"}`
                        : "no listener observed"}
                    </div>
                  </div>
                  <StatusPill status={forward.status} />
                </li>
              ))}
            </ul>
          )}
        </section>
      </div>

      <section className={styles.panel} aria-labelledby="activity-heading">
        <div className={styles.panelHead}>
          <h3 id="activity-heading">Activity</h3>
          <span className={styles.panelCount}>{events.length}</span>
        </div>
        {events.length === 0 ? (
          <EmptyState
            title="No events yet"
            detail="Presence transitions, forward verification, and identity changes will appear here."
          />
        ) : (
          <ol className={styles.timeline}>
            {events
              .slice()
              .reverse()
              .map((event) => (
                <li key={event.id} className={styles.event}>
                  <span className={styles.eventDot} aria-hidden="true" />
                  <div className={styles.eventBody}>
                    <div className={styles.eventHead}>
                      <strong>{eventLabel(event.eventType)}</strong>
                      <span title={formatTimestamp(event.at, offset)}>
                        {formatAge(event.at, offset)}
                      </span>
                    </div>
                    <div className={styles.eventMeta}>
                      <span className={styles.eventType}>{event.eventType}</span>
                      {event.detail ? (
                        <code className={styles.eventDetail}>
                          {JSON.stringify(event.detail).slice(0, 180)}
                        </code>
                      ) : null}
                    </div>
                  </div>
                </li>
              ))}
          </ol>
        )}
      </section>

      <RenameModal
        open={renameOpen}
        initial={device.name}
        busy={modalBusy}
        onClose={() => {
          setRenameOpen(false);
          runner.reset();
        }}
        onSubmit={async (name) => {
          const command = await runner.run(() =>
            api.patch<{ commandId: string }>(`/devices/${device.id}`, { name }),
          );
          if (command?.status === "applied") setRenameOpen(false);
        }}
      />

      <MergeModal
        open={mergeOpen}
        device={device}
        candidates={allDevices.data?.items ?? []}
        loading={allDevices.isLoading}
        busy={modalBusy}
        onClose={() => {
          setMergeOpen(false);
          runner.reset();
        }}
        onSubmit={async (targetId) => {
          const command = await runner.run(() =>
            api.post<{ commandId: string }>(`/devices/${targetId}/merge`, {
              sourceId: device.id,
            }),
          );
          if (command?.status === "applied") {
            setMergeOpen(false);
            navigate(`/devices/${targetId}`);
          }
        }}
      />

      <SplitModal
        open={splitOpen}
        interfaces={interfaces}
        busy={modalBusy}
        onClose={() => {
          setSplitOpen(false);
          runner.reset();
        }}
        onSubmit={async (interfaceId, name, kind) => {
          const command: CommandView | null = await runner.run(() =>
            api.post<{ commandId: string }>(`/devices/${device.id}/split`, {
              interfaceId,
              name,
              kind,
            }),
          );
          if (command?.status === "applied") {
            setSplitOpen(false);
            const result = command.result as { deviceId?: string } | null;
            if (result?.deviceId) navigate(`/devices/${result.deviceId}`);
          }
        }}
      />
    </div>
  );
}

function RenameModal({
  open,
  initial,
  busy,
  onClose,
  onSubmit,
}: {
  open: boolean;
  initial: string;
  busy: boolean;
  onClose: () => void;
  onSubmit: (name: string) => Promise<void>;
}) {
  const [name, setName] = useState(initial);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (open) {
      setName(initial);
      setError(null);
    }
  }, [open, initial]);

  return (
    <Modal
      open={open}
      title="Rename device"
      description="The display name changes everywhere; interfaces and history stay attached."
      onClose={onClose}
      footer={
        <>
          <Button onClick={onClose}>Cancel</Button>
          <Button
            variant="primary"
            loading={busy}
            onClick={async () => {
              if (!name.trim()) {
                setError("Enter a device name.");
                return;
              }
              setError(null);
              await onSubmit(name.trim());
            }}
          >
            Save name
          </Button>
        </>
      }
    >
      <label className={styles.field}>
        <span>Device name</span>
        <input
          data-autofocus
          value={name}
          onChange={(event) => setName(event.target.value)}
          maxLength={120}
        />
      </label>
      {error ? (
        <p className={styles.formError}>
          <WarningCircle size={14} /> {error}
        </p>
      ) : null}
    </Modal>
  );
}

function MergeModal({
  open,
  device,
  candidates,
  loading,
  busy,
  onClose,
  onSubmit,
}: {
  open: boolean;
  device: DeviceSummary;
  candidates: DeviceSummary[];
  loading: boolean;
  busy: boolean;
  onClose: () => void;
  onSubmit: (targetId: string) => Promise<void>;
}) {
  const [target, setTarget] = useState("");
  const options = candidates.filter((item) => item.id !== device.id);
  const selected = options.find((item) => item.id === target);

  return (
    <Modal
      open={open}
      title="Merge device"
      description={`Move every interface, service, and forward from ${device.name} into another device, then delete this one.`}
      onClose={onClose}
      footer={
        <>
          <Button onClick={onClose}>Cancel</Button>
          <Button
            variant="danger"
            loading={busy}
            disabled={!target}
            onClick={() => onSubmit(target)}
          >
            Merge device
          </Button>
        </>
      }
    >
      <label className={styles.field}>
        <span>Target device</span>
        <select
          data-autofocus
          value={target}
          onChange={(event) => setTarget(event.target.value)}
          disabled={loading}
        >
          <option value="">{loading ? "Loading devices…" : "Select a target"}</option>
          {options.map((item) => (
            <option key={item.id} value={item.id}>
              {item.name} — {kindLabel(item.kind)} ({item.id})
            </option>
          ))}
        </select>
      </label>
      {selected ? (
        <div className={styles.warningBox}>
          <ArrowsMerge size={18} aria-hidden="true" />
          <p>
            {device.interfaces.length} interfaces, {device.serviceCount} services, and{" "}
            {device.forwardCount} forwards will move to <strong>{selected.name}</strong>. The
            source device is deleted and an audit row records before/after.
          </p>
        </div>
      ) : null}
    </Modal>
  );
}

function SplitModal({
  open,
  interfaces,
  busy,
  onClose,
  onSubmit,
}: {
  open: boolean;
  interfaces: DeviceDetailResponse["interfaces"];
  busy: boolean;
  onClose: () => void;
  onSubmit: (interfaceId: string, name: string, kind: string) => Promise<void>;
}) {
  const [interfaceId, setInterfaceId] = useState(interfaces[0]?.id ?? "");
  const [name, setName] = useState("");
  const [kind, setKind] = useState("unknown");
  const [error, setError] = useState<string | null>(null);

  return (
    <Modal
      open={open}
      title="Split an interface"
      description="Move one interface into a brand-new device. Services and forwards stay with the current device."
      onClose={onClose}
      footer={
        <>
          <Button onClick={onClose}>Cancel</Button>
          <Button
            variant="primary"
            loading={busy}
            onClick={async () => {
              if (!name.trim()) {
                setError("Give the new device a name.");
                return;
              }
              setError(null);
              await onSubmit(interfaceId, name.trim(), kind);
            }}
          >
            Split interface
          </Button>
        </>
      }
    >
      <label className={styles.field}>
        <span>Interface</span>
        <select
          data-autofocus
          value={interfaceId}
          onChange={(event) => setInterfaceId(event.target.value)}
        >
          {interfaces.map((iface) => (
            <option key={iface.id} value={iface.id}>
              {iface.type} · {iface.ip} {iface.mac ? `· ${iface.mac}` : ""}
            </option>
          ))}
        </select>
      </label>
      <label className={styles.field}>
        <span>New device name</span>
        <input
          value={name}
          onChange={(event) => setName(event.target.value)}
          placeholder="e.g. display-rack"
          maxLength={120}
        />
      </label>
      <label className={styles.field}>
        <span>Kind</span>
        <select value={kind} onChange={(event) => setKind(event.target.value)}>
          {KIND_OPTIONS.map((option) => (
            <option key={option} value={option}>
              {kindLabel(option)}
            </option>
          ))}
        </select>
      </label>
      {error ? (
        <p className={styles.formError}>
          <WarningCircle size={14} /> {error}
        </p>
      ) : null}
    </Modal>
  );
}
