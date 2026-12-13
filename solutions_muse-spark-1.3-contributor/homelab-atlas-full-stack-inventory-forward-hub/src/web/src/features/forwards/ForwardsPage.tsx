import { useState } from "react";
import { Link } from "react-router";
import { useQuery } from "@tanstack/react-query";
import {
  ArrowsClockwise,
  Plugs,
  Plus,
  Trash,
  WarningCircle,
} from "@phosphor-icons/react";
import { api } from "../../lib/data/client";
import type {
  CommandView,
  DeviceListResponse,
  ForwardListResponse,
  ForwardView,
  ListenerView,
} from "../../lib/data/contracts";
import { formatAge, formatTimestamp } from "../../lib/data/models";
import { keys } from "../../lib/query/keys";
import { useClockOffset } from "../../lib/query/hooks";
import { useRunCommand } from "../../lib/query/useRunCommand";
import { Button } from "../../components/Button";
import { CommandBanner } from "../../components/CommandBanner";
import { CopyButton } from "../../components/CopyButton";
import { EmptyState, ErrorState, LoadingState } from "../../components/PageState";
import { Modal } from "../../components/Modal";
import { StatusPill } from "../../components/StatusPill";
import { ForwardModal } from "./ForwardModal";
import styles from "./ForwardsPage.module.css";

type ConfirmKind = "verify" | "disable" | "delete";

