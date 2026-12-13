import { useState } from "react";
import { Link, useSearchParams } from "react-router";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import {
  ArrowClockwise,
  Plus,
  Power,
  Trash,
  WarningCircle,
} from "@phosphor-icons/react";
import {
  ApiError,
  commandProblem,
  deleteForward,
  disableForward,
  fetchAllDevices,
  fetchForwards,
  runCommand,
  verifyForward,
} from "../../lib/data/client";
import type { CommandView, ForwardView } from "../../lib/data/contracts";
import { formatRelative } from "../../lib/data/models";
import { queryKeys } from "../../lib/query/keys";
import { useModalAwareInterval, useNow } from "../../lib/hooks";
import {
  CommandProgress,
  EmptyState,
  ErrorState,
  ForwardPill,
  Spinner,
} from "../../components/ui/Bits";
import { Modal } from "../../components/ui/Modal";
import { ForwardModal } from "./ForwardModal";
import styles from "./ForwardsPage.module.css";

type ActionKind = "verify" | "disable" | "delete";

interface PendingAction {
  kind: ActionKind;
  forward: ForwardView;
}

interface Notice {
  tone: "ok" | "warn";
  message: string;
}

export function ForwardsPage() {
  const [params, setParams] = useSearchParams();
  const deviceId = params.get("device") || "";
  const queryClient = useQueryClient();
  const now = useNow(1000);
  const interval = useModalAwareInterval(15_000);
  const [createRequest, setCreateRequest] = useState<{ port?: number } | null>(null);
  const [pending, setPending] = useState<PendingAction | null>(null);
  const [notice, setNotice] = useState<Notice | null>(null);

  const forwards = useQuery({
    queryKey: queryKeys.forwards(deviceId),
    queryFn: () => fetchForwards(deviceId || undefined),
    refetchInterval: interval,
  });
  const devices = useQuery({
    queryKey: queryKeys.allDevices,
    queryFn: fetchAllDevices,
    staleTime: 30_000,
  });

  const items = forwards.data?.items ?? [];
  const unknown = forwards.data?.unknownListeners ?? [];
  const active = items.filter((item) => item.status === "active").length;
  const attention = items.filter((item) =>
    ["unverified", "still_listening", "conflict", "down"].includes(item.status),
  ).length;
  const pendingCount = items.filter((item) => item.status === "pending").length;
  const updated = forwards.dataUpdatedAt
    ? formatRelative(new Date(forwards.dataUpdatedAt).toISOString(), now)
    : "—";

  async function refreshAfterCommand() {
    await Promise.all([
      queryClient.invalidateQueries({ queryKey: ["forwards"] }),
      queryClient.invalidateQueries({ queryKey: ["device"] }),
      queryClient.invalidateQueries({ queryKey: ["devices"] }),
      queryClient.invalidateQueries({ queryKey: ["status"] }),
      queryClient.invalidateQueries({ queryKey: ["audit"] }),
    ]);
  }

  return (
    <div className="page">
      <header className="pageHeader">
        <div>
          <div className="pageEyebrow">Forwards</div>
          <h1 className="pageTitle">Remote forwards</h1>
          <p className="pageSubtitle">
            Declarations, live listeners and the exact SSH command for each reachable service.
          </p>
        </div>
        <div className="actions">
          <span className={styles.updated}>Updated {updated}</span>
          <button type="button" className="btn btnSm" onClick={() => void forwards.refetch()}>
            <ArrowClockwise size={14} /> Refresh
          </button>
          <button
            type="button"
            className="btn btnPrimary btnSm"
            onClick={() => setCreateRequest({})}
          >
            <Plus size={15} /> New forward
          </button>
        </div>
      </header>

      {notice ? (
        <div
          className={notice.tone === "ok" ? "infoBox" : "warnBox"}
          role="status"
          aria-live="polite"
        >
          <WarningCircle size={17} style={{ flex: "none", marginTop: 1 }} />
          <span>{notice.message}</span>
          <button
            type="button"
            className="btn btnGhost btnSm"
            style={{ marginLeft: "auto" }}
            onClick={() => setNotice(null)}
          >
            Dismiss
          </button>
        </div>
      ) : null}

      <section className={styles.statusRow} aria-label="Forward status summary">
        <span className="chip" data-tone="online">
          <span className="dot" data-tone="online" /> {active} active
        </span>
        <span className="chip" data-tone="accent">
          {pendingCount} pending
        </span>
        <span className="chip" data-tone="warn">
          {attention} need attention
        </span>
        <span className="chip" data-tone="muted">
          {unknown.length} unknown listener{unknown.length === 1 ? "" : "s"}
        </span>
      </section>

      <section className={styles.toolbar}>
        <label className={styles.select}>
          <span>Device</span>
          <select
            className="select"
            value={deviceId}
            onChange={(event) => {
              const next = new URLSearchParams(params);
              if (event.target.value) next.set("device", event.target.value);
              else next.delete("device");
              setParams(next, { replace: true });
            }}
          >
            <option value="">All devices</option>
            {(devices.data || []).map((device) => (
              <option key={device.id} value={device.id}>
                {device.name} · {device.id}
              </option>
            ))}
          </select>
        </label>
        <div className={styles.toolbarHint}>
          A forward is <strong>active</strong> only when a listener is observed at its bind
          address and port. Declarations never mark themselves active.
        </div>
      </section>

      <section className="panel">
        <div className="panelHeader">
          <div>
            <div className="sectionTitle">Declarations</div>
            <div className="sectionHint">
              {deviceId ? "Filtered to one device" : "All declared remote and local forwards"}
            </div>
          </div>
          <span className="chip" data-tone="muted">
            {items.length}
          </span>
        </div>

        {forwards.isPending ? (
          <div className="loadingPage">
            <Spinner size={18} /> Loading forwards…
          </div>
        ) : forwards.isError ? (
          <div className="panelBody">
            <ErrorState
              title="Could not load forwards"
              message={(forwards.error as Error).message}
              action={
                <button type="button" className="btn btnSm" onClick={() => void forwards.refetch()}>
                  Try again
                </button>
              }
            />
          </div>
        ) : items.length === 0 ? (
          <EmptyState
            title={deviceId ? "No forwards for this device" : "No forward declarations"}
            description="Create a declaration, dry-run it, and attach a listener from Lab mode."
            action={
              <button
                type="button"
                className="btn btnPrimary btnSm"
                onClick={() => setCreateRequest({})}
              >
                <Plus size={14} /> New forward
              </button>
            }
          />
        ) : (
          <>
          <div className={`tableWrap ${styles.desktopOnly}`}>
            <table className="table">
              <thead>
                <tr>
                  <th>Device</th>
                  <th>Route</th>
                  <th>Status</th>
                  <th>Desired</th>
                  <th>Listener / session</th>
                  <th>Updated</th>
                  <th>Actions</th>
                </tr>
              </thead>
              <tbody>
                {items.map((forward) => (
                  <tr key={forward.id}>
                    <td>
                      <div className={styles.deviceCell}>
                        <Link to={`/devices/${forward.deviceId}`} className={styles.deviceLink}>
                          {forward.deviceName}
                        </Link>
                        <span className={styles.forwardId}>{forward.id}</span>
                      </div>
                    </td>
                    <td>
                      <div className={styles.route}>
                        <span className="mono">
                          {forward.bindAddr}:{forward.bindPort}
                        </span>
                        <span className={styles.arrow}>→</span>
                        <span className="mono">
                          {forward.targetHost}:{forward.targetPort}
                        </span>
                        <span className="chip" data-tone="muted">
                          {forward.protocol}
                        </span>
                      </div>
                      <div className={styles.routeMeta}>
                        {forward.direction} · verified{" "}
                        {forward.lastVerifiedAt
                          ? formatRelative(forward.lastVerifiedAt, now)
                          : "never"}
                      </div>
                    </td>
                    <td>
                      <ForwardPill status={forward.status} />
                    </td>
                    <td>
                      <span className="chip" data-tone={forward.desiredState === "down" ? "muted" : "accent"}>
                        {forward.desiredState}
                      </span>
                    </td>
                    <td>
                      {forward.listener ? (
                        <div className={styles.listener}>
                          <span className="mono">
                            {forward.listener.bindAddr}:{forward.listener.port}
                          </span>
                          <span>
                            {forward.listener.sshUser || "unknown user"} · session{" "}
                            {forward.listener.sessionId || "—"}
                          </span>
                          <span className="muted">
                            pid {forward.listener.pid ?? "—"} · seen{" "}
                            {formatRelative(forward.listener.observedAt, now)}
                          </span>
                        </div>
                      ) : (
                        <span className="muted">No listener observed</span>
                      )}
                    </td>
                    <td title={forward.updatedAt}>{formatRelative(forward.updatedAt, now)}</td>
                    <td>
                      <div className={styles.rowActions}>
                        <button
                          type="button"
                          className="btn btnSm"
                          onClick={() => setPending({ kind: "verify", forward })}
                          title="Verify against the observed listener"
                        >
                          <ArrowClockwise size={13} /> Verify
                        </button>
                        <button
                          type="button"
                          className="btn btnSm"
                          onClick={() => setPending({ kind: "disable", forward })}
                          title="Set desired state to down and verify"
                        >
                          <Power size={13} /> Disable
                        </button>
                        <button
                          type="button"
                          className="btn btnSm btnDanger"
                          onClick={() => setPending({ kind: "delete", forward })}
                          title="Delete the declaration"
                        >
                          <Trash size={13} /> Delete
                        </button>
                      </div>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          <div className={styles.mobileCards}>
            {items.map((forward) => (
              <article key={forward.id} className={styles.fwdCard}>
                <div className={styles.fwdCardTop}>
                  <Link to={`/devices/${forward.deviceId}`} className={styles.deviceLink}>
                    {forward.deviceName}
                  </Link>
                  <ForwardPill status={forward.status} />
                </div>
                <div className={styles.fwdCardRoute}>
                  <span className="mono">
                    {forward.bindAddr}:{forward.bindPort}
                  </span>
                  <span className={styles.arrow}>→</span>
                  <span className="mono">
                    {forward.targetHost}:{forward.targetPort}
                  </span>
                </div>
                <div className={styles.fwdCardMeta}>
                  {forward.direction} · {forward.protocol} · desired {forward.desiredState} ·
                  verified {forward.lastVerifiedAt ? formatRelative(forward.lastVerifiedAt, now) : "never"}
                </div>
                <div className={styles.fwdCardListener}>
                  {forward.listener ? (
                    <>
                      <span className="mono">
                        {forward.listener.sshUser || "unknown user"} · session{" "}
                        {forward.listener.sessionId || "—"}
                      </span>
                      <span className="muted">
                        pid {forward.listener.pid ?? "—"} · seen{" "}
                        {formatRelative(forward.listener.observedAt, now)}
                      </span>
                    </>
                  ) : (
                    <span className="muted">No listener observed</span>
                  )}
                </div>
                <div className={styles.fwdCardActions}>
                  <button
                    type="button"
                    className="btn btnSm"
                    onClick={() => setPending({ kind: "verify", forward })}
                  >
                    <ArrowClockwise size={13} /> Verify
                  </button>
                  <button
                    type="button"
                    className="btn btnSm"
                    onClick={() => setPending({ kind: "disable", forward })}
                  >
                    <Power size={13} /> Disable
                  </button>
                  <button
                    type="button"
                    className="btn btnSm btnDanger"
                    onClick={() => setPending({ kind: "delete", forward })}
                  >
                    <Trash size={13} /> Delete
                  </button>
                </div>
              </article>
            ))}
          </div>
          </>
        )}
      </section>

      <section className="panel">
        <div className="panelHeader">
          <div>
            <div className="sectionTitle">Unknown listeners</div>
            <div className="sectionHint">
              Loopback ports observed on the VPS with no declaration. Adopt one as a definition or
              leave it as noise.
            </div>
          </div>
          <span className="chip" data-tone={unknown.length ? "warn" : "muted"}>
            {unknown.length}
          </span>
        </div>
        {unknown.length === 0 ? (
          <EmptyState title="No unknown listeners" description="Every observed listener has a declaration." />
        ) : (
          <>
          <div className={`tableWrap ${styles.desktopOnly}`}>
            <table className="table">
              <thead>
                <tr>
                  <th>Bind</th>
                  <th>User</th>
                  <th>Session</th>
                  <th>Source IP</th>
                  <th>Observed</th>
                  <th />
                </tr>
              </thead>
              <tbody>
                {unknown.map((listener) => (
                  <tr key={`${listener.bindAddr}:${listener.port}`}>
                    <td className="mono">
                      {listener.bindAddr}:{listener.port}
                    </td>
                    <td>{listener.sshUser || "unknown"}</td>
                    <td className="mono">{listener.sessionId || "—"}</td>
                    <td className="mono">{listener.sourceIp || "—"}</td>
                    <td title={listener.observedAt}>
                      {formatRelative(listener.observedAt, now)}
                    </td>
                    <td>
                      <button
                        type="button"
                        className="btn btnSm"
                        onClick={() => setCreateRequest({ port: listener.port })}
                      >
                        Create definition
                      </button>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          <div className={styles.mobileUnknown}>
            {unknown.map((listener) => (
              <article key={`${listener.bindAddr}:${listener.port}`} className={styles.unknownCard}>
                <div className={styles.unknownTop}>
                  <span className="mono">
                    {listener.bindAddr}:{listener.port}
                  </span>
                  <span className="chip" data-tone="warn">
                    {listener.sshUser || "unknown"}
                  </span>
                </div>
                <div className={styles.fwdCardMeta}>
                  session {listener.sessionId || "—"} · {listener.sourceIp || "no source"} ·{" "}
                  {formatRelative(listener.observedAt, now)}
                </div>
                <button
                  type="button"
                  className="btn btnSm"
                  onClick={() => setCreateRequest({ port: listener.port })}
                >
                  Create definition
                </button>
              </article>
            ))}
          </div>
          </>
        )}
      </section>

      {createRequest ? (
        <ForwardModal
          devices={devices.data || []}
          prefillPort={createRequest.port}
          onClose={() => setCreateRequest(null)}
        />
      ) : null}

      {pending ? (
        <ForwardActionDialog
          pending={pending}
          onClose={() => setPending(null)}
          onApplied={async (command) => {
            const wasDelete = pending.kind === "delete";
            const deleted = command.result?.deleted;
            if (wasDelete && deleted === false) {
              setNotice({
                tone: "warn",
                message:
                  "Delete kept the declaration disabled because a listener is still present. Disconnect the SSH session, then delete again.",
              });
            } else {
              setNotice({
                tone: "ok",
                message:
                  pending.kind === "delete"
                    ? "Forward declaration deleted."
                    : pending.kind === "disable"
                      ? "Forward disabled and verified."
                      : "Forward verified against the observed listener.",
              });
            }
            setPending(null);
            await refreshAfterCommand();
          }}
        />
      ) : null}
    </div>
  );
}

function ForwardActionDialog({
  pending,
  onClose,
  onApplied,
}: {
  pending: PendingAction;
  onClose: () => void;
  onApplied: (command: CommandView) => Promise<void>;
}) {
  const [busy, setBusy] = useState(false);
  const [command, setCommand] = useState<CommandView | null>(null);
  const [error, setError] = useState<string | null>(null);
  const forward = pending.forward;

  const titles: Record<ActionKind, string> = {
    verify: "Verify forward",
    disable: "Disable forward",
    delete: "Delete forward",
  };
  const labels: Record<ActionKind, string> = {
    verify: "Verify now",
    disable: "Disable and verify",
    delete: "Delete declaration",
  };

  async function run() {
    setBusy(true);
    setError(null);
    try {
      const { commandId } =
        pending.kind === "verify"
          ? await verifyForward(forward.id)
          : pending.kind === "disable"
            ? await disableForward(forward.id)
            : await deleteForward(forward.id);
      const result = await runCommand(commandId, setCommand);
      if (result.status === "failed") throw new Error(commandProblem(result));
      await onApplied(result);
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : (err as Error).message);
    } finally {
      setBusy(false);
    }
  }

  return (
    <Modal
      title={titles[pending.kind]}
      subtitle={`${forward.bindAddr}:${forward.bindPort} → ${forward.targetHost}:${forward.targetPort}`}
      size="sm"
      onClose={onClose}
      busy={busy}
      footer={
        <>
          <button type="button" className="btn" onClick={onClose} disabled={busy}>
            Cancel
          </button>
          <button
            type="button"
            className={pending.kind === "delete" ? "btn btnDanger" : "btn btnPrimary"}
            onClick={run}
            disabled={busy}
          >
            {busy ? <Spinner /> : pending.kind === "delete" ? <Trash size={14} /> : null}
            {busy ? "Working…" : labels[pending.kind]}
          </button>
        </>
      }
    >
      <div className="stack" style={{ gap: 12 }}>
        {pending.kind === "verify" ? (
          <p>
            Recompute status from the lab listener table. This updates{" "}
            <span className="mono">last_verified_at</span> and writes an activity event. It never
            fakes a success.
          </p>
        ) : pending.kind === "disable" ? (
          <p>
            Set the desired state to down, then verify. If the SSH session is still connected, the
            status becomes <strong>still listening</strong> and the app asks you to disconnect it.
          </p>
        ) : (
          <p>
            The declaration is removed only when no listener remains. If a listener is still
            present, the row is kept disabled and reported as <strong>still listening</strong>.
          </p>
        )}
        <div className={styles.dialogFacts}>
          <span className="chip" data-tone="muted">
            desired {forward.desiredState}
          </span>
          <span className="chip" data-tone="muted">
            {forward.listener ? "listener present" : "no listener"}
          </span>
          <span className="chip" data-tone="muted">
            {forward.status}
          </span>
        </div>
        <CommandProgress command={command} error={error} successLabel="Applied" />
      </div>
    </Modal>
  );
}
