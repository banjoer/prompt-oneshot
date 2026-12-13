import { useState, type FormEvent } from "react";
import { useQuery } from "@tanstack/react-query";
import { Flask, Play, Timer, Warning } from "@phosphor-icons/react";

import { api } from "../../lib/data/client";
import { relativeTime } from "../../lib/data/models";
import { keys } from "../../lib/query/keys";
import { useClockOffset } from "../../lib/query/hooks";
import { useCommands } from "../../lib/query/commands";
import styles from "./LabPage.module.css";

function formatOffset(seconds: number): string {
  if (seconds === 0) return "0s (real time)";
  const sign = seconds > 0 ? "+" : "−";
  const abs = Math.abs(seconds);
  if (abs % 3600 === 0) return `${sign}${abs / 3600}h (${abs}s)`;
  if (abs % 60 === 0) return `${sign}${abs / 60}m (${abs}s)`;
  return `${sign}${abs}s`;
}

export function LabPage() {
  const { runCommand } = useCommands();
  const offset = useClockOffset();
  const query = useQuery({
    queryKey: keys.lab,
    queryFn: api.labState,
    refetchInterval: 5_000,
  });
  const [busy, setBusy] = useState<string | null>(null);
  const [notice, setNotice] = useState<{ tone: "ok" | "warn"; text: string } | null>(null);

  const [action, setAction] = useState<"attach" | "detach">("attach");
  const [port, setPort] = useState("20010");
  const [sshUser, setSshUser] = useState("pedro");
  const [sessionId, setSessionId] = useState("sess-lab");
  const [sourceIp, setSourceIp] = useState("192.168.1.40");
  const [pid, setPid] = useState("9001");

  const perform = async (label: string, enqueue: () => Promise<{ commandId: string }>) => {
    setBusy(label);
    setNotice(null);
    try {
      const response = await enqueue();
      const command = await runCommand(response.commandId, label);
      if (command.status === "applied") {
        setNotice({ tone: "ok", text: `${label} applied.` });
      } else {
        setNotice({
          tone: "warn",
          text: command.problem?.detail || `${label} failed.`,
        });
      }
      await query.refetch();
    } catch (exc) {
      setNotice({ tone: "warn", text: exc instanceof Error ? exc.message : "Action failed." });
    } finally {
      setBusy(null);
    }
  };

  const submitListener = async (event: FormEvent) => {
    event.preventDefault();
    const portNumber = Number(port);
    if (!Number.isInteger(portNumber) || portNumber < 1 || portNumber > 65535) {
      setNotice({ tone: "warn", text: "Port must be between 1 and 65535." });
      return;
    }
    const body: Record<string, unknown> = {
      action,
      bindAddr: "127.0.0.1",
      port: portNumber,
    };
    if (action === "attach") {
      body.sshUser = sshUser;
      body.sessionId = sessionId || undefined;
      body.sourceIp = sourceIp || undefined;
      body.pid = pid ? Number(pid) : undefined;
    }
    await perform(
      action === "attach" ? `Attach listener ${portNumber}` : `Detach listener ${portNumber}`,
      () => api.labListener(body),
    );
  };

  const state = query.data;
  const queues = Object.entries(state?.queues ?? {});

  return (
    <div className="page">
      <header className="page-head">
        <div>
          <h1>Lab</h1>
          <p>
            The deterministic adapter: canned scans, agent heartbeats, listener attach/detach and
            the demo clock. Every action goes through the same broker, identity, presence and
            read-back logic as production observations.
          </p>
        </div>
      </header>

      {notice ? (
        <div className={`banner ${notice.tone === "warn" ? "" : styles.okBanner}`} role="status">
          <Warning size={17} aria-hidden="true" />
          <span>{notice.text}</span>
        </div>
      ) : null}

      {query.isLoading ? (
        <div className="loading">Loading lab state…</div>
      ) : query.isError ? (
        <div className="error-state" role="alert">
          <p>{(query.error as Error).message}</p>
          <button type="button" className="btn" onClick={() => void query.refetch()}>
            Try again
          </button>
        </div>
      ) : state ? (
        <>
          <section className="stat-grid">
            <div className="stat">
              <div className="stat-label">Clock offset</div>
              <div className="stat-value" style={{ fontSize: 18 }}>
                {formatOffset(state.clockOffsetSeconds)}
              </div>
            </div>
            <div className="stat">
              <div className="stat-label">Devices</div>
              <div className="stat-value">{state.counts.devices}</div>
            </div>
            <div className="stat">
              <div className="stat-label">Active forwards</div>
              <div className="stat-value">{state.counts.activeForwards}</div>
            </div>
            <div className="stat">
              <div className="stat-label">Events</div>
              <div className="stat-value">{state.counts.events}</div>
            </div>
          </section>

          <div className={styles.twoCol}>
            <section className="card card-pad">
              <div className="section-head">
                <h2>
                  <Play size={17} aria-hidden="true" /> Observations
                </h2>
              </div>
              <p className="muted small">
                The home scan creates the Acme Displays unknown device and the new Shelly on first
                run; repeating it refreshes sightings without duplicating devices. The agent
                heartbeat is mapped to <span className="mono">dev-macbook</span> by its token.
              </p>
              <div className={styles.buttonRow}>
                <button
                  type="button"
                  className="btn btn-primary"
                  disabled={Boolean(busy)}
                  onClick={() => void perform("Run home scan", api.labScan)}
                >
                  {busy === "Run home scan" ? "Scanning…" : "Run home scan"}
                </button>
                <button
                  type="button"
                  className="btn"
                  disabled={Boolean(busy)}
                  onClick={() => void perform("Run agent heartbeat", api.labAgent)}
                >
                  {busy === "Run agent heartbeat" ? "Sending…" : "Run agent heartbeat"}
                </button>
              </div>
            </section>

            <section className="card card-pad">
              <div className="section-head">
                <h2>
                  <Timer size={17} aria-hidden="true" /> Demo clock
                </h2>
              </div>
              <p className="muted small">
                Advancing the clock runs the presence engine. Stale devices flip offline, exactly
                one event is written per transition, and the home collector banner appears.
              </p>
              <div className={styles.buttonRow}>
                <button
                  type="button"
                  className="btn"
                  disabled={Boolean(busy)}
                  onClick={() => void perform("Advance clock 10m", () => api.labClock({ advanceSeconds: 600 }))}
                >
                  +10 minutes
                </button>
                <button
                  type="button"
                  className="btn"
                  disabled={Boolean(busy)}
                  onClick={() => void perform("Advance clock 1h", () => api.labClock({ advanceSeconds: 3600 }))}
                >
                  +1 hour
                </button>
                <button
                  type="button"
                  className="btn"
                  disabled={Boolean(busy)}
                  onClick={() => void perform("Reset clock", () => api.labClock({ reset: true }))}
                >
                  Reset clock
                </button>
              </div>
            </section>
          </div>

          <div className={styles.twoCol}>
            <section className="card card-pad">
              <div className="section-head">
                <h2>Listener</h2>
              </div>
              <form className="form-grid" onSubmit={submitListener}>
                <div className="field">
                  <label htmlFor="lab-action">Action</label>
                  <select
                    id="lab-action"
                    className="select"
                    value={action}
                    onChange={(event) => setAction(event.target.value as "attach" | "detach")}
                  >
                    <option value="attach">attach</option>
                    <option value="detach">detach</option>
                  </select>
                </div>
                <div className="field">
                  <label htmlFor="lab-port">Port</label>
                  <input
                    id="lab-port"
                    className="input mono"
                    inputMode="numeric"
                    value={port}
                    onChange={(event) => setPort(event.target.value)}
                  />
                </div>
                <div className="field">
                  <label htmlFor="lab-user">SSH user</label>
                  <input
                    id="lab-user"
                    className="input"
                    value={sshUser}
                    onChange={(event) => setSshUser(event.target.value)}
                    disabled={action === "detach"}
                  />
                </div>
                <div className="field">
                  <label htmlFor="lab-session">Session id</label>
                  <input
                    id="lab-session"
                    className="input mono"
                    value={sessionId}
                    onChange={(event) => setSessionId(event.target.value)}
                    disabled={action === "detach"}
                  />
                </div>
                <div className="field">
                  <label htmlFor="lab-source">Source IP</label>
                  <input
                    id="lab-source"
                    className="input mono"
                    value={sourceIp}
                    onChange={(event) => setSourceIp(event.target.value)}
                    disabled={action === "detach"}
                  />
                </div>
                <div className="field">
                  <label htmlFor="lab-pid">PID</label>
                  <input
                    id="lab-pid"
                    className="input mono"
                    value={pid}
                    onChange={(event) => setPid(event.target.value)}
                    disabled={action === "detach"}
                  />
                </div>
                <div className="span-2">
                  <button type="submit" className="btn btn-primary" disabled={Boolean(busy)}>
                    {busy === "Attach listener" || busy?.startsWith("Attach") || busy?.startsWith("Detach")
                      ? "Applying…"
                      : action === "attach"
                        ? "Attach listener"
                        : "Detach listener"}
                  </button>
                </div>
              </form>
            </section>

            <section className="card card-pad">
              <div className="section-head">
                <h2>Queues</h2>
                <span className="muted small">ready / leased / dead</span>
              </div>
              {queues.length === 0 ? (
                <div className="empty">No queues reported.</div>
              ) : (
                <div className="table-wrap">
                  <table>
                    <thead>
                      <tr>
                        <th scope="col">Queue</th>
                        <th scope="col" style={{ textAlign: "right" }}>
                          Ready
                        </th>
                        <th scope="col" style={{ textAlign: "right" }}>
                          Leased
                        </th>
                        <th scope="col" style={{ textAlign: "right" }}>
                          Dead
                        </th>
                      </tr>
                    </thead>
                    <tbody>
                      {queues.map(([name, depth]) => (
                        <tr key={name}>
                          <td className="mono">{name}</td>
                          <td style={{ textAlign: "right" }}>{depth.ready}</td>
                          <td style={{ textAlign: "right" }}>{depth.leased}</td>
                          <td style={{ textAlign: "right" }}>{depth.dead}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              )}
            </section>
          </div>

          <section className="card card-pad">
            <div className="section-head">
              <h2>
                <Flask size={17} aria-hidden="true" /> Last command
              </h2>
              <span className="muted small">Seeded devices: {state.seededDevices}</span>
            </div>
            {state.lastCommand ? (
              <div className={styles.lastCommand}>
                <div>
                  <div className="kv-label">Command</div>
                  <div className="mono small">{state.lastCommand.id}</div>
                </div>
                <div>
                  <div className="kv-label">Kind</div>
                  <div>{state.lastCommand.kind ?? "—"}</div>
                </div>
                <div>
                  <div className="kv-label">Status</div>
                  <div>
                    <span
                      className={`chip ${
                        state.lastCommand.status === "applied"
                          ? "chip-online"
                          : state.lastCommand.status === "failed"
                            ? "chip-danger"
                            : "chip-warn"
                      }`}
                    >
                      {state.lastCommand.status}
                    </span>
                  </div>
                </div>
                <div>
                  <div className="kv-label">Updated</div>
                  <div className="small">{relativeTime(state.lastCommand.updatedAt, offset)}</div>
                </div>
                <div className={styles.result}>
                  <div className="kv-label">Result</div>
                  <pre className="mono small" style={{ margin: 0, whiteSpace: "pre-wrap" }}>
                    {JSON.stringify(state.lastCommand.result ?? state.lastCommand.problem ?? null, null, 2)}
                  </pre>
                </div>
              </div>
            ) : (
              <div className="empty">No commands yet — run an observation above.</div>
            )}
          </section>
        </>
      ) : null}
    </div>
  );
}