export function ForwardsPage() {
  const [deviceFilter, setDeviceFilter] = useState("");
  const [newOpen, setNewOpen] = useState(false);
  const [initialPort, setInitialPort] = useState<number | null>(null);
  const [confirm, setConfirm] = useState<{ kind: ConfirmKind; forward: ForwardView } | null>(null);
  const offset = useClockOffset();
  const runner = useRunCommand();

  const forwardsQuery = useQuery({
    queryKey: keys.forwards(deviceFilter),
    queryFn: () =>
      api.get<ForwardListResponse>(
        `/forwards${deviceFilter ? `?deviceId=${encodeURIComponent(deviceFilter)}` : ""}`,
      ),
    refetchInterval: 15000,
    enabled: !confirm && !newOpen,
  });

  const devicesQuery = useQuery({
    queryKey: ["devices", "all"],
    queryFn: () => api.get<DeviceListResponse>("/devices?limit=200"),
  });

  const items = forwardsQuery.data?.items ?? [];
  const unknown = forwardsQuery.data?.unknownListeners ?? [];
  const active = items.filter((item) => item.status === "active").length;
  const attention = items.filter(
    (item) => item.status !== "active" && item.status !== "down",
  ).length;

  function openNew(port: number | null) {
    runner.reset();
    setInitialPort(port);
    setNewOpen(true);
  }

  function openConfirm(kind: ConfirmKind, forward: ForwardView) {
    runner.reset();
    setConfirm({ kind, forward });
  }

  async function act(
    kind: "verify" | ConfirmKind,
    forward: ForwardView,
  ): Promise<CommandView | null> {
    if (kind === "verify") {
      return runner.run(() =>
        api.post<{ commandId: string }>(`/forwards/${forward.id}/verify`),
      );
    }
    if (kind === "disable") {
      return runner.run(() =>
        api.post<{ commandId: string }>(`/forwards/${forward.id}/disable`),
      );
    }
    return runner.run(() => api.delete<{ commandId: string }>(`/forwards/${forward.id}`));
  }

  return (
    <div className={styles.page}>
      <header className={styles.header}>
        <div>
          <h2 className={styles.title}>Every forward, every listener</h2>
          <p className={styles.subtitle}>
            Declarations are intent; listener observations are truth. A forward is active only
            while a loopback listener is actually present.
          </p>
        </div>
        <div className={styles.headerActions}>
          <span className={styles.stat}>
            <strong>{active}</strong> active
          </span>
          <span className={styles.stat}>
            <strong>{attention}</strong> need attention
          </span>
          <Button variant="primary" icon={<Plus size={16} />} onClick={() => openNew(null)}>
            New forward
          </Button>
        </div>
      </header>

      <div className={styles.toolbar}>
        <label className={styles.filter}>
          <span>Device</span>
          <select value={deviceFilter} onChange={(event) => setDeviceFilter(event.target.value)}>
            <option value="">All devices</option>
            {(devicesQuery.data?.items ?? []).map((device) => (
              <option key={device.id} value={device.id}>
                {device.name}
              </option>
            ))}
          </select>
        </label>
        <span className={styles.updated}>
          {forwardsQuery.dataUpdatedAt
            ? `Updated ${Math.max(0, Math.round((Date.now() - forwardsQuery.dataUpdatedAt) / 1000))}s ago`
            : "—"}
        </span>
        <Button
          size="sm"
          variant="ghost"
          icon={<ArrowsClockwise size={15} />}
          onClick={() => forwardsQuery.refetch()}
          loading={forwardsQuery.isFetching}
        >
          Refresh
        </Button>
      </div>

      <CommandBanner status={runner.status} detail={runner.detail} />

      {forwardsQuery.isLoading ? (
        <LoadingState label="Reading forward declarations…" rows={6} />
      ) : forwardsQuery.isError ? (
        <ErrorState error={forwardsQuery.error} onRetry={() => forwardsQuery.refetch()} />
      ) : items.length === 0 ? (
        <EmptyState
          icon={<Plugs size={22} />}
          title="No forward declarations"
          detail="Create a loopback forward to expose a service on the VPS. The dry-run shows the exact ssh -R command before anything is written."
          action={
            <Button variant="primary" onClick={() => openNew(null)}>
              New forward
            </Button>
          }
        />
      ) : (
        <section className={styles.tableCard} aria-label="Forward declarations">
          <table className={styles.table}>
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
                <th scope="col" className={styles.actionsHead}>
                  Actions
                </th>
              </tr>
            </thead>
            <tbody>
              {items.map((forward) => (
                <tr key={forward.id}>
                  <td data-label="Device">
                    <Link to={`/devices/${forward.deviceId}`} className={styles.deviceLink}>
                      {forward.deviceName}
                    </Link>
                  </td>
                  <td data-label="Direction">{forward.direction}</td>
                  <td data-label="Bind">
                    <code>
                      {forward.bindAddr}:{forward.bindPort}
                    </code>
                  </td>
                  <td data-label="Target">
                    <code>
                      {forward.targetHost}:{forward.targetPort}
                    </code>
                  </td>
                  <td data-label="Protocol">
                    <span className={styles.tag}>{forward.protocol}</span>
                  </td>
                  <td data-label="Status">
                    <StatusPill status={forward.status} />
                  </td>
                  <td data-label="Listener">
                    {forward.listener ? (
                      <span className={styles.listener}>
                        <code>{forward.listener.sessionId ?? "session"}</code>
                        <span>
                          {forward.listener.sshUser ?? "unknown user"} · pid{" "}
                          {forward.listener.pid ?? "—"} ·{" "}
                          {formatAge(forward.listener.observedAt, offset)}
                        </span>
                      </span>
                    ) : (
                      <span className={styles.none}>no listener observed</span>
                    )}
                  </td>
                  <td
                    data-label="Updated"
                    title={formatTimestamp(forward.updatedAt, offset)}
                    className={styles.updatedCell}
                  >
                    {formatAge(forward.updatedAt, offset)}
                  </td>
                  <td data-label="Actions">
                    <div className={styles.rowActions}>
                      <CopyButton value={forward.snippet} label="Copy" small />
                      <Button
                        size="sm"
                        variant="ghost"
                        onClick={() => openConfirm("verify", forward)}
                      >
                        Verify
                      </Button>
                      <Button
                        size="sm"
                        variant="ghost"
                        onClick={() => openConfirm("disable", forward)}
                        disabled={forward.desiredState === "down"}
                      >
                        Disable
                      </Button>
                      <Button
                        size="sm"
                        variant="danger"
                        onClick={() => openConfirm("delete", forward)}
                        aria-label={`Delete forward ${forward.bindPort}`}
                      >
                        <Trash size={14} />
                      </Button>
                    </div>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </section>
      )}

      <section className={styles.unknown} aria-labelledby="unknown-listeners">
        <div className={styles.unknownHead}>
          <div>
            <h3 id="unknown-listeners">Unknown listeners</h3>
            <p>Loopback ports observed by the lab adapter with no declaration. Adopt one to make it manageable.</p>
          </div>
          <span className={styles.count}>{unknown.length}</span>
        </div>
        {unknown.length === 0 ? (
          <p className={styles.unknownEmpty}>No undocumented loopback listeners are observed.</p>
        ) : (
          <div className={styles.unknownGrid}>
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

      <ForwardModal
        open={newOpen}
        onClose={() => {
          setNewOpen(false);
          setInitialPort(null);
        }}
        devices={devicesQuery.data?.items ?? []}
        devicesLoading={devicesQuery.isLoading}
        initialPort={initialPort}
      />

      <Modal
        open={confirm !== null}
        title={
          confirm?.kind === "delete"
            ? "Delete forward"
            : confirm?.kind === "disable"
              ? "Disable forward"
              : "Verify forward"
        }
        description={
          confirm
            ? `${confirm.forward.deviceName} · ${confirm.forward.bindAddr}:${confirm.forward.bindPort} → ${confirm.forward.targetHost}:${confirm.forward.targetPort}`
            : undefined
        }
        onClose={() => {
          if (runner.status !== "running") {
            setConfirm(null);
            runner.reset();
          }
        }}
        footer={
          <>
            <Button
              onClick={() => {
                setConfirm(null);
                runner.reset();
              }}
              disabled={runner.status === "running"}
            >
              Cancel
            </Button>
            <Button
              variant={confirm?.kind === "delete" ? "danger" : "primary"}
              loading={runner.status === "running"}
              onClick={async () => {
                if (!confirm) return;
                const command = await act(confirm.kind, confirm.forward);
                if (command?.status === "applied") {
                  setConfirm(null);
                }
              }}
            >
              {confirm?.kind === "delete"
                ? "Delete declaration"
                : confirm?.kind === "disable"
                  ? "Disable and verify"
                  : "Verify now"}
            </Button>
          </>
        }
      >
        {confirm?.kind === "delete" ? (
          <div className={styles.confirmText}>
            <WarningCircle size={20} aria-hidden="true" />
            <p>
              The declaration is removed only when no listener remains on{" "}
              <code>{confirm.forward.bindAddr}:{confirm.forward.bindPort}</code>. If the listener is
              still present, the row stays disabled and reports <strong>still listening</strong> —
              disconnect the SSH session first.
            </p>
          </div>
        ) : confirm?.kind === "disable" ? (
          <div className={styles.confirmText}>
            <WarningCircle size={20} aria-hidden="true" />
            <p>
              Sets <code>desired_state = down</code> and verifies the listener. If the session is
              still connected, the status becomes <strong>still listening</strong>; disconnect it
              from the VPS.
            </p>
          </div>
        ) : (
          <div className={styles.confirmText}>
            <WarningCircle size={20} aria-hidden="true" />
            <p>
              Read-back only: enqueues <code>atlas.forward.verify</code> and checks the lab
              adapter&apos;s listeners. A missing listener stays visible as{" "}
              <strong>unverified</strong>; no fake success.
            </p>
          </div>
        )}
        <CommandBanner status={runner.status} detail={runner.detail} />
      </Modal>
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
    <div className={styles.unknownCard}>
      <div className={styles.unknownTop}>
        <code className={styles.unknownPort}>
          {listener.bindAddr}:{listener.port}
        </code>
        <StatusPill status="review" label="Undeclared" />
      </div>
      <dl className={styles.unknownMeta}>
        <div>
          <dt>Session</dt>
          <dd>{listener.sessionId ?? "—"}</dd>
        </div>
        <div>
          <dt>User</dt>
          <dd>{listener.sshUser ?? "—"}</dd>
        </div>
        <div>
          <dt>Source</dt>
          <dd>{listener.sourceIp ?? "—"}</dd>
        </div>
        <div>
          <dt>Observed</dt>
          <dd>{formatAge(listener.observedAt, offset)}</dd>
        </div>
      </dl>
      <Button size="sm" onClick={onCreate}>
        Create definition
      </Button>
    </div>
  );
}
