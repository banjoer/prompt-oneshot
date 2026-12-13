import { useState, type FormEvent, type ReactNode } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import {
  ArrowClockwise,
  ArrowUp,
  ClockCounterClockwise,
  Flask,
  Play,
  Plugs,
} from "@phosphor-icons/react";
import {
  commandProblem,
  fetchLabState,
  labAgent,
  labClock,
  labListener,
  labScan,
  runCommand,
} from "../../lib/data/client";
import type { CommandView } from "../../lib/data/contracts";
import { formatClockOffset, formatDateTime, formatRelative } from "../../lib/data/models";
import { queryKeys } from "../../lib/query/keys";
import { useModalAwareInterval, useNow } from "../../lib/hooks";
import { CommandProgress, ErrorState, Spinner } from "../../components/ui/Bits";
import styles from "./LabPage.module.css";

export function LabPage() {
  const queryClient = useQueryClient();
  const now = useNow(1000);
  const interval = useModalAwareInterval(8_000);
  const [busyKey, setBusyKey] = useState<string | null>(null);
  const [command, setCommand] = useState<CommandView | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [action, setAction] = useState<"attach" | "detach">("attach");
  const [port, setPort] = useState("20010");
  const [sshUser, setSshUser] = useState("pedro");
  const [sessionId, setSessionId] = useState("sess-lab");
  const [sourceIp, setSourceIp] = useState("192.168.1.40");
  const [pid, setPid] = useState("9001");

  const state = useQuery({
    queryKey: queryKeys.lab,
    queryFn: fetchLabState,
    refetchInterval: interval,
  });

  async function refreshAll() {
    await Promise.all([
      queryClient.invalidateQueries({ queryKey: queryKeys.lab }),
      queryClient.invalidateQueries({ queryKey: queryKeys.status }),
      queryClient.invalidateQueries({ queryKey: ["devices"] }),
      queryClient.invalidateQueries({ queryKey: ["device"] }),
      queryClient.invalidateQueries({ queryKey: ["forwards"] }),
      queryClient.invalidateQueries({ queryKey: queryKeys.collectors }),
      queryClient.invalidateQueries({ queryKey: ["audit"] }),
    ]);
  }

  async function perform(key: string, call: () => Promise<{ commandId: string }>) {
    if (busyKey) return;
    setBusyKey(key);
    setError(null);
    setCommand(null);
    try {
      const { commandId } = await call();
      const result = await runCommand(commandId, setCommand);
      if (result.status === "failed") throw new Error(commandProblem(result));
      await refreshAll();
    } catch (err) {
      setError((err as Error).message);
    } finally {
      setBusyKey(null);
    }
  }

  function submitListener(event: FormEvent) {
    event.preventDefault();
    const parsedPort = Number(port);
    const parsedPid = pid ? Number(pid) : undefined;
    if (!Number.isInteger(parsedPort) || parsedPort < 1 || parsedPort > 65535) {
      setError("Port must be an integer between 1 and 65535.");
      return;
    }
    void perform("listener", () =>
      labListener({
        action,
        bindAddr: "127.0.0.1",
        port: parsedPort,
        sshUser: sshUser || undefined,
        sessionId: sessionId || undefined,
        sourceIp: sourceIp || undefined,
        pid: parsedPid,
      }),
    );
  }

  const data = state.data;
  const counts = data?.counts;
  const lastCommand = command || data?.lastCommand || null;

  return (
    <div className="page">
      <header className="pageHeader">
        <div>
          <div className="pageEyebrow">Lab mode</div>
          <h1 className="pageTitle">Deterministic outside observations</h1>
          <p className="pageSubtitle">
            A canned home scan, an agent heartbeat, listener attach/detach and a demo clock — all
            through the same identity, presence and read-back logic as production observations.
          </p>
        </div>
        <div className="actions">
          <span className={styles.updated}>
            {state.isFetching ? <Spinner size={13} /> : null}
            Updated {formatRelative(new Date(state.dataUpdatedAt || Date.now()).toISOString(), now)}
          </span>
          <button type="button" className="btn btnSm" onClick={() => void state.refetch()}>
            <ArrowClockwise size={14} /> Refresh state
          </button>
        </div>
      </header>

      {state.isPending ? (
        <div className="loadingPage" style={{ minHeight: 80 }} aria-busy="true">
          <Spinner size={18} /> Loading lab state…
        </div>
      ) : null}
      {state.isError ? (
        <ErrorState
          title="Could not load lab state"
          message={(state.error as Error).message}
          action={
            <button type="button" className="btn btnSm" onClick={() => void state.refetch()}>
              Try again
            </button>
          }
        />
      ) : null}

      <div className="infoBox">
        <Flask size={18} style={{ flex: "none", marginTop: 1 }} />
        <span>
          Nothing here bypasses the pipeline. Every lab mutation requires a session and CSRF token,
          enqueues a broker command, and is applied by the <span className="mono">atlas-apply</span>{" "}
          seat.
        </span>
      </div>

      <section className={styles.summary} aria-label="Lab state summary">
        <Summary
          label="Demo clock"
          value={formatClockOffset(data?.clockOffsetSeconds || 0)}
          hint="server time = utc now + offset"
          icon={<ClockCounterClockwise size={17} />}
        />
        <Summary
          label="Devices"
          value={counts ? String(counts.devices) : "—"}
          hint={counts ? `${counts.online} online · ${counts.offline} offline` : "loading"}
          icon={<Play size={17} />}
        />
        <Summary
          label="Queue ready"
          value={
            data
              ? String(Object.values(data.queues).reduce((sum, queue) => sum + queue.ready, 0))
              : "—"
          }
          hint="all broker queues"
          icon={<Plugs size={17} />}
        />
        <Summary
          label="Last command"
          value={lastCommand ? lastCommand.status : "none"}
          hint={lastCommand ? lastCommand.kind || lastCommand.id : "no commands yet"}
          icon={<Flask size={17} />}
        />
      </section>

      {error ? (
        <ErrorState title="Lab action failed" message={error} />
      ) : null}
      {command || error ? (
        <div className={styles.commandLane}>
          <CommandProgress command={command} error={error} successLabel="Applied by atlas-apply" />
        </div>
      ) : null}

      <div className={styles.grid}>
        <section className="panel">
          <div className="panelHeader">
            <div>
              <div className="sectionTitle">Scenarios</div>
              <div className="sectionHint">Canned observations from the lab adapter.</div>
            </div>
          </div>
          <div className={`panelBody ${styles.stack}`}>
            <div className={styles.actionRow}>
              <div>
                <div className={styles.actionTitle}>Run home scan</div>
                <div className={styles.actionCopy}>
                  Three hosts: kamino, Acme Displays at .78 and a new Shelly at .65. Repeats never
                  duplicate devices.
                </div>
              </div>
              <button
                type="button"
                className="btn btnPrimary btnSm"
                onClick={() => void perform("scan", labScan)}
                disabled={Boolean(busyKey)}
              >
                {busyKey === "scan" ? <Spinner size={14} /> : <Play size={14} />}
                {busyKey === "scan" ? "Running…" : "Run scan"}
              </button>
            </div>
            <div className="divider" />
            <div className={styles.actionRow}>
              <div>
                <div className={styles.actionTitle}>Agent heartbeat</div>
                <div className={styles.actionCopy}>
                  The MacBook agent reports Wi-Fi and SSH interfaces plus its local agent service.
                </div>
              </div>
              <button
                type="button"
                className="btn btnSm"
                onClick={() => void perform("agent", labAgent)}
                disabled={Boolean(busyKey)}
              >
                {busyKey === "agent" ? <Spinner size={14} /> : <Play size={14} />}
                {busyKey === "agent" ? "Sending…" : "Heartbeat"}
              </button>
            </div>
          </div>
        </section>

        <section className="panel">
          <div className="panelHeader">
            <div>
              <div className="sectionTitle">Demo clock</div>
              <div className="sectionHint">Presence uses the offset immediately.</div>
            </div>
            <span className="chip" data-tone="accent">
              {formatClockOffset(data?.clockOffsetSeconds || 0)}
            </span>
          </div>
          <div className={`panelBody ${styles.stack}`}>
            <p className={styles.actionCopy}>
              Advancing the clock flips stale devices offline, writes one transition event per
              change, and makes the home collector banner appear. A scan brings fresh devices back.
            </p>
            <div className={styles.clockButtons}>
              <button
                type="button"
                className="btn btnSm"
                onClick={() => void perform("clock-600", () => labClock({ advanceSeconds: 600 }))}
                disabled={Boolean(busyKey)}
              >
                {busyKey === "clock-600" ? <Spinner size={13} /> : <ArrowUp size={13} />}
                +10 minutes
              </button>
              <button
                type="button"
                className="btn btnSm"
                onClick={() => void perform("clock-3600", () => labClock({ advanceSeconds: 3600 }))}
                disabled={Boolean(busyKey)}
              >
                {busyKey === "clock-3600" ? <Spinner size={13} /> : <ArrowUp size={13} />}
                +1 hour
              </button>
              <button
                type="button"
                className="btn btnSm"
                onClick={() => void perform("clock-reset", () => labClock({ reset: true }))}
                disabled={Boolean(busyKey)}
              >
                {busyKey === "clock-reset" ? <Spinner size={13} /> : <ClockCounterClockwise size={13} />}
                Reset clock
              </button>
            </div>
          </div>
        </section>

        <section className="panel">
          <div className="panelHeader">
            <div>
              <div className="sectionTitle">Listener attach / detach</div>
              <div className="sectionHint">The only source of SSH listener observations.</div>
            </div>
          </div>
          <form className={`panelBody ${styles.form}`} onSubmit={submitListener}>
            <div className={styles.twoCol}>
              <label className="field">
                <span className="label">Action</span>
                <select
                  className="select"
                  value={action}
                  onChange={(event) => setAction(event.target.value as "attach" | "detach")}
                >
                  <option value="attach">Attach</option>
                  <option value="detach">Detach</option>
                </select>
              </label>
              <label className="field">
                <span className="label">Port</span>
                <input
                  className="input mono"
                  inputMode="numeric"
                  value={port}
                  onChange={(event) => setPort(event.target.value)}
                />
              </label>
            </div>
            <div className={styles.twoCol}>
              <label className="field">
                <span className="label">SSH user</span>
                <input
                  className="input"
                  value={sshUser}
                  onChange={(event) => setSshUser(event.target.value)}
                />
              </label>
              <label className="field">
                <span className="label">Session id</span>
                <input
                  className="input mono"
                  value={sessionId}
                  onChange={(event) => setSessionId(event.target.value)}
                />
              </label>
            </div>
            <div className={styles.twoCol}>
              <label className="field">
                <span className="label">Source IP</span>
                <input
                  className="input mono"
                  value={sourceIp}
                  onChange={(event) => setSourceIp(event.target.value)}
                />
              </label>
              <label className="field">
                <span className="label">PID</span>
                <input
                  className="input mono"
                  inputMode="numeric"
                  value={pid}
                  onChange={(event) => setPid(event.target.value)}
                />
              </label>
            </div>
            <div className={styles.formFoot}>
              <span className="hint">
                Bind is fixed to <span className="mono">127.0.0.1</span>.
              </span>
              <button type="submit" className="btn btnPrimary btnSm" disabled={Boolean(busyKey)}>
                {busyKey === "listener" ? <Spinner size={14} /> : <Plugs size={14} />}
                {busyKey === "listener" ? "Applying…" : action === "attach" ? "Attach listener" : "Detach listener"}
              </button>
            </div>
          </form>
        </section>

        <section className="panel">
          <div className="panelHeader">
            <div>
              <div className="sectionTitle">Seeded snapshot</div>
              <div className="sectionHint">Live row counts for this library.</div>
            </div>
          </div>
          <div className="panelBody">
            <dl className={styles.snapshot}>
              <div>
                <dt>Devices</dt>
                <dd>{counts?.devices ?? "—"}</dd>
              </div>
              <div>
                <dt>Interfaces</dt>
                <dd>{counts?.interfaces ?? "—"}</dd>
              </div>
              <div>
                <dt>Services</dt>
                <dd>{counts?.services ?? "—"}</dd>
              </div>
              <div>
                <dt>Forwards</dt>
                <dd>{counts?.forwards ?? "—"}</dd>
              </div>
              <div>
                <dt>Active forwards</dt>
                <dd>{counts?.activeForwards ?? "—"}</dd>
              </div>
              <div>
                <dt>Listeners</dt>
                <dd>{counts?.listeners ?? "—"}</dd>
              </div>
              <div>
                <dt>Collectors</dt>
                <dd>{counts?.collectors ?? "—"}</dd>
              </div>
              <div>
                <dt>Audit rows</dt>
                <dd>{counts?.audit ?? "—"}</dd>
              </div>
            </dl>
            {data?.seededCounts ? (
              <p className={styles.seedLine}>
                Seeded: {data.seededCounts.devices} devices · {data.seededCounts.services} services ·{" "}
                {data.seededCounts.forwards} forwards · {data.seededCounts.listeners} listeners
              </p>
            ) : null}
          </div>
        </section>
      </div>

      <section className="panel">
        <div className="panelHeader">
          <div>
            <div className="sectionTitle">Queue depths</div>
            <div className="sectionHint">Durable broker queues in jobs.db.</div>
          </div>
        </div>
        <div className="tableWrap">
          <table className="table">
            <thead>
              <tr>
                <th>Queue</th>
                <th className="num">Ready</th>
                <th className="num">Leased</th>
                <th className="num">Dead</th>
              </tr>
            </thead>
            <tbody>
              {Object.entries(data?.queues || {}).map(([name, depth]) => (
                <tr key={name}>
                  <td className="mono">{name}</td>
                  <td className="num">{depth.ready}</td>
                  <td className="num">{depth.leased}</td>
                  <td className="num">{depth.dead}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </section>

      <section className="panel">
        <div className="panelHeader">
          <div>
            <div className="sectionTitle">Last command</div>
            <div className="sectionHint">The newest command in jobs.db, polled to completion.</div>
          </div>
          {lastCommand ? (
            <span className="chip" data-tone={lastCommand.status === "applied" ? "online" : lastCommand.status === "failed" ? "danger" : "warn"}>
              {lastCommand.status}
            </span>
          ) : null}
        </div>
        <div className="panelBody">
          {lastCommand ? (
            <div className={styles.commandCard}>
              <div className={styles.commandTop}>
                <span className="mono">{lastCommand.id}</span>
                <span className="muted">
                  {lastCommand.kind || lastCommand.endpoint} · {formatDateTime(lastCommand.updatedAt)}
                </span>
              </div>
              <pre className={styles.commandJson}>
                {JSON.stringify(
                  lastCommand.status === "failed"
                    ? lastCommand.problem
                    : lastCommand.result ?? { status: lastCommand.status },
                  null,
                  2,
                )}
              </pre>
            </div>
          ) : (
            <p className="muted">No commands have been enqueued yet.</p>
          )}
        </div>
      </section>
    </div>
  );
}

function Summary({
  label,
  value,
  hint,
  icon,
}: {
  label: string;
  value: string;
  hint: string;
  icon: ReactNode;
}) {
  return (
    <div className={styles.summaryCard}>
      <div className={styles.summaryTop}>
        <span className={styles.summaryIcon}>{icon}</span>
        <span>{label}</span>
      </div>
      <div className={styles.summaryValue}>{value}</div>
      <div className={styles.summaryHint}>{hint}</div>
    </div>
  );
}
