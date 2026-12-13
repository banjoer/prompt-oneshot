import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Clock, Flask, Play, Plugs, PlugsConnected } from "@phosphor-icons/react";
import { api, describeError } from "../../lib/data/client";
import type { CommandView, LabStateResponse } from "../../lib/data/contracts";
import { clockOffsetLabel, fmtDateTime, pretty } from "../../lib/data/models";
import { keys } from "../../lib/query/keys";
import { CommandWatcher } from "../../components/CommandWatcher";
import { Empty, ErrorBox, Loading } from "../../components/PageState";
import styles from "./Lab.module.css";

export function LabPage() {
  const queryClient = useQueryClient();
  const [commandId, setCommandId] = useState<string | null>(null);
  const [actionError, setActionError] = useState<unknown>(null);
  const [port, setPort] = useState("20010");
  const [sshUser, setSshUser] = useState("pedro");
  const [sessionId, setSessionId] = useState("sess-lab");
  const [sourceIp, setSourceIp] = useState("192.168.1.40");
  const [pid, setPid] = useState("9001");

  const lab = useQuery({
    queryKey: keys.lab,
    queryFn: () => api.get<LabStateResponse>("/lab/state"),
    refetchInterval: 15_000,
  });

  const run = useMutation({
    mutationFn: (fn: () => Promise<{ commandId: string }>) => fn(),
    onSuccess: (result) => {
      setActionError(null);
      setCommandId(result.commandId);
    },
    onError: (error) => setActionError(error),
  });

  function settled(command: CommandView) {
    if (command.status === "applied") {
      queryClient.invalidateQueries({ queryKey: keys.lab });
      queryClient.invalidateQueries({ queryKey: ["devices"] });
      queryClient.invalidateQueries({ queryKey: ["device"] });
      queryClient.invalidateQueries({ queryKey: ["forwards"] });
      queryClient.invalidateQueries({ queryKey: keys.collectors });
      queryClient.invalidateQueries({ queryKey: ["audit"] });
      queryClient.invalidateQueries({ queryKey: keys.status });
    }
  }

  function advance(seconds: number | null) {
    run.mutate(() =>
      api.post<{ commandId: string }>("/lab/clock", seconds === null ? { reset: true } : { advanceSeconds: seconds })
    );
  }

  function listener(action: "attach" | "detach") {
    const payload: Record<string, unknown> = {
      action,
      bindAddr: "127.0.0.1",
      port: Number(port),
    };
    if (action === "attach") {
      payload.sshUser = sshUser;
      payload.sessionId = sessionId;
      payload.sourceIp = sourceIp;
      payload.pid = Number(pid) || null;
    }
    run.mutate(() => api.post<{ commandId: string }>("/lab/listener", payload));
  }

  const state = lab.data;
  const busy = run.isPending;

  return (
    <div className="pageStack">
      <div className={styles.pageHead}>
        <div>
          <h1>
            <Flask size={20} aria-hidden="true" /> Lab mode
          </h1>
          <p className="muted">
            Canned observations arrive through the same ingest, identity, presence and forward read-back
            paths as production. Nothing here bypasses them.
          </p>
        </div>
        <span className="chip">demo clock {state ? clockOffsetLabel(state.clockOffsetSeconds) : "—"}</span>
      </div>

      <div className={styles.grid}>
        <section className={`card ${styles.panel}`}>
          <h2>Collectors</h2>
          <p className="small muted">Run a canned home scan or the MacBook agent heartbeat.</p>
          <div className={styles.buttonRow}>
            <button
              type="button"
              className="btn btnPrimary"
              onClick={() => run.mutate(() => api.post<{ commandId: string }>("/lab/scan"))}
              disabled={busy}
            >
              <Play size={14} aria-hidden="true" /> Run home scan
            </button>
            <button
              type="button"
              className="btn"
              onClick={() => run.mutate(() => api.post<{ commandId: string }>("/lab/agent"))}
              disabled={busy}
            >
              <Play size={14} aria-hidden="true" /> Agent heartbeat
            </button>
          </div>
        </section>

        <section className={`card ${styles.panel}`}>
          <h2>
            <Clock size={16} aria-hidden="true" /> Demo clock
          </h2>
          <p className="small muted">
            Offset applied to every computed time. Advancing 10 minutes flips stale devices offline and
            makes the home-collector banner appear until the next scan.
          </p>
          <div className={styles.buttonRow}>
            <button type="button" className="btn" onClick={() => advance(600)} disabled={busy}>
              +10 minutes
            </button>
            <button type="button" className="btn" onClick={() => advance(3600)} disabled={busy}>
              +1 hour
            </button>
            <button type="button" className="btn" onClick={() => advance(null)} disabled={busy}>
              Reset clock
            </button>
          </div>
        </section>
      </div>

      <div className={styles.grid}>
        <section className={`card ${styles.panel}`}>
          <h2>
            <Plugs size={16} aria-hidden="true" /> Listener attach / detach
          </h2>
          <div className={styles.formGrid}>
            <div className="field">
              <label className="label" htmlFor="lab-port">
                Port
              </label>
              <input
                id="lab-port"
                className="input mono"
                inputMode="numeric"
                value={port}
                onChange={(event) => setPort(event.target.value)}
              />
            </div>
            <div className="field">
              <label className="label" htmlFor="lab-user">
                SSH user
              </label>
              <input id="lab-user" className="input" value={sshUser} onChange={(event) => setSshUser(event.target.value)} />
            </div>
            <div className="field">
              <label className="label" htmlFor="lab-session">
                Session id
              </label>
              <input
                id="lab-session"
                className="input mono"
                value={sessionId}
                onChange={(event) => setSessionId(event.target.value)}
              />
            </div>
            <div className="field">
              <label className="label" htmlFor="lab-source">
                Source IP
              </label>
              <input
                id="lab-source"
                className="input mono"
                value={sourceIp}
                onChange={(event) => setSourceIp(event.target.value)}
              />
            </div>
            <div className="field">
              <label className="label" htmlFor="lab-pid">
                PID
              </label>
              <input
                id="lab-pid"
                className="input mono"
                inputMode="numeric"
                value={pid}
                onChange={(event) => setPid(event.target.value)}
              />
            </div>
          </div>
          <div className={styles.buttonRow}>
            <button type="button" className="btn btnPrimary" onClick={() => listener("attach")} disabled={busy}>
              <PlugsConnected size={14} aria-hidden="true" /> Attach listener
            </button>
            <button type="button" className="btn btnDanger" onClick={() => listener("detach")} disabled={busy}>
              Detach listener
            </button>
          </div>
          <p className="small muted">
            Attaching or detaching re-verifies every declaration on that port. It never edits forward
            status directly.
          </p>
        </section>

        <section className={`card ${styles.panel}`}>
          <div className="row" style={{ justifyContent: "space-between" }}>
            <h2>Last command</h2>
            {commandId ? <span className="chip mono">{commandId.slice(-6)}</span> : null}
          </div>
          <CommandWatcher commandId={commandId} onSettled={settled} label="Command:" />
          {!commandId && !state?.lastCommand ? (
            <p className="small muted">No commands have been enqueued yet.</p>
          ) : null}
          {state?.lastCommand ? <CommandSummary command={state.lastCommand} /> : null}
          {actionError ? <ErrorBox error={actionError} /> : null}
        </section>
      </div>

      {lab.isLoading ? (
        <Loading label="Loading lab state…" />
      ) : lab.isError ? (
        <ErrorBox error={lab.error} onRetry={() => lab.refetch()} />
      ) : !state ? (
        <Empty title="Lab state unavailable" />
      ) : (
        <div className={styles.grid}>
          <section className={`card ${styles.panel}`}>
            <h2>Counts</h2>
            <div className={styles.countGrid}>
              {[
                ["devices", state.counts.devices],
                ["online", state.counts.online],
                ["offline", state.counts.offline],
                ["unknown", state.counts.unknown],
                ["forwards", state.counts.forwards],
                ["active forwards", state.counts.activeForwards],
                ["listeners", state.counts.listeners],
                ["collectors", state.counts.collectors],
                ["needs review", state.counts.needsReview],
                ["events", state.counts.events],
              ].map(([label, value]) => (
                <div key={String(label)} className={styles.countItem}>
                  <span className={styles.countValue}>{value}</span>
                  <span className="small muted">{label}</span>
                </div>
              ))}
            </div>
          </section>

          <section className={`card ${styles.panel}`}>
            <h2>Queue depths</h2>
            <div className="tableWrap">
              <table className="table">
                <thead>
                  <tr>
                    <th>Queue</th>
                    <th>Ready</th>
                    <th>Leased</th>
                    <th>Dead</th>
                    <th>Acked</th>
                  </tr>
                </thead>
                <tbody>
                  {state.queues.map((queue) => (
                    <tr key={queue.name}>
                      <td className="mono small">{queue.name}</td>
                      <td>{queue.ready}</td>
                      <td>{queue.leased}</td>
                      <td className={queue.dead ? "badge badgeDanger" : ""}>{queue.dead}</td>
                      <td>{queue.acked}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
            <p className="small muted">
              Dead letters move one hop to <span className="mono">atlas.dlq</span> after max attempts.
            </p>
          </section>
        </div>
      )}
    </div>
  );
}

function CommandSummary({ command }: { command: CommandView }) {
  return (
    <div className={styles.commandCard}>
      <div className="row">
        <span
          className={
            command.status === "applied"
              ? "badge badgeOnline"
              : command.status === "failed"
                ? "badge badgeDanger"
                : "badge badgeAccent"
          }
        >
          {command.status}
        </span>
        <span className="mono small">{command.kind}</span>
      </div>
      <div className="small muted">
        {fmtDateTime(command.createdAt)} · {command.endpoint}
      </div>
      {command.problem ? <div className="errorBox">{command.problem.detail ?? "Command failed."}</div> : null}
      {command.result ? (
        <details>
          <summary className="small muted">Result JSON</summary>
          <pre className={styles.pre}>{pretty(command.result)}</pre>
        </details>
      ) : null}
    </div>
  );
}
