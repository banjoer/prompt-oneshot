import { useState, type ReactNode } from "react";
import { useQuery } from "@tanstack/react-query";
import {
  ArrowsClockwise,
  Clock,
  Flask,
  HardDrives,
  Lightning,
  Plugs,
  Pulse,
} from "@phosphor-icons/react";
import { api } from "../../lib/data/client";
import type { LabStateResponse } from "../../lib/data/contracts";
import { formatAge, formatOffset, formatTimestamp } from "../../lib/data/models";
import { keys } from "../../lib/query/keys";
import { useRunCommand } from "../../lib/query/useRunCommand";
import { Button } from "../../components/Button";
import { CommandBanner } from "../../components/CommandBanner";
import { ErrorState, LoadingState } from "../../components/PageState";
import { StatusPill } from "../../components/StatusPill";
import styles from "./LabPage.module.css";

export function LabPage() {
  const runner = useRunCommand();
  const [listener, setListener] = useState({
    port: "20010",
    sshUser: "pedro",
    sessionId: "sess-lab",
    sourceIp: "192.168.1.40",
    pid: "9001",
  });
  const [listenerError, setListenerError] = useState<string | null>(null);

  const state = useQuery({
    queryKey: keys.lab,
    queryFn: () => api.get<LabStateResponse>("/lab/state"),
    refetchInterval: 5000,
  });

  const busy = runner.status === "running";

  async function runScan() {
    await runner.run(() => api.post<{ commandId: string }>("/lab/scan"), {
      label: "Home scan queued",
    });
  }

  async function runAgent() {
    await runner.run(() => api.post<{ commandId: string }>("/lab/agent"), {
      label: "Agent heartbeat queued",
    });
  }

  async function advance(seconds: number) {
    await runner.run(
      () => api.post<{ commandId: string }>("/lab/clock", { advanceSeconds: seconds }),
      { label: `Advancing demo clock by ${seconds}s` },
    );
  }

  async function resetClock() {
    await runner.run(() => api.post<{ commandId: string }>("/lab/clock", { reset: true }), {
      label: "Resetting demo clock",
    });
  }

  async function listenerAction(action: "attach" | "detach") {
    const port = Number(listener.port);
    if (!Number.isInteger(port) || port < 1 || port > 65535) {
      setListenerError("Port must be an integer between 1 and 65535.");
      return;
    }
    setListenerError(null);
    await runner.run(
      () =>
        api.post<{ commandId: string }>("/lab/listener", {
          action,
          bindAddr: "127.0.0.1",
          port,
          sshUser: listener.sshUser,
          sessionId: listener.sessionId || null,
          sourceIp: listener.sourceIp || null,
          pid: listener.pid ? Number(listener.pid) : null,
        }),
      { label: `${action === "attach" ? "Attaching" : "Detaching"} listener on ${port}` },
    );
  }

  const data = state.data;
  const counts = data?.counts ?? {};

  return (
    <div className={styles.page}>
      <header className={styles.header}>
        <div>
          <h2 className={styles.title}>Lab mode</h2>
          <p className={styles.subtitle}>
            A deterministic stand-in for a real LAN and sshd. Every action still travels through
            the ingest seats, identity resolution, presence, and forward read-back — nothing here
            bypasses production logic.
          </p>
        </div>
        <div className={styles.clockBadge}>
          <Clock size={17} aria-hidden="true" />
          {formatOffset(data?.clockOffsetSeconds ?? 0)}
        </div>
      </header>

      <CommandBanner status={runner.status} detail={runner.detail} />

      {state.isLoading ? (
        <LoadingState label="Reading lab state…" rows={5} />
      ) : state.isError ? (
        <ErrorState error={state.error} onRetry={() => state.refetch()} />
      ) : (
        <>
          <section className={styles.panel} aria-labelledby="generators">
            <div className={styles.panelHead}>
              <h3 id="generators">Generators &amp; clock</h3>
              <span className={styles.hint}>Commands run on atlas-apply, then the page refreshes.</span>
            </div>
            <div className={styles.actionsGrid}>
              <ActionCard
                icon={<HardDrives size={20} />}
                title="Home scan"
                detail="Canned 192.168.1.0/24 scan with kamino, Acme Displays, and a new Shelly."
              >
                <Button variant="primary" onClick={runScan} disabled={busy} loading={busy}>
                  Run home scan
                </Button>
              </ActionCard>
              <ActionCard
                icon={<Pulse size={20} />}
                title="Agent heartbeat"
                detail="MacBook Pro inventory: Wi-Fi and SSH interfaces plus the agent service."
              >
                <Button onClick={runAgent} disabled={busy} loading={busy}>
                  Run agent heartbeat
                </Button>
              </ActionCard>
              <ActionCard
                icon={<Clock size={20} />}
                title="Demo clock"
                detail="Advance computed time to flip stale devices offline and age collectors."
              >
                <div className={styles.buttonRow}>
                  <Button size="sm" onClick={() => advance(600)} disabled={busy}>
                    +10 minutes
                  </Button>
                  <Button size="sm" onClick={() => advance(3600)} disabled={busy}>
                    +1 hour
                  </Button>
                  <Button size="sm" variant="ghost" onClick={resetClock} disabled={busy}>
                    Reset clock
                  </Button>
                </div>
              </ActionCard>
            </div>
          </section>

          <div className={styles.twoCol}>
            <section className={styles.panel} aria-labelledby="listener-heading">
              <div className={styles.panelHead}>
                <h3 id="listener-heading">SSH listener adapter</h3>
                <span className={styles.hint}>Simulates what an sshd sees.</span>
              </div>
              <div className={styles.listenerGrid}>
                <label className={styles.field}>
                  <span>Port</span>
                  <input
                    type="number"
                    inputMode="numeric"
                    min={1}
                    max={65535}
                    value={listener.port}
                    onChange={(event) => setListener({ ...listener, port: event.target.value })}
                  />
                </label>
                <label className={styles.field}>
                  <span>SSH user</span>
                  <input
                    value={listener.sshUser}
                    onChange={(event) => setListener({ ...listener, sshUser: event.target.value })}
                  />
                </label>
                <label className={styles.field}>
                  <span>Session id</span>
                  <input
                    value={listener.sessionId}
                    onChange={(event) =>
                      setListener({ ...listener, sessionId: event.target.value })
                    }
                  />
                </label>
                <label className={styles.field}>
                  <span>Source IP</span>
                  <input
                    value={listener.sourceIp}
                    onChange={(event) => setListener({ ...listener, sourceIp: event.target.value })}
                  />
                </label>
                <label className={styles.field}>
                  <span>PID</span>
                  <input
                    type="number"
                    inputMode="numeric"
                    value={listener.pid}
                    onChange={(event) => setListener({ ...listener, pid: event.target.value })}
                  />
                </label>
                <div className={styles.field}>
                  <span>Bind address</span>
                  <code className={styles.readonly}>127.0.0.1</code>
                </div>
              </div>
              {listenerError ? (
                <p className={styles.formError} role="alert">
                  {listenerError}
                </p>
              ) : null}
              <div className={styles.buttonRow}>
                <Button
                  variant="primary"
                  icon={<Lightning size={15} />}
                  onClick={() => listenerAction("attach")}
                  disabled={busy}
                >
                  Attach listener
                </Button>
                <Button
                  variant="danger"
                  icon={<Plugs size={15} />}
                  onClick={() => listenerAction("detach")}
                  disabled={busy}
                >
                  Detach listener
                </Button>
              </div>
            </section>

            <section className={styles.panel} aria-labelledby="state-heading">
              <div className={styles.panelHead}>
                <h3 id="state-heading">Seeded state</h3>
                <Button
                  size="sm"
                  variant="ghost"
                  icon={<ArrowsClockwise size={14} />}
                  onClick={() => state.refetch()}
                  loading={state.isFetching}
                >
                  Refresh
                </Button>
              </div>
              <dl className={styles.counts}>
                {Object.entries({
                  devices: "Devices",
                  interfaces: "Interfaces",
                  services: "Services",
                  forwards: "Forwards",
                  listeners: "Listeners",
                  events: "Events",
                  audit: "Audit",
                }).map(([key, label]) => (
                  <div key={key}>
                    <dt>{label}</dt>
                    <dd>{counts[key] ?? "—"}</dd>
                  </div>
                ))}
              </dl>
              <div className={styles.healthRow}>
                <span>Home collector</span>
                <StatusPill
                  status={
                    data?.homeCollectorStatus === "healthy"
                      ? "healthy"
                      : data?.homeCollectorStatus === "stale"
                        ? "stale"
                        : "offline"
                  }
                />
              </div>
            </section>
          </div>

          <div className={styles.twoCol}>
            <section className={styles.panel} aria-labelledby="queues-heading">
              <div className={styles.panelHead}>
                <h3 id="queues-heading">Queue depths</h3>
                <span className={styles.hint}>Durable broker in jobs.db</span>
              </div>
              <div className={styles.queueWrap}>
                <table className={styles.queueTable}>
                  <thead>
                    <tr>
                      <th scope="col">Queue</th>
                      <th scope="col">Ready</th>
                      <th scope="col">Leased</th>
                      <th scope="col">Dead</th>
                      <th scope="col">Offset</th>
                    </tr>
                  </thead>
                  <tbody>
                    {(data?.queues ?? []).map((queue) => (
                      <tr key={queue.name}>
                        <td>
                          <code>{queue.name}</code>
                        </td>
                        <td>{queue.ready}</td>
                        <td>{queue.leased}</td>
                        <td className={queue.dead ? styles.dead : undefined}>{queue.dead}</td>
                        <td>{queue.offset}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </section>

            <section className={styles.panel} aria-labelledby="last-command">
              <div className={styles.panelHead}>
                <h3 id="last-command">Last command</h3>
              </div>
              {data?.lastCommand ? (
                <div className={styles.commandCard}>
                  <div className={styles.commandTop}>
                    <code>{data.lastCommand.kind}</code>
                    <StatusPill
                      status={
                        data.lastCommand.status === "applied"
                          ? "active"
                          : data.lastCommand.status === "failed"
                            ? "conflict"
                            : "pending"
                      }
                      label={data.lastCommand.status}
                    />
                  </div>
                  <dl className={styles.commandMeta}>
                    <div>
                      <dt>ID</dt>
                      <dd>
                        <code>{data.lastCommand.id}</code>
                      </dd>
                    </div>
                    <div>
                      <dt>Endpoint</dt>
                      <dd>
                        <code>{data.lastCommand.endpoint}</code>
                      </dd>
                    </div>
                    <div>
                      <dt>Created</dt>
                      <dd title={formatTimestamp(data.lastCommand.createdAt)}>
                        {formatAge(data.lastCommand.createdAt)}
                      </dd>
                    </div>
                    <div>
                      <dt>Updated</dt>
                      <dd title={formatTimestamp(data.lastCommand.updatedAt)}>
                        {formatAge(data.lastCommand.updatedAt)}
                      </dd>
                    </div>
                  </dl>
                  {data.lastCommand.result ? (
                    <pre className={styles.result}>
                      {JSON.stringify(data.lastCommand.result, null, 2).slice(0, 1200)}
                    </pre>
                  ) : null}
                  {data.lastCommand.problem ? (
                    <p className={styles.commandProblem}>{data.lastCommand.problem.detail}</p>
                  ) : null}
                </div>
              ) : (
                <p className={styles.emptyCommand}>No command has run yet.</p>
              )}
            </section>
          </div>

          <p className={styles.footnote}>
            <Flask size={14} aria-hidden="true" /> Lab mutations require a session and CSRF token,
            enqueue real commands, and never fake forward success.
          </p>
        </>
      )}
    </div>
  );
}

function ActionCard({
  icon,
  title,
  detail,
  children,
}: {
  icon: ReactNode;
  title: string;
  detail: string;
  children: ReactNode;
}) {
  return (
    <div className={styles.actionCard}>
      <span className={styles.actionIcon} aria-hidden="true">
        {icon}
      </span>
      <div className={styles.actionBody}>
        <h4>{title}</h4>
        <p>{detail}</p>
      </div>
      <div className={styles.actionButtons}>{children}</div>
    </div>
  );
}
