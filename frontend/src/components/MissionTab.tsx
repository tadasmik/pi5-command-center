import { useEffect, useState, type ReactNode } from "react";
import { Bar, BarChart, CartesianGrid, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";

import { getJson, postJson } from "../api";
import { formatChicago, formatNumber } from "../format";
import type { ActionRun, CronResponse, OpenClawStatus, RunsResponse, TokenResponse } from "../types";

type Props = { privacy: boolean; reloadKey: number };

const ACTIONS = [
  { id: "health-check", label: "Health check" },
  { id: "ssh-triage", label: "SSH triage" },
  { id: "perm-audit", label: "Perm audit" },
] as const;

function formatUptime(seconds: number | null): string {
  if (seconds === null) return "—";
  const hours = Math.floor(seconds / 3600);
  const minutes = Math.floor((seconds % 3600) / 60);
  if (hours <= 0) return `${minutes}m`;
  return `${hours}h ${minutes}m`;
}

function formatRss(kb: number | null): string {
  if (kb === null) return "—";
  return `${formatNumber(kb / 1024, 0)} MB`;
}

function scheduleLabel(job: CronResponse["jobs"][number]): string {
  if (job.schedule.expr) {
    return job.schedule.tz ? `${job.schedule.expr} ${job.schedule.tz}` : job.schedule.expr;
  }
  if (job.schedule.every_ms) return `every ${Math.round(job.schedule.every_ms / 60000)}m`;
  return job.schedule.kind || "—";
}

export function MissionTab({ privacy, reloadKey }: Props) {
  const [status, setStatus] = useState<OpenClawStatus | null>(null);
  const [crons, setCrons] = useState<CronResponse | null>(null);
  const [tokens, setTokens] = useState<TokenResponse | null>(null);
  const [runs, setRuns] = useState<ActionRun[]>([]);
  const [output, setOutput] = useState("");
  const [running, setRunning] = useState("");
  const [error, setError] = useState("");

  useEffect(() => {
    let cancelled = false;
    const redact = privacy ? "true" : "false";
    Promise.all([
      getJson<OpenClawStatus>("/api/v1/openclaw/status"),
      getJson<CronResponse>("/api/v1/openclaw/crons"),
      getJson<TokenResponse>("/api/v1/openclaw/tokens?days=7"),
      getJson<RunsResponse>(`/api/v1/openclaw/runs?redact=${redact}`),
    ])
      .then(([nextStatus, nextCrons, nextTokens, nextRuns]) => {
        if (cancelled) return;
        setStatus(nextStatus);
        setCrons(nextCrons);
        setTokens(nextTokens);
        setRuns(nextRuns.runs);
        setError("");
      })
      .catch(() => {
        if (!cancelled) setError("Mission Control API request failed");
      });
    return () => {
      cancelled = true;
    };
  }, [privacy, reloadKey, running]);

  async function runAction(actionId: string) {
    setRunning(actionId);
    setError("");
    try {
      const redact = privacy ? "true" : "false";
      const result = await postJson<ActionRun>(
        `/api/v1/openclaw/run/${actionId}?triggered_by=ui&redact=${redact}`,
        {},
      );
      setOutput(result.output_text || "(no output)");
    } catch {
      setError(`Could not run ${actionId}`);
    } finally {
      setRunning("");
    }
  }

  const tone = status?.status === "ALERT" ? "text-noc-alert border-noc-alert/50" : "text-noc-ok border-noc-ok/40";
  const workspaceSkills = (status?.skills ?? []).filter((skill) => skill.source !== "bundled");
  const bundled = (status?.skills ?? []).filter((skill) => skill.source === "bundled");
  const drift = (status?.permissions ?? []).filter((row) => row.status !== "ok");

  return (
    <div className="space-y-4">
      {error ? <p className="text-sm text-noc-alert">{error}</p> : null}
      <section className={`rounded-lg border bg-noc-card px-4 py-3 ${tone}`}>
        <div className="flex flex-wrap items-baseline justify-between gap-2">
          <h2 className="text-lg font-semibold tracking-wide">{status?.status ?? "UNKNOWN"}</h2>
          <p className="text-xs text-noc-muted">
            Gateway {status?.gateway.state ?? "—"} · source {status?.source ?? "—"}
          </p>
        </div>
        <p className="mt-1 text-sm text-noc-text/90">
          {status?.fim_ok === false ? "File integrity mismatch. " : "FIM baseline matches. "}
          {status?.permissions_ok === false ? "Permission drift detected." : "No 700/600 drift."}
        </p>
      </section>

      <section className="grid gap-3 sm:grid-cols-2 xl:grid-cols-4">
        <Metric label="PID" value={status?.gateway.pid?.toString() ?? "—"} hint="openclaw-gateway" />
        <Metric label="RSS" value={formatRss(status?.gateway.rss_kb ?? null)} hint="VmRSS" />
        <Metric label="Uptime" value={formatUptime(status?.gateway.uptime_seconds ?? null)} hint="process start" />
        <Metric label="Restarts" value={status?.gateway.restarts?.toString() ?? "—"} hint="systemd NRestarts" />
      </section>

      <section className="grid gap-4 lg:grid-cols-2">
        <Panel title="Agents">
          <ul className="space-y-2">
            {(status?.agents ?? []).map((agent) => (
              <li key={agent.id} className="rounded border border-noc-line px-3 py-2">
                <div className="text-sm font-semibold">{agent.name}</div>
                <div className="text-xs text-noc-muted">{agent.workspace || "workspace unknown"}</div>
              </li>
            ))}
          </ul>
        </Panel>
        <Panel title="Skills">
          <ul className="space-y-1 text-sm">
            {workspaceSkills.map((skill) => (
              <li key={`${skill.source}-${skill.agent_id}-${skill.name}`}>
                <span className="text-noc-accent">{skill.name}</span>
                <span className="ml-2 text-xs uppercase text-noc-muted">
                  {skill.source}
                  {skill.agent_id ? ` · ${skill.agent_id}` : ""}
                </span>
              </li>
            ))}
          </ul>
          <p className="mt-3 text-xs text-noc-muted">Bundled ({bundled.length})</p>
          <p className="mt-1 text-xs leading-5 text-noc-muted">{bundled.map((skill) => skill.name).join(" · ") || "—"}</p>
        </Panel>
      </section>

      <section className="grid gap-4 lg:grid-cols-2">
        <Panel title="File integrity">
          <ul className="space-y-2">
            {(status?.fim ?? []).map((row) => (
              <li key={row.name} className="rounded border border-noc-line px-3 py-2">
                <div className="flex items-baseline justify-between gap-2">
                  <span className="text-sm font-semibold">{row.name}</span>
                  <span className={row.status === "ok" ? "text-xs text-noc-ok" : "text-xs text-noc-alert"}>{row.status}</span>
                </div>
                <p className="mt-1 break-all font-mono text-[11px] text-noc-muted">{row.sha256 || "no hash"}</p>
                <p className="text-[11px] text-noc-muted">mode {row.mode || "—"} expected {row.expected_mode}</p>
              </li>
            ))}
          </ul>
        </Panel>
        <Panel title="Permission drift">
          {drift.length === 0 ? (
            <p className="text-sm text-noc-muted">Checked paths match 700 for directories/scripts and 600 for secrets and databases.</p>
          ) : (
            <ul className="space-y-2">
              {drift.map((row) => (
                <li key={row.path} className="rounded border border-noc-alert/40 px-3 py-2 text-sm">
                  <div className="text-noc-alert">{row.status}</div>
                  <div className="break-all text-xs text-noc-muted">
                    {row.path} · mode {row.mode || "—"} expected {row.expected_mode}
                  </div>
                </li>
              ))}
            </ul>
          )}
        </Panel>
      </section>

      <Panel title="Automations">
        {crons?.error ? <p className="text-sm text-noc-warn">{crons.error}</p> : null}
        <div className="overflow-auto">
          <table className="w-full text-left text-sm">
            <thead className="text-[11px] uppercase tracking-wider text-noc-muted">
              <tr>
                <th className="py-1 pr-2 font-medium">Name</th>
                <th className="py-1 pr-2 font-medium">Agent</th>
                <th className="py-1 pr-2 font-medium">Schedule</th>
                <th className="py-1 font-medium">Last</th>
              </tr>
            </thead>
            <tbody>
              {(crons?.jobs ?? []).map((job) => (
                <tr key={job.id} className="border-t border-noc-line/70">
                  <td className="py-2 pr-2">
                    {job.name}
                    <div className="text-[11px] text-noc-muted">{job.enabled ? "enabled" : "disabled"}</div>
                  </td>
                  <td className="py-2 pr-2 text-noc-muted">{job.agent_id || "—"}</td>
                  <td className="py-2 pr-2 font-mono text-xs">{scheduleLabel(job)}</td>
                  <td className="py-2 text-xs">
                    <div className={job.last_status === "ok" ? "text-noc-ok" : "text-noc-warn"}>{job.last_status || "—"}</div>
                    <div className="text-noc-muted">{formatChicago(job.last_run_utc)}</div>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </Panel>

      <Panel title="Token use · 7 days">
        <p className="text-xs text-noc-muted">
          {formatNumber(tokens?.totals.total_tokens ?? null, 0)} tokens · $
          {formatNumber(tokens?.totals.total_cost ?? null, 4)} · in {formatNumber(tokens?.totals.input ?? null, 0)} · out{" "}
          {formatNumber(tokens?.totals.output ?? null, 0)}
        </p>
        <div className="mt-3 h-48">
          <ResponsiveContainer width="100%" height="100%">
            <BarChart data={tokens?.by_day ?? []} margin={{ top: 8, right: 8, left: 0, bottom: 0 }}>
              <CartesianGrid stroke="#243044" strokeDasharray="3 3" />
              <XAxis dataKey="day" stroke="#8ea0b8" tick={{ fontSize: 10 }} />
              <YAxis stroke="#8ea0b8" tick={{ fontSize: 10 }} width={48} />
              <Tooltip contentStyle={{ background: "#121826", border: "1px solid #243044", fontSize: 12 }} />
              <Bar dataKey="total_tokens" fill="#5eead4" />
            </BarChart>
          </ResponsiveContainer>
        </div>
        <ul className="mt-2 space-y-1 text-xs text-noc-muted">
          {(tokens?.by_model ?? []).map((row) => (
            <li key={`${row.provider}/${row.model}`}>
              {row.provider}/{row.model} · {row.calls} calls · {row.total_tokens.toLocaleString()} tokens
            </li>
          ))}
        </ul>
      </Panel>

      <section className="grid gap-4 lg:grid-cols-2">
        <Panel title="Allowlisted actions">
          <div className="flex flex-wrap gap-2">
            {ACTIONS.map((action) => (
              <button
                key={action.id}
                type="button"
                disabled={running !== ""}
                onClick={() => runAction(action.id)}
                className="rounded border border-noc-line px-3 py-1.5 text-sm text-noc-text disabled:opacity-60"
              >
                {running === action.id ? "Running…" : action.label}
              </button>
            ))}
          </div>
          <pre className="mt-3 max-h-64 overflow-auto whitespace-pre-wrap rounded border border-noc-line bg-noc-bg p-3 text-xs text-noc-text">
            {output || "Output from health-check, ssh-triage, or perm-audit appears here."}
          </pre>
        </Panel>
        <Panel title="Run history">
          <ul className="max-h-80 space-y-2 overflow-auto">
            {runs.length === 0 ? <li className="text-sm text-noc-muted">No action runs yet.</li> : null}
            {runs.map((run) => (
              <li key={`${run.ts_utc}-${run.action_id}-${run.id ?? ""}`} className="rounded border border-noc-line px-3 py-2">
                <div className="flex items-baseline justify-between gap-2">
                  <span className="text-sm font-semibold">{run.action_id}</span>
                  <span className="text-[11px] text-noc-muted">{formatChicago(run.ts_utc)} CT</span>
                </div>
                <p className="text-xs text-noc-muted">
                  {run.triggered_by} · exit {run.exit_code ?? "—"} · {run.duration_ms ?? "—"} ms
                </p>
              </li>
            ))}
          </ul>
        </Panel>
      </section>
    </div>
  );
}

function Metric({ label, value, hint }: { label: string; value: string; hint: string }) {
  return (
    <article className="rounded-lg border border-noc-line bg-noc-card px-4 py-3">
      <div className="text-[11px] uppercase tracking-[0.14em] text-noc-muted">{label}</div>
      <div className="mt-1 font-mono text-xl tabular-nums">{value}</div>
      <div className="mt-1 text-xs text-noc-muted">{hint}</div>
    </article>
  );
}

function Panel({ title, children }: { title: string; children: ReactNode }) {
  return (
    <section className="rounded-lg border border-noc-line bg-noc-card p-4">
      <h3 className="mb-3 text-sm font-semibold uppercase tracking-[0.14em] text-noc-muted">{title}</h3>
      {children}
    </section>
  );
}
