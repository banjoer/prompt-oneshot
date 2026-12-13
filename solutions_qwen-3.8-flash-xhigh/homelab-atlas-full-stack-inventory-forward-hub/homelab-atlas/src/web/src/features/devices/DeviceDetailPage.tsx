import { useMemo, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Link, useParams } from "react-router";
import { ArrowsLeftRight, PencilSimple, WarningCircle } from "@phosphor-icons/react";
import { api, describeError } from "../../lib/data/client";
import type {
  DeviceDetailResponse,
  DeviceListResponse,
  DeviceSummary,
  CommandView,
} from "../../lib/data/contracts";
import {
  KIND_OPTIONS,
  confidenceLabel,
  dotClass,
  fmtDateTime,
  forwardStatusClass,
  pretty,
  secondsAgo,
  stateClass,
} from "../../lib/data/models";
import { keys } from "../../lib/query/keys";
import { CommandWatcher } from "../../components/CommandWatcher";
import { Modal } from "../../components/Modal";
import { Empty, ErrorBox, Loading } from "../../components/PageState";
import styles from "./DeviceDetail.module.css";

type Dialog = "rename" | "ignore" | "merge" | "split" | null;

export function DeviceDetailPage() {
  const { id = "" } = useParams();
  const queryClient = useQueryClient();
  const [dialog, setDialog] = useState<Dialog>(null);
  const [commandId, setCommandId] = useState<string | null>(null);
  const [actionError, setActionError] = useState<unknown>(null);
  const [name, setName] = useState("");
  const [sourceId, setSourceId] = useState("");
  const [interfaceId, setInterfaceId] = useState("");
  const [splitName, setSplitName] = useState("");
  const [splitKind, setSplitKind] = useState("unknown");

  const detail = useQuery({
    queryKey: keys.device(id),
    queryFn: () => api.get<DeviceDetailResponse>(`/devices/${id}`),
    refetchInterval: dialog ? false : 15_000,
    enabled: Boolean(id),
  });
  const deviceList = useQuery({
    queryKey: keys.devices("limit=200&sort=name"),
    queryFn: () => api.get<DeviceListResponse>("/devices?limit=200&sort=name"),
    enabled: dialog === "merge",
  });

  const action = useMutation({
    mutationFn: (fn: () => Promise<{ commandId: string }>) => fn(),
    onSuccess: (result) => {
      setActionError(null);
      setCommandId(result.commandId);
    },
    onError: (error) => setActionError(error),
  });

  const device = detail.data?.device;
  const mergeSources = useMemo(
    () => (deviceList.data?.items ?? []).filter((item: DeviceSummary) => item.id !== id),
    [deviceList.data, id]
  );

  function open(next: Dialog) {
    setDialog(next);
    setCommandId(null);
    setActionError(null);
    setActionError(null);
    if (next === "rename" && device) setName(device.name);
    if (next === "merge") setSourceId("");
    if (next === "split" && detail.data) {
      const first = detail.data.interfaces[0];
      setInterfaceId(first?.id ?? "");
      setSplitName(device ? `${device.name}-split` : "new-device");
      setSplitKind(device?.kind ?? "unknown");
    }
  }

  function close() {
    if (commandId) {
      const current = queryClient.getQueryData<CommandView>(keys.command(commandId));
      if (current && current.status !== "applied" && current.status !== "failed") return;
    }
    setDialog(null);
    setCommandId(null);
    setActionError(null);
  }

  function settled(command: CommandView) {
    if (command.status === "applied") {
      queryClient.invalidateQueries({ queryKey: keys.device(id) });
      queryClient.invalidateQueries({ queryKey: ["devices"] });
      queryClient.invalidateQueries({ queryKey: keys.audit("", "") });
      setDialog(null);
      setCommandId(null);
      setActionError(null);
    }
  }

  if (detail.isLoading) return <Loading label="Loading device…" />;
  if (detail.isError) {
    return (
      <div className="pageStack">
        <BackLink />
        <ErrorBox error={detail.error} onRetry={() => detail.refetch()} />
      </div>
    );
  }
  if (!detail.data || !device) {
    return (
      <div className="pageStack">
        <BackLink />
        <Empty title="Device not found">It may have been merged or removed.</Empty>
      </div>
    );
  }

  const { interfaces, services, forwards, events } = detail.data;
  const busy = action.isPending;

  return (
    <div className="pageStack">
      <BackLink />

      <section className={`card ${styles.header}`}>
        <div className={styles.headerTop}>
          <div className="row">
            <span className={`dot ${dotClass(device.state)}`} aria-hidden="true" />
            <h1>{device.name}</h1>
            <span className={`badge ${stateClass(device.state)}`}>{device.state}</span>
            {device.intermittent ? <span className="badge badgeWarn">intermittent</span> : null}
            {device.needsReview ? (
              <span className="badge badgeWarn">
                <WarningCircle size={12} aria-hidden="true" /> needs review
              </span>
            ) : null}
            {device.ignored ? <span className="badge badgeOffline">ignored</span> : null}
          </div>
          <div className={styles.actions}>
            <button type="button" className="btn btnSm" onClick={() => open("rename")}>
              <PencilSimple size={14} aria-hidden="true" /> Rename
            </button>
            <button type="button" className="btn btnSm" onClick={() => open("ignore")}>
              {device.ignored ? "Unignore" : "Ignore"}
            </button>
            <button type="button" className="btn btnSm" onClick={() => open("merge")}>
              Merge in…
            </button>
            <button type="button" className="btn btnSm" onClick={() => open("split")} disabled={interfaces.length === 0}>
              Split interface…
            </button>
          </div>
        </div>
        <div className={styles.headerMeta}>
          <span className="chip">{device.kind}</span>
          <span className="chip">segment {device.segment}</span>
          <span className="small muted">first seen {fmtDateTime(device.firstSeen)}</span>
          <span className="small muted">last seen {fmtDateTime(device.lastSeen)}</span>
          <span className="small muted mono">id {device.id}</span>
        </div>
        {device.notes ? <p className={styles.notes}>{device.notes}</p> : null}
      </section>

      <section className="card">
        <div className={styles.sectionHead}>
          <h2>Interfaces</h2>
          <span className="small muted">{interfaces.length} address(es)</span>
        </div>
        {interfaces.length === 0 ? (
          <div className={styles.sectionEmpty}>No interfaces observed yet.</div>
        ) : (
          <div className="tableWrap">
            <table className="table">
              <thead>
                <tr>
                  <th>Type</th>
                  <th>IP</th>
                  <th>MAC</th>
                  <th>Segment</th>
                  <th>Source</th>
                  <th>Confidence</th>
                  <th>Last seen</th>
                </tr>
              </thead>
              <tbody>
                {interfaces.map((iface) => (
                  <tr key={iface.id}>
                    <td>
                      <span className="chip">{iface.type}</span>
                    </td>
                    <td className="mono">{iface.ip}</td>
                    <td className="mono">{iface.mac ?? "—"}</td>
                    <td>{iface.segment}</td>
                    <td>{iface.source}</td>
                    <td className={iface.confidence < 0.999 ? "badge badgeWarn" : ""}>
                      {confidenceLabel(iface.confidence)}
                    </td>
                    <td>
                      <div className="small">{fmtDateTime(iface.lastSeen)}</div>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </section>

      <div className={styles.twoCol}>
        <section className="card">
          <div className={styles.sectionHead}>
            <h2>Services</h2>
            <span className="small muted">{services.length}</span>
          </div>
          {services.length === 0 ? (
            <div className={styles.sectionEmpty}>No services registered.</div>
          ) : (
            <div className="tableWrap">
              <table className="table">
                <thead>
                  <tr>
                    <th>Name</th>
                    <th>Local</th>
                    <th>VPS</th>
                    <th>Protocol</th>
                  </tr>
                </thead>
                <tbody>
                  {services.map((service) => (
                    <tr key={service.id}>
                      <td>
                        <div style={{ fontWeight: 600 }}>{service.name}</div>
                        {service.healthPath ? (
                          <div className="small muted mono">{service.healthPath}</div>
                        ) : null}
                      </td>
                      <td className="mono">
                        {service.localHost}:{service.localPort}
                      </td>
                      <td className="mono">{service.vpsPort ?? "—"}</td>
                      <td>
                        <span className="chip">{service.protocol}</span>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </section>

        <section className="card">
          <div className={styles.sectionHead}>
            <h2>
              <ArrowsLeftRight size={16} aria-hidden="true" /> Forwards
            </h2>
            <Link to="/forwards" className="small">
              registry
            </Link>
          </div>
          {forwards.length === 0 ? (
            <div className={styles.sectionEmpty}>No forwards declared.</div>
          ) : (
            <ul className={styles.forwardList}>
              {forwards.map((forward) => (
                <li key={forward.id} className={styles.forwardItem}>
                  <div className="row" style={{ justifyContent: "space-between" }}>
                    <span className="mono">
                      {forward.bindAddr}:{forward.bindPort} → {forward.targetHost}:{forward.targetPort}
                    </span>
                    <span className={`badge ${forwardStatusClass(forward.status)}`}>{forward.status}</span>
                  </div>
                  <div className="small muted">
                    {forward.listener
                      ? `listener ${forward.listener.sshUser ?? "?"} · ${forward.listener.sessionId ?? "no session"}`
                      : "no listener observed"}
                  </div>
                </li>
              ))}
            </ul>
          )}
        </section>
      </div>

      <section className="card">
        <div className={styles.sectionHead}>
          <h2>Activity</h2>
          <span className="small muted">{events.length} event(s)</span>
        </div>
        {events.length === 0 ? (
          <div className={styles.sectionEmpty}>No events recorded for this device.</div>
        ) : (
          <ol className={styles.timeline}>
            {events.map((event) => (
              <li key={event.id} className={styles.timelineItem}>
                <span className={`dot ${event.type === "online" ? "dotOnline" : event.type === "offline" ? "dotOffline" : "dotUnknown"}`} aria-hidden="true" />
                <div>
                  <div className="row">
                    <span className="badge">{event.type}</span>
                    <span className="small muted">{fmtDateTime(event.at)}</span>
                    <span className="small muted">({secondsAgo(event.at)})</span>
                  </div>
                  {event.detail ? (
                    <details className={styles.detailDisclosure}>
                      <summary className="small muted">detail</summary>
                      <pre className={styles.pre}>{pretty(event.detail)}</pre>
                    </details>
                  ) : null}
                </div>
              </li>
            ))}
          </ol>
        )}
      </section>

      <Modal
        open={dialog === "rename"}
        title="Rename device"
        onClose={close}
        footer={
          <>
            <button type="button" className="btn" onClick={close}>
              Cancel
            </button>
            <button
              type="button"
              className="btn btnPrimary"
              disabled={busy || !name.trim()}
              onClick={() =>
                action.mutate(() => api.patch<{ commandId: string }>(`/devices/${id}`, { name: name.trim() }))
              }
            >
              {busy ? "Saving…" : "Save name"}
            </button>
          </>
        }
      >
        <div className="field">
          <label className="label" htmlFor="rename-input">
            Display name
          </label>
          <input
            id="rename-input"
            className="input"
            value={name}
            onChange={(event) => setName(event.target.value)}
            autoFocus
          />
        </div>
        {actionError ? <div className="errorBox">{describeError(actionError)}</div> : null}
        <CommandWatcher commandId={commandId} onSettled={settled} label="Rename:" />
      </Modal>

      <Modal
        open={dialog === "ignore"}
        title={device.ignored ? "Unignore device" : "Ignore device"}
        onClose={close}
        footer={
          <>
            <button type="button" className="btn" onClick={close}>
              Cancel
            </button>
            <button
              type="button"
              className="btn btnPrimary"
              disabled={busy}
              onClick={() =>
                action.mutate(() =>
                  api.patch<{ commandId: string }>(`/devices/${id}`, { ignored: !device.ignored })
                )
              }
            >
              {busy ? "Saving…" : device.ignored ? "Unignore" : "Ignore"}
            </button>
          </>
        }
      >
        <p>
          {device.ignored
            ? "Unignoring returns this device to the dashboard and keeps the audit trail."
            : "Ignoring hides this device from the dashboard. It stays in the library and every change is audited."}
        </p>
        {actionError ? <div className="errorBox">{describeError(actionError)}</div> : null}
        <CommandWatcher commandId={commandId} onSettled={settled} label="Ignore:" />
      </Modal>

      <Modal
        open={dialog === "merge"}
        title="Merge another device into this one"
        onClose={close}
        footer={
          <>
            <button type="button" className="btn" onClick={close}>
              Cancel
            </button>
            <button
              type="button"
              className="btn btnDanger"
              disabled={busy || !sourceId}
              onClick={() =>
                action.mutate(() =>
                  api.post<{ commandId: string }>(`/devices/${id}/merge`, { sourceId })
                )
              }
            >
              {busy ? "Merging…" : "Merge source into this device"}
            </button>
          </>
        }
      >
        <p>
          All interfaces, services and forwards of the source move here. The source is deleted and the
          before/after is written to audit. Later sightings resolve to this device.
        </p>
        {deviceList.isLoading ? <Loading label="Loading devices…" /> : null}
        {deviceList.isError ? <div className="errorBox">{describeError(deviceList.error)}</div> : null}
        <div className="field">
          <label className="label" htmlFor="merge-source">
            Source device
          </label>
          <select
            id="merge-source"
            className="select"
            value={sourceId}
            onChange={(event) => setSourceId(event.target.value)}
          >
            <option value="">Choose a device…</option>
            {mergeSources.map((item) => (
              <option key={item.id} value={item.id}>
                {item.name} ({item.kind}, {item.interfaces[0]?.ip ?? "no ip"})
              </option>
            ))}
          </select>
        </div>
        {actionError ? <div className="errorBox">{describeError(actionError)}</div> : null}
        <CommandWatcher commandId={commandId} onSettled={settled} label="Merge:" />
      </Modal>

      <Modal
        open={dialog === "split"}
        title="Split an interface into a new device"
        onClose={close}
        footer={
          <>
            <button type="button" className="btn" onClick={close}>
              Cancel
            </button>
            <button
              type="button"
              className="btn btnPrimary"
              disabled={busy || !interfaceId || !splitName.trim()}
              onClick={() =>
                action.mutate(() =>
                  api.post<{ commandId: string }>(`/devices/${id}/split`, {
                    interfaceId,
                    name: splitName.trim(),
                    kind: splitKind,
                  })
                )
              }
            >
              {busy ? "Splitting…" : "Split interface"}
            </button>
          </>
        }
      >
        <div className="field">
          <label className="label" htmlFor="split-interface">
            Interface
          </label>
          <select
            id="split-interface"
            className="select"
            value={interfaceId}
            onChange={(event) => setInterfaceId(event.target.value)}
          >
            {interfaces.map((iface) => (
              <option key={iface.id} value={iface.id}>
                {iface.type} · {iface.ip} · {iface.mac ?? "no mac"}
              </option>
            ))}
          </select>
        </div>
        <div className="field">
          <label className="label" htmlFor="split-name">
            New device name
          </label>
          <input
            id="split-name"
            className="input"
            value={splitName}
            onChange={(event) => setSplitName(event.target.value)}
          />
        </div>
        <div className="field">
          <label className="label" htmlFor="split-kind">
            Kind
          </label>
          <select
            id="split-kind"
            className="select"
            value={splitKind}
            onChange={(event) => setSplitKind(event.target.value)}
          >
            {KIND_OPTIONS.map((value) => (
              <option key={value} value={value}>
                {value}
              </option>
            ))}
          </select>
        </div>
        {actionError ? <div className="errorBox">{describeError(actionError)}</div> : null}
        <CommandWatcher commandId={commandId} onSettled={settled} label="Split:" />
      </Modal>
    </div>
  );
}

function BackLink() {
  return (
    <div className="small">
      <Link to="/">← Devices</Link>
      <span className="muted"> / device</span>
    </div>
  );
}
