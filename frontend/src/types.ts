export type Status = "OK" | "ALERT" | "UNKNOWN";

export type Kpis = {
  ts_utc: string;
  cpu_temp_c: number | null;
  load_1m: number | null;
  load_5m: number | null;
  load_15m: number | null;
  ram_used_mb: number | null;
  ram_total_mb: number | null;
  ram_used_pct: number | null;
  disk_used_pct: number | null;
  disk_free_gb: number | null;
  failed_sys_units: number;
  failed_usr_units: number;
  gateway_active: boolean | null;
  anomaly_score: number | null;
};

export type Summary = {
  status: Status;
  reasons: string[];
  demo_mode: boolean;
  database: string;
  thresholds: { disk_used_pct: number; cpu_temp_c: number };
  kpis: Kpis | null;
};

export type TelemetryPoint = {
  ts_utc: string;
  cpu_temp_c: number | null;
  load_1m: number | null;
  load_5m: number | null;
  load_15m: number | null;
  ram_used_mb: number | null;
  ram_total_mb: number | null;
  disk_used_pct: number | null;
  disk_free_gb: number | null;
};

export type TelemetryResponse = {
  range: "24h" | "7d" | "30d";
  downsampled: boolean;
  point_count: number;
  points: TelemetryPoint[];
};

export type SshEvent = {
  ts_utc: string;
  event_type: string;
  username: string | null;
  source_ip: string | null;
  source_port: number | null;
  raw_message: string | null;
};

export type SshResponse = {
  hours: number;
  type: string;
  redacted: boolean;
  events: SshEvent[];
};

export type TailscaleNode = {
  host_name: string;
  dns_name: string;
  os: string;
  online: boolean;
  relay: string;
  ips: string[];
};

export type TailscaleResponse = {
  available: boolean;
  backend_state: string;
  source: string;
  redacted: boolean;
  self: TailscaleNode | null;
  peers: TailscaleNode[];
  error?: string;
};

export type ServiceRow = { name: string; state: string };

export type ServicesResponse = {
  source: string;
  services: ServiceRow[];
  journal_disk_usage: string;
};

export type DemoMode = { enabled: boolean; database: string };

export type TabId = "infra" | "mission" | "studio" | "automations";
