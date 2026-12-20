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

export type GatewayStatus = {
  state: string;
  pid: number | null;
  rss_kb: number | null;
  uptime_seconds: number | null;
  restarts: number | null;
};

export type AgentInfo = {
  id: string;
  name: string;
  workspace: string | null;
  identity_name: string | null;
};

export type SkillInfo = { name: string; source: string; agent_id: string };

export type FimRow = {
  name: string;
  path: string;
  status: string;
  mode: string | null;
  expected_mode: string;
  sha256: string | null;
  expected_sha256: string;
};

export type PermRow = {
  path: string;
  mode: string | null;
  expected_mode: string;
  status: string;
};

export type OpenClawStatus = {
  demo_mode: boolean;
  source: string;
  status: string;
  gateway: GatewayStatus;
  agents: AgentInfo[];
  skills: SkillInfo[];
  fim: FimRow[];
  fim_ok: boolean;
  permissions: PermRow[];
  permissions_ok: boolean;
};

export type CronJob = {
  id: string;
  name: string;
  enabled: boolean;
  agent_id: string | null;
  schedule: { kind: string | null; expr: string | null; tz: string | null; every_ms: number | null };
  last_status: string | null;
  last_run_utc: string | null;
};

export type CronResponse = { demo_mode?: boolean; available: boolean; jobs: CronJob[]; error?: string };

export type TokenDay = {
  day: string;
  total_tokens: number;
  total_cost: number;
  input: number;
  output: number;
};

export type TokenModel = {
  provider: string;
  model: string;
  calls: number;
  total_tokens: number;
  total_cost: number;
};

export type TokenResponse = {
  demo_mode?: boolean;
  days: number;
  available: boolean;
  totals: { total_tokens: number; total_cost: number; input: number; output: number };
  by_day: TokenDay[];
  by_model: TokenModel[];
};

export type ActionRun = {
  id?: number;
  action_id: string;
  triggered_by: string;
  ts_utc: string;
  exit_code: number | null;
  duration_ms: number | null;
  output_text: string | null;
};

export type RunsResponse = { demo_mode: boolean; redacted?: boolean; runs: ActionRun[] };

export type StudioProject = {
  slug: string;
  name: string;
  status: string;
  updated_at: string;
  location: string;
  spec?: string;
  demo_mode?: boolean;
};

export type StudioFile = { path: string; size: number; kind: string };

export type QaResult = {
  slug: string;
  sandbox: string;
  docker_available: boolean;
  exit_code: number;
  output: string;
  setup: string[];
  demo_mode: boolean;
};

export type DropzoneResult = {
  kind: string;
  markdown: string;
  demo_mode?: boolean;
  stats: { hosts?: number; open_ports?: number; alerts?: number; max_level?: number | null };
};
