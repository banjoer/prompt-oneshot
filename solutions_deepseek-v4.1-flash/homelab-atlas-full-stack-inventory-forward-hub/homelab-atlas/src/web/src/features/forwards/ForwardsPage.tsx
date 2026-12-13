import { useState } from "react";
import { useSearchParams } from "react-router";
import { useQuery } from "@tanstack/react-query";
import { ArrowsLeftRight, Plus, Warning } from "@phosphor-icons/react";

import { api } from "../../lib/data/client";
import type { ForwardView, ListenerView } from "../../lib/data/contracts";
import { forwardStatusLabel, forwardTone, relativeTime } from "../../lib/data/models";
import { keys } from "../../lib/query/keys";
import { useClockOffset } from "../../lib/query/hooks";
import { useCommands } from "../../lib/query/commands";
import { NewForwardModal } from "./NewForwardModal";
import { ConfirmDialog } from "../../components/ConfirmDialog";
import styles from "./ForwardsPage.module.css";

interface PendingAction {
  kind: "verify" | "disable" | "delete";
  forward: ForwardView;
}

const ACTION_COPY: Record<PendingAction["kind"], { title: string; message: string; label: string }> = {
  verify: {
    title: "Verify forward",
    message:
      "Re-read the lab adapter for a listener at this bind address and port. Status is never faked.",
    label: "Verify",
  },
  disable: {
    title: "Disable forward",
    message:
      "Set desired state to down and verify. If the SSH listener is still present the status becomes still_listening.",
    label: "Disable",
  },
  delete: {
    title: "Delete forward",
    message:
      "Delete this declaration only if no listener remains. Otherwise it is kept disabled and reported as still_listening.",
    label: "Delete",
  },
};

