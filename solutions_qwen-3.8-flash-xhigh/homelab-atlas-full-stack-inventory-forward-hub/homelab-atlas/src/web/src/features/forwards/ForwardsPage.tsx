import { useEffect, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { ArrowClockwise, ArrowsLeftRight, Plus, Trash, WarningCircle } from "@phosphor-icons/react";
import { api, describeError } from "../../lib/data/client";
import type {
  CommandView,
  DeviceListResponse,
  ForwardsResponse,
  ForwardView,
} from "../../lib/data/contracts";
import {
  fmtDateTime,
  forwardStatusClass,
  secondsAgo,
} from "../../lib/data/models";
import { keys } from "../../lib/query/keys";
import { CommandWatcher } from "../../components/CommandWatcher";
import { ConfirmDialog } from "../../components/ConfirmDialog";
import { CopyButton } from "../../components/CopyButton";
import { Modal } from "../../components/Modal";
import { Empty, ErrorBox, Loading } from "../../components/PageState";
import { NewForwardModal } from "./NewForwardModal";
import styles from "./Forwards.module.css";

type ConfirmAction = "verify" | "disable" | "delete";

export function ForwardsPage() {
  const queryClient = useQueryClient();
  const [deviceFilter, setDeviceFilter] = useState("");
  const [newOpen, setNewOpen] = useState(false);
  const [prefillPort, setPrefillPort] = useState<number | null>(null);
  const [snippetOf, setSnippetOf] = useState<ForwardView | null>(null);
  const [confirm, setConfirm] = useState<{ action: ConfirmAction; forward: ForwardView } | null>(null);
  const [commandId, setCommandId] = useState<string | null>(null);
  const [actionError, setActionError] = useState<unknown>(null);

  const forwardsQuery = useQuery({
    queryKey: keys.forwards(deviceFilter),
    queryFn: () =>
      api.get<ForwardsResponse>(`/forwards${deviceFilter ? `?deviceId=${encodeURIComponent(deviceFilter)}` : ""}`),
    refetchInterval: 15_000,
  });
  const devicesQuery = useQuery({
    queryKey: keys.devices("limit=200&sort=name"),
    queryFn: () => api.get<DeviceListResponse>("/devices?limit=200&sort=name"),
  });

  const action = useMutation({
    mutationFn: (fn: () => Promise<{ commandId: string }>) => fn(),
    onSuccess: (result) => {
      setActionError(null);
      setCommandId(result.commandId);
    },
    onError: (error) => setActionError(error),
  });

  function runConfirm() {
    if (!confirm) return;
    const { action: kind, forward } = confirm;
    return action.mutateAsync(async () => {
      if (kind === "verify") return api.post<{ commandId: string }>(`/forwards/${forward.id}/verify`);
      if (kind === "disable") return api.post<{ commandId: string }>(`/forwards/${forward.id}/disable`);
      return api.delete<{ commandId: string }>(`/forwards/${forward.id}`);
    });
  }

  function openNew(port?: number) {
    setPrefillPort(port ?? null);
    setNewOpen(true);
  }

  function settled(command: CommandView) {
    if (command.status === "applied") {
      queryClient.invalidateQueries({ queryKey: ["forwards"] });
      queryClient.invalidateQueries({ queryKey: ["device"] });
      queryClient.invalidateQueries({ queryKey: ["audit"] });
      setCommandId(null);
    }
  }

  const forwards = forwardsQuery.data?.items ?? [];
  const unknown = forwardsQuery.data?.unknownListeners ?? [];
  const devices = devicesQuery.data?.items ?? [];

  return (
    <div className="pageStack">
      <div className={styles.pageHead}>
        <div>
          <h1>Forwards — declared SSH tunnels</h1>
          <p className="muted">
            A declaration is real only when a listener is observed. Nothing is marked active optimistically.
          </p>
        </div>
        <div className="row">
          <button
            type="button"
            className="btn btnSm"
            onClick={() => forwardsQuery.refetch()}
            disabled={forwardsQuery.isFetching}
          >
            <ArrowClockwise size={14} aria-hidden="true" /> Refresh
          </button>
          <button type="button" className="btn btnPrimary" onClick={() => openNew()}>
            <Plus size={15} aria-hidden="true" /> New forward
          </button>
        </div>
      </div>

      {commandId ? (
        <div className={`card ${styles.commandBar}`}>
          <CommandWatcher commandId={commandId} onSettled={settled} label="Last command:" />
        </div>
      ) : null}
      {actionError ? <ErrorBox error={actionError} /> : null}

      <div className="row" style={{ justifyContent: "space-between" }}>
        <div className="field" style={{ maxWidth: 280, width: "100%" }}>
          <label className="label" htmlFor="forward-device-filter">
            Filter by device
          </label>
          <select
            id="forward-device-filter"
            className="select"
            value={deviceFilter}
            onChange={(event) => setDeviceFilter(event.target.value)}
          >
            <option value="">All devices</option>
            {devices.map((device) => (
              <option key={device.id} value={device.id}>
                {device.name}
              </option>
            ))}
          </select>
        </div>
        <span className="small muted">
          {forwards.length} declaration(s) · {unknown.length + forwards.length} observed listener(s)
        </span>
      </div>

      {forwardsQuery.isLoading ? (
        <Loading label="Loading forwards…" />
      ) : forwardsQuery.isError ? (
        <ErrorBox error={forwardsQuery.error} onRetry={() => forwardsQuery.refetch()} />
      ) : forwards.length === 0 ? (
        <Empty
          title={deviceFilter ? "No forwards for this device" : "No forward declarations yet"}
          action={
            <button type="button" className="btn btnPrimary" onClick={() => openNew()}>
              Create the first forward
            </button>
          }
        >
          Declare a remote forward, then attach its listener to make it active.
        </Empty>
      ) : (
        <>
          <div className={`card ${styles.tableCard}`}>
            <div className="tableWrap">
              <table className="table">
                <thead>
                  <tr>
                    <th>Device</th>
                    <th>Bind</th>
                    <th>Target</th>
                    <th>Proto</th>
                    <th>Status</th>
                    <th>Listener / session</th>
                    <th>Updated</th>
                    <th />
                  </tr>
                </thead>
                <tbody>
                  {forwards.map((forward) => (
                    <tr key={forward.id}>
                      <td>
                        <div style={{ fontWeight: 600 }}>{forward.deviceName}</div>
                        <div className="small muted">{forward.direction}</div>
                      </td>
                      <td className="mono">
                        {forward.bindAddr}:{forward.bindPort}
                      </td>
                      <td className="mono">
                        {forward.targetHost}:{forward.targetPort}
                      </td>
                      <td>
                        <span className="chip">{forward.protocol}</span>
                      </td>
                      <td>
                        <span className={`badge ${forwardStatusClass(forward.status)}`}>{forward.status}</span>
                      </td>
                      <td>
                        {forward.listener ? (
                          <div className="small">
                            <div>{forward.listener.sshUser ?? "unknown user"}</div>
                            <div className="muted mono">{forward.listener.sessionId ?? "no session"}</div>
                          </div>
                        ) : (
                          <span className="small muted">no listener</span>
                        )}
                      </td>
                      <td>
                        <div className="small">{secondsAgo(forward.updatedAt)}</div>
                        <div className="small muted">{fmtDateTime(forward.updatedAt)}</div>
                      </td>
                      <td>
                        <div className={styles.rowActions}>
                          <button
                            type="button"
                            className="btn btnSm"
                            onClick={() => setSnippetOf(forward)}
                          >
                            Snippet
                          </button>
                          <button
                            type="button"
                            className="btn btnSm"
                            onClick={() => setConfirm({ action: "verify", forward })}
                          >
                            Verify
                          </button>
                          {forward.desiredState === "up" ? (
                            <button
                              type="button"
                              className="btn btnSm"
                              onClick={() => setConfirm({ action: "disable", forward })}
                            >
                              Disable
                            </button>
                          ) : null}
                          <button
                            type="button"
                            className="btn btnSm btnDanger"
                            onClick={() => setConfirm({ action: "delete", forward })}
                            aria-label={`Delete forward ${forward.bindPort}`}
                          >
                            <Trash size={13} aria-hidden="true" />
                          </button>
                        </div>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </div>

          <div className={styles.cardList}>
            {forwards.map((forward) => (
              <div key={forward.id} className={`card ${styles.forwardCard}`}>
                <div className="row" style={{ justifyContent: "space-between" }}>
                  <strong>{forward.deviceName}</strong>
                  <span className={`badge ${forwardStatusClass(forward.status)}`}>{forward.status}</span>
                </div>
                <div className="mono small">
                  {forward.bindAddr}:{forward.bindPort} → {forward.targetHost}:{forward.targetPort}
                </div>
                <div className="row">
                  <span className="chip">{forward.protocol}</span>
                  <span className="chip">{forward.direction}</span>
                  <span className="small muted">{secondsAgo(forward.updatedAt)}</span>
                </div>
                <div className="small muted">
                  {forward.listener
                    ? `listener ${forward.listener.sshUser ?? "?"} · ${forward.listener.sessionId ?? "no session"}`
                    : "no listener observed"}
                </div>
                <div className={styles.rowActions}>
                  <button type="button" className="btn btnSm" onClick={() => setSnippetOf(forward)}>
                    Snippet
                  </button>
                  <button type="button" className="btn btnSm" onClick={() => setConfirm({ action: "verify", forward })}>
                    Verify
                  </button>
                  {forward.desiredState === "up" ? (
                    <button type="button" className="btn btnSm" onClick={() => setConfirm({ action: "disable", forward })}>
                      Disable
                    </button>
                  ) : null}
                  <button
                    type="button"
                    className="btn btnSm btnDanger"
                    onClick={() => setConfirm({ action: "delete", forward })}
                  >
                    Delete
                  </button>
                </div>
              </div>
            ))}
          </div>
        </>
      )}

      <section className="pageStack">
        <div className="row" style={{ justifyContent: "space-between" }}>
          <h2>
            <ArrowsLeftRight size={16} aria-hidden="true" /> Unknown listeners
          </h2>
          <span className="small muted">{unknown.length}</span>
        </div>
        {unknown.length === 0 ? (
          <div className="empty">
            <p className="muted">Every observed loopback listener has a declaration.</p>
          </div>
        ) : (
          <div className={styles.unknownGrid}>
            {unknown.map((listener) => (
              <div className={`card ${styles.unknownCard}`} key={`${listener.bindAddr}:${listener.port}`}>
                <div className="row" style={{ justifyContent: "space-between" }}>
                  <span className="mono">
                    {listener.bindAddr}:{listener.port}
                  </span>
                  <span className="badge badgeWarn">
                    <WarningCircle size={12} aria-hidden="true" /> undeclared
                  </span>
                </div>
                <div className="small">
                  user <strong>{listener.sshUser ?? "unknown"}</strong> · session{" "}
                  <span className="mono">{listener.sessionId ?? "none"}</span>
                </div>
                <div className="small muted">
                  pid {listener.pid ?? "—"} · observed {fmtDateTime(listener.observedAt)} (
                  {listener.ageSeconds ?? 0}s ago by demo clock)
                </div>
                <button type="button" className="btn btnSm" onClick={() => openNew(listener.port)}>
                  Create definition
                </button>
              </div>
            ))}
          </div>
        )}
      </section>

      <NewForwardModal
        open={newOpen}
        prefillPort={prefillPort}
        devices={devices}
        onClose={() => setNewOpen(false)}
      />

      <Modal
        open={Boolean(snippetOf)}
        title={`Snippet · ${snippetOf?.deviceName ?? ""}`}
        onClose={() => setSnippetOf(null)}
        footer={
          snippetOf ? <CopyButton value={snippetOf.snippet} /> : undefined
        }
      >
        {snippetOf ? (
          <>
            <div className="row" style={{ justifyContent: "space-between" }}>
              <span className={`badge ${forwardStatusClass(snippetOf.status)}`}>{snippetOf.status}</span>
              <span className="small muted mono">
                {snippetOf.bindAddr}:{snippetOf.bindPort} → {snippetOf.targetHost}:{snippetOf.targetPort}
              </span>
            </div>
            <pre className={styles.snippet}>{snippetOf.snippet}</pre>
            <div>
              <h3>Termius fields</h3>
              <table className="table">
                <tbody>
                  <tr>
                    <td className="muted">Host</td>
                    <td className="mono">{snippetOf.termius.host}</td>
                  </tr>
                  <tr>
                    <td className="muted">Port</td>
                    <td className="mono">{snippetOf.termius.port}</td>
                  </tr>
                  <tr>
                    <td className="muted">Remote forward</td>
                    <td className="mono">{snippetOf.termius.remoteForward}</td>
                  </tr>
                </tbody>
              </table>
            </div>
          </>
        ) : null}
      </Modal>

      <ConfirmDialog
        open={Boolean(confirm)}
        title={
          confirm?.action === "verify"
            ? "Verify forward"
            : confirm?.action === "disable"
              ? "Disable forward"
              : "Delete forward"
        }
        confirmLabel={
          confirm?.action === "verify" ? "Verify" : confirm?.action === "disable" ? "Disable" : "Delete"
        }
        danger={confirm?.action !== "verify"}
        onClose={() => setConfirm(null)}
        onConfirm={runConfirm}
      >
        {confirm?.action === "verify"
          ? `Re-read listeners for 127.0.0.1:${confirm.forward.bindPort} and update its status?`
          : confirm?.action === "disable"
            ? `Desired state becomes down. If a listener is still present the forward shows still_listening and you must disconnect the session.`
            : `Delete ${confirm?.forward.bindPort}? If a listener still exists the declaration is kept, disabled, and reported as still_listening.`}
      </ConfirmDialog>
    </div>
  );
}
