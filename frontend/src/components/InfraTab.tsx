import { useEffect, useMemo, useState } from "react";
import {
  CartesianGrid,
  Line,
  LineChart,
  ReferenceLine,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";

import { getJson } from "../api";
import { REASON_LABELS, formatChicago, formatNumber } from "../format";
import type {
  ServicesResponse,
  SshResponse,
  Summary,
  TailscaleResponse,
  TelemetryPoint,
  TelemetryResponse,
} from "../types";

type Props = {
  privacy: boolean;
  reloadKey: number;
};

type RangeKey = "24h" | "7d" | "30d";
type SshFilter = "all" | "invalid_user" | "failed_password" | "accepted_publickey" | "accepted_password";

const RANGES: RangeKey[] = ["24h", "7d", "30d"];
const SSH_FILTERS: { id: SshFilter; label: string }[] = [
  { id: "all", label: "All" },
  { id: "invalid_user", label: "Invalid user" },
  { id: "failed_password", label: "Failed" },
  { id: "accepted_publickey", label: "ed25519 / pubkey" },
  { id: "accepted_password", label: "Password" },
];

const EVENT_TONE: Record<string, string> = {
  invalid_user: "text-noc-alert",
  failed_password: "text-noc-warn",
  accepted_publickey: "text-noc-ok",
  accepted_password: "text-noc-accent",
};

function chartRows(points: TelemetryPoint[]) {
  return points.map((point) => ({
    ...point,
    label: formatChicago(point.ts_utc),
  }));
}

export function InfraTab({ privacy, reloadKey }: Props) {
  const [range, setRange] = useState<RangeKey>("24h");
  const [sshType, setSshType] = useState<SshFilter>("all");
  const [summary, setSummary] = useState<Summary | null>(null);
  const [telemetry, setTelemetry] = useState<TelemetryResponse | null>(null);
  const [ssh, setSsh] = useState<SshResponse | null>(null);
  const [peers, setPeers] = useState<TailscaleResponse | null>(null);
  const [services, setServices] = useState<ServicesResponse | null>(null);
  const [error, setError] = useState("");

  useEffect(() => {
    let cancelled = false;
    const redact = privacy ? "true" : "false";
    Promise.all([
      getJson<Summary>("/api/v1/infra/summary"),
      getJson<TelemetryResponse>(`/api/v1/infra/telemetry?range=${range}`),
      getJson<SshResponse>(`/api/v1/infra/ssh-events?hours=24&type=${sshType}&redact=${redact}`),
      getJson<TailscaleResponse>(`/api/v1/infra/tailscale?redact=${redact}`),
      getJson<ServicesResponse>("/api/v1/infra/services"),
    ])
      .then(([nextSummary, nextTelemetry, nextSsh, nextPeers, nextServices]) => {
        if (cancelled) return;
        setSummary(nextSummary);
        setTelemetry(nextTelemetry);
        setSsh(nextSsh);
        setPeers(nextPeers);
        setServices(nextServices);
        setError("");
      })
      .catch(() => {
        if (!cancelled) setError("Infra API request failed");
      });
    return () => {
      cancelled = true;
    };
  }, [privacy, range, sshType, reloadKey]);

  const rows = useMemo(() => chartRows(telemetry?.points ?? []), [telemetry]);
  const kpis = summary?.kpis;
  const status = summary?.status ?? "UNKNOWN";
  const statusClass =
    status === "ALERT" ? "text-noc-alert border-noc-alert/50" : status === "OK" ? "text-noc-ok border-noc-ok/40" : "text-noc-warn border-noc-warn/40";

  return (
    <div className="space-y-4">
      {error ? <p className="text-sm text-noc-alert">{error}</p> : null}
      <section className={`rounded-lg border bg-noc-card px-4 py-3 ${statusClass}`}>
        <div className="flex flex-wrap items-baseline justify-between gap-2">
          <h2 className="text-lg font-semibold tracking-wide">{status}</h2>
          <p className="text-xs text-noc-muted">
            Sample {formatChicago(kpis?.ts_utc)} CT · thresholds disk ≥ {summary?.thresholds.disk_used_pct ?? 80}% · temp ≥{" "}
            {summary?.thresholds.cpu_temp_c ?? 75}°C
          </p>
        </div>
        <p className="mt-1 text-sm text-noc-text/90">
          {summary?.reasons.length
            ? summary.reasons.map((reason) => REASON_LABELS[reason] ?? reason).join(" · ")
            : status === "UNKNOWN"
              ? "No telemetry yet. The collector runs every 5 minutes."
              : "Disk, temperature, failed units, and gateway are inside limits."}
        </p>
      </section>

      <section className="grid gap-3 sm:grid-cols-2 xl:grid-cols-3">
        <Kpi label="CPU temp" value={`${formatNumber(kpis?.cpu_temp_c)}°C`} hint="Alert at 75°C" hot={(kpis?.cpu_temp_c ?? 0) >= 75} />
        <Kpi
          label="Load 1 / 5 / 15"
          value={`${formatNumber(kpis?.load_1m, 2)}  ${formatNumber(kpis?.load_5m, 2)}  ${formatNumber(kpis?.load_15m, 2)}`}
          hint="Host load averages"
        />
        <Kpi
          label="Memory"
          value={kpis ? `${formatNumber(kpis.ram_used_pct, 0)}%` : "—"}
          hint={kpis ? `${kpis.ram_used_mb ?? "—"} / ${kpis.ram_total_mb ?? "—"} MB` : "Waiting for sample"}
        />
        <Kpi
          label="Disk used"
          value={`${formatNumber(kpis?.disk_used_pct)}%`}
          hint={kpis ? `${formatNumber(kpis.disk_free_gb)} GB free` : "Alert at 80%"}
          hot={(kpis?.disk_used_pct ?? 0) >= 80}
        />
        <Kpi
          label="Failed units"
          value={kpis ? String(kpis.failed_sys_units + kpis.failed_usr_units) : "—"}
          hint={kpis ? `system ${kpis.failed_sys_units} · user ${kpis.failed_usr_units}` : "systemd --failed"}
          hot={kpis ? kpis.failed_sys_units + kpis.failed_usr_units > 0 : false}
        />
        <Kpi
          label="Gateway"
          value={kpis?.gateway_active == null ? "—" : kpis.gateway_active ? "active" : "inactive"}
          hint="openclaw-gateway"
          hot={kpis?.gateway_active === false}
        />
      </section>

      <section className="rounded-lg border border-noc-line bg-noc-card p-4">
        <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
          <h3 className="text-sm font-semibold uppercase tracking-[0.14em] text-noc-muted">Telemetry</h3>
          <div className="flex gap-1">
            {RANGES.map((item) => (
              <button
                key={item}
                type="button"
                onClick={() => setRange(item)}
                className={`rounded px-2.5 py-1 text-xs ${range === item ? "bg-noc-bg text-noc-accent" : "text-noc-muted"}`}
              >
                {item}
              </button>
            ))}
          </div>
        </div>
        {rows.length === 0 ? (
          <p className="text-sm text-noc-muted">No samples in this window.</p>
        ) : (
          <div className="grid gap-4 xl:grid-cols-3">
            <ChartCard title="CPU °C" data={rows} lines={[{ key: "cpu_temp_c", color: "#f5b942" }]} reference={75} />
            <ChartCard
              title="Load"
              data={rows}
              lines={[
                { key: "load_1m", color: "#5eead4" },
                { key: "load_5m", color: "#93c5fd" },
                { key: "load_15m", color: "#c4b5fd" },
              ]}
            />
            <ChartCard title="Disk %" data={rows} lines={[{ key: "disk_used_pct", color: "#7dd3fc" }]} reference={80} />
          </div>
        )}
        <p className="mt-2 text-[11px] text-noc-muted">
          {telemetry?.point_count ?? 0} points{telemetry?.downsampled ? " · downsampled" : ""} · times shown in America/Chicago
        </p>
      </section>

      <section className="grid gap-4 lg:grid-cols-2">
        <div className="rounded-lg border border-noc-line bg-noc-card p-4">
          <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
            <h3 className="text-sm font-semibold uppercase tracking-[0.14em] text-noc-muted">SSH auth · 24h</h3>
            <div className="flex flex-wrap gap-1">
              {SSH_FILTERS.map((item) => (
                <button
                  key={item.id}
                  type="button"
                  onClick={() => setSshType(item.id)}
                  className={`rounded px-2 py-1 text-[11px] ${sshType === item.id ? "bg-noc-bg text-noc-accent" : "text-noc-muted"}`}
                >
                  {item.label}
                </button>
              ))}
            </div>
          </div>
          <ul className="max-h-80 space-y-2 overflow-auto pr-1">
            {(ssh?.events ?? []).length === 0 ? <li className="text-sm text-noc-muted">No matching auth events.</li> : null}
            {(ssh?.events ?? []).map((event, index) => (
              <li key={`${event.ts_utc}-${index}`} className="rounded border border-noc-line/80 px-3 py-2">
                <div className="flex flex-wrap items-baseline justify-between gap-2">
                  <span className={`text-xs font-semibold uppercase ${EVENT_TONE[event.event_type] ?? "text-noc-muted"}`}>
                    {event.event_type.replaceAll("_", " ")}
                  </span>
                  <span className="text-[11px] text-noc-muted">{formatChicago(event.ts_utc)} CT</span>
                </div>
                <p className="mt-1 text-sm">
                  {event.username ?? "unknown"} · {event.source_ip ?? "—"}:{event.source_port ?? "—"}
                </p>
              </li>
            ))}
          </ul>
        </div>

        <div className="rounded-lg border border-noc-line bg-noc-card p-4">
          <h3 className="text-sm font-semibold uppercase tracking-[0.14em] text-noc-muted">Tailscale peers</h3>
          <p className="mt-1 text-xs text-noc-muted">
            {peers?.backend_state ?? "unknown"} · {peers?.source ?? "—"}
            {peers?.redacted ? " · IPs redacted" : ""}
          </p>
          {peers?.error ? <p className="mt-2 text-sm text-noc-warn">{peers.error}</p> : null}
          <div className="mt-3 overflow-auto">
            <table className="w-full text-left text-sm">
              <thead className="text-[11px] uppercase tracking-wider text-noc-muted">
                <tr>
                  <th className="py-1 pr-2 font-medium">Node</th>
                  <th className="py-1 pr-2 font-medium">OS</th>
                  <th className="py-1 pr-2 font-medium">State</th>
                  <th className="py-1 font-medium">IPs</th>
                </tr>
              </thead>
              <tbody>
                {peers?.self ? (
                  <PeerRow node={peers.self} label={`${peers.self.host_name || "this node"} (self)`} />
                ) : null}
                {(peers?.peers ?? []).map((peer) => (
                  <PeerRow key={peer.dns_name || peer.host_name} node={peer} label={peer.host_name || peer.dns_name} />
                ))}
              </tbody>
            </table>
          </div>
        </div>
      </section>

      <section className="rounded-lg border border-noc-line bg-noc-card p-4">
        <h3 className="text-sm font-semibold uppercase tracking-[0.14em] text-noc-muted">Host services</h3>
        <p className="mt-1 text-xs text-noc-muted">{services?.journal_disk_usage ?? "Journal usage unavailable"}</p>
        <div className="mt-3 grid gap-2 sm:grid-cols-3">
          {(services?.services ?? []).map((service) => (
            <div key={service.name} className="rounded border border-noc-line px-3 py-2">
              <div className="text-xs uppercase tracking-wider text-noc-muted">{service.name}</div>
              <div className={`mt-1 text-sm font-semibold ${service.state === "active" ? "text-noc-ok" : "text-noc-alert"}`}>
                {service.state}
              </div>
            </div>
          ))}
        </div>
      </section>
      <p className="text-[11px] text-noc-muted">Loopback only · 127.0.0.1:8080</p>
    </div>
  );
}

function Kpi({ label, value, hint, hot = false }: { label: string; value: string; hint: string; hot?: boolean }) {
  return (
    <article className={`rounded-lg border bg-noc-card px-4 py-3 ${hot ? "border-noc-alert/60" : "border-noc-line"}`}>
      <div className="text-[11px] uppercase tracking-[0.14em] text-noc-muted">{label}</div>
      <div className={`mt-1 font-mono text-xl tabular-nums ${hot ? "text-noc-alert" : "text-noc-text"}`}>{value}</div>
      <div className="mt-1 text-xs text-noc-muted">{hint}</div>
    </article>
  );
}

function ChartCard({
  title,
  data,
  lines,
  reference,
}: {
  title: string;
  data: Array<Record<string, string | number | null>>;
  lines: { key: string; color: string }[];
  reference?: number;
}) {
  return (
    <div>
      <h4 className="mb-2 text-xs uppercase tracking-wider text-noc-muted">{title}</h4>
      <div className="h-48">
        <ResponsiveContainer width="100%" height="100%">
          <LineChart data={data} margin={{ top: 8, right: 8, left: 0, bottom: 0 }}>
            <CartesianGrid stroke="#243044" strokeDasharray="3 3" />
            <XAxis dataKey="label" minTickGap={28} stroke="#8ea0b8" tick={{ fontSize: 10 }} />
            <YAxis stroke="#8ea0b8" tick={{ fontSize: 10 }} width={36} />
            <Tooltip
              contentStyle={{ background: "#121826", border: "1px solid #243044", fontSize: 12 }}
              labelStyle={{ color: "#e8eef7" }}
            />
            {reference !== undefined ? <ReferenceLine y={reference} stroke="#f07178" strokeDasharray="4 4" /> : null}
            {lines.map((line) => (
              <Line key={line.key} type="monotone" dataKey={line.key} stroke={line.color} dot={false} strokeWidth={1.6} />
            ))}
          </LineChart>
        </ResponsiveContainer>
      </div>
    </div>
  );
}

function PeerRow({
  node,
  label,
}: {
  node: { os: string; online: boolean; relay: string; ips: string[] };
  label: string;
}) {
  return (
    <tr className="border-t border-noc-line/70">
      <td className="py-2 pr-2">
        <div>{label}</div>
        {node.relay ? <div className="text-[11px] text-noc-muted">relay {node.relay}</div> : null}
      </td>
      <td className="py-2 pr-2 text-noc-muted">{node.os || "—"}</td>
      <td className={`py-2 pr-2 ${node.online ? "text-noc-ok" : "text-noc-muted"}`}>{node.online ? "online" : "offline"}</td>
      <td className="py-2 font-mono text-xs">{node.ips.length ? node.ips.join(", ") : "—"}</td>
    </tr>
  );
}