export function ForwardsPage() {
  const [params, setParams] = useSearchParams();
  const deviceFilter = params.get("deviceId") ?? "";
  const offset = useClockOffset();
  const { runCommand } = useCommands();
  const [newOpen, setNewOpen] = useState(false);
  const [prefillPort, setPrefillPort] = useState<number | undefined>(undefined);
  const [pending, setPending] = useState<PendingAction | null>(null);
  const [notice, setNotice] = useState<{ tone: "info" | "warn"; text: string } | null>(null);

  const forwardsQuery = useQuery({
    queryKey: keys.forwards(deviceFilter),
    queryFn: () => api.forwards(deviceFilter || undefined),
    refetchInterval: 20_000,
  });
  const devicesQuery = useQuery({
    queryKey: keys.devices({ scope: "forward-options" }),
    queryFn: () => api.devices({ limit: 200, sort: "name" }),
  });

  const devices = devicesQuery.data?.items ?? [];
  const items = forwardsQuery.data?.items ?? [];
  const unknown = forwardsQuery.data?.unknownListeners ?? [];
  const error = forwardsQuery.error as Error | null;

  const runAction = async (action: PendingAction) => {
    setNotice(null);
    const response =
      action.kind === "verify"
        ? await api.verifyForward(action.forward.id)
        : action.kind === "disable"
          ? await api.disableForward(action.forward.id)
          : await api.deleteForward(action.forward.id);
    const command = await runCommand(
      response.commandId,
      `${ACTION_COPY[action.kind].label} ${action.forward.bindPort}`,
    );
    if (command.status !== "applied") {
      throw new Error(command.problem?.detail || "The command did not apply.");
    }
    if (action.kind === "delete") {
      const stillListening = command.result?.deleted === false;
      if (stillListening) {
        setNotice({
          tone: "warn",
          text:
            typeof command.result?.message === "string"
              ? command.result.message
              : "Listener is still present; disconnect the SSH session first.",
        });
      } else {
        setNotice({ tone: "info", text: "Declaration deleted." });
      }
    } else if (action.kind === "disable") {
      const resultStatus = String(command.result?.status ?? "");
      if (resultStatus === "still_listening") {
        setNotice({
          tone: "warn",
          text: "Still listening: disconnect the SSH session, then delete the declaration.",
        });
      } else {
        setNotice({ tone: "info", text: "Forward disabled." });
      }
    } else {
      setNotice({
        tone: "info",
        text: `Verified: ${String(command.result?.status ?? "checked")}.`,
      });
    }
  };

  const openNew = (port?: number) => {
    setPrefillPort(port);
    setNewOpen(true);
  };

  return (
    <div className="page">
      <header className="page-head">
        <div>
          <h1>Forwards — declared tunnels, read back honestly</h1>
          <p>Status is derived from observed listeners, never assumed.</p>
        </div>
        <div className="toolbar">
          <label className="sr-only" htmlFor="forward-device-filter">
            Filter by device
          </label>
          <select
            id="forward-device-filter"
            className="select"
            style={{ width: "auto" }}
            value={deviceFilter}
            onChange={(event) => {
              const value = event.target.value;
              if (value) setParams({ deviceId: value });
              else setParams({});
            }}
          >
            <option value="">All devices</option>
            {devices.map((device) => (
              <option key={device.id} value={device.id}>
                {device.name}
              </option>
            ))}
          </select>
          <button type="button" className="btn btn-primary btn-sm" onClick={() => openNew()}>
            <Plus size={15} /> New forward
          </button>
        </div>
      </header>

      {notice ? (
        <div
          className={`banner ${notice.tone === "warn" ? "" : styles.infoBanner}`}
          role="status"
        >
          <Warning size={17} aria-hidden="true" />
          <span>{notice.text}</span>
        </div>
      ) : null}

      {forwardsQuery.isLoading ? (
        <div className="loading">Loading forwards…</div>
      ) : error ? (
        <div className="error-state" role="alert">
          <p>{error.message}</p>
          <button type="button" className="btn" onClick={() => void forwardsQuery.refetch()}>
            Try again
          </button>
        </div>
      ) : items.length === 0 ? (
        <div className="empty">
          <ArrowsLeftRight size={22} aria-hidden="true" />
          <p>No forward declarations{deviceFilter ? " for this device" : ""}.</p>
          <button type="button" className="btn" style={{ marginTop: 10 }} onClick={() => openNew()}>
            Create the first forward
          </button>
        </div>
      ) : (
        <div className="table-wrap">
          <table>
            <caption className="sr-only">Forward declarations</caption>
            <thead>
              <tr>
                <th scope="col">Device</th>
                <th scope="col">Dir</th>
                <th scope="col">Bind</th>
                <th scope="col">Target</th>
                <th scope="col">Proto</th>
                <th scope="col">Status</th>
                <th scope="col">Listener / session</th>
                <th scope="col">Updated</th>
                <th scope="col" style={{ textAlign: "right" }}>
                  Actions
                </th>
              </tr>
            </thead>
            <tbody>
              {items.map((forward) => (
                <tr key={forward.id}>
                  <td>
                    <div className="row-link">{forward.deviceName ?? forward.deviceId}</div>
                    <div className="muted small mono">{forward.deviceId}</div>
                  </td>
                  <td>{forward.direction}</td>
                  <td className="mono">
                    {forward.bindAddr}:{forward.bindPort}
                  </td>
                  <td className="mono">
                    {forward.targetHost}:{forward.targetPort}
                  </td>
                  <td>{forward.protocol}</td>
                  <td>
                    <span className={`chip ${forwardTone(forward.status)}`}>
                      {forwardStatusLabel(forward.status)}
                    </span>
                    {forward.desiredState === "down" ? (
                      <div className="muted small">desired down</div>
                    ) : null}
                  </td>
                  <td>
                    {forward.listener ? (
                      <>
                        <div>{forward.listener.sshUser ?? "unknown"}</div>
                        <div className="muted small mono">
                          {forward.listener.sessionId ?? "no session"}
                        </div>
                      </>
                    ) : (
                      <span className="muted small">none observed</span>
                    )}
                  </td>
                  <td className="muted small nowrap">
                    {relativeTime(forward.updatedAt, offset)}
                  </td>
                  <td>
                    <div className={styles.rowActions}>
                      <button
                        type="button"
                        className="btn btn-sm"
                        onClick={() => setPending({ kind: "verify", forward })}
                      >
                        Verify
                      </button>
                      <button
                        type="button"
                        className="btn btn-sm"
                        onClick={() => setPending({ kind: "disable", forward })}
                      >
                        Disable
                      </button>
                      <button
                        type="button"
                        className="btn btn-sm btn-danger"
                        onClick={() => setPending({ kind: "delete", forward })}
                      >
                        Delete
                      </button>
                    </div>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}

      <section className="card card-pad" aria-labelledby="unknown-listeners">
        <div className="section-head">
          <h2 id="unknown-listeners">Unknown listeners</h2>
          <span className="muted small">
            {unknown.length} observed loopback port(s) without a declaration
          </span>
        </div>
        {unknown.length === 0 ? (
          <div className="empty">Every observed listener has a declaration.</div>
        ) : (
          <div className={styles.unknownList}>
            {unknown.map((listener) => (
              <UnknownListener
                key={`${listener.bindAddr}:${listener.port}`}
                listener={listener}
                offset={offset}
                onCreate={() => openNew(listener.port)}
              />
            ))}
          </div>
        )}
      </section>

      {newOpen ? (
        <NewForwardModal
          devices={devices}
          initialPort={prefillPort}
          onClose={() => setNewOpen(false)}
        />
      ) : null}

      {pending ? (
        <ConfirmDialog
          title={ACTION_COPY[pending.kind].title}
          message={`${ACTION_COPY[pending.kind].message}\n\n${pending.forward.bindAddr}:${pending.forward.bindPort} → ${pending.forward.targetHost}:${pending.forward.targetPort}`}
          confirmLabel={ACTION_COPY[pending.kind].label}
          danger={pending.kind === "delete"}
          onConfirm={() => runAction(pending)}
          onClose={() => setPending(null)}
        />
      ) : null}
    </div>
  );
}

function UnknownListener({
  listener,
  offset,
  onCreate,
}: {
  listener: ListenerView;
  offset: number;
  onCreate: () => void;
}) {
  return (
    <div className={styles.unknownRow}>
      <div>
        <div className="mono" style={{ fontWeight: 600 }}>
          {listener.bindAddr}:{listener.port}
        </div>
        <div className="muted small">
          {listener.sshUser ?? "unknown user"} · {listener.sessionId ?? "no session"}
          {listener.sourceIp ? ` · from ${listener.sourceIp}` : ""}
        </div>
      </div>
      <div className={styles.unknownMeta}>
        <span className="muted small">observed {relativeTime(listener.observedAt, offset)}</span>
        <button type="button" className="btn btn-sm" onClick={onCreate}>
          Create definition
        </button>
      </div>
    </div>
  );
}
