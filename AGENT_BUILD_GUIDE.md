# MASTER AGENT SPECIFICATION: pi5-command-center

Role: Autonomous Full-Stack & Systems Engineering Agent
Target Host: Hardened Raspberry Pi 5 (8GB RAM, ARM64 / aarch64, Raspberry Pi OS Lite 64-bit, 64GB microSD)
Project Goal: Build a unified, 4-tab, dark-mode local web platform (127.0.0.1:8080) combining:
1. Homelab & Security Node Observability (Tab 1)
2. OpenClaw Mission Control (Tab 2)
3. Sandboxed Dev Studio & Project Runner (Tab 3)
4. 24/7 Script-First Automation & Watchers Hub (Tab 4)

## 1. Host Environment & Non-Negotiable Security Invariants
- Service User: openclaw-pi (groups: openclaw-pi, sudo, systemd-journal). Zero NOPASSWD sudo rules exist. Never require sudo at runtime.
- Do NOT modify: openclaw-gateway.service, ~/bin/pi-health-check.sh, ~/bin/ssh-log-triage.sh, pi-ops agent, ~/.openclaw/workspace/skills/pi-security-monitor/, UFW rules, or /etc/systemd/journald.conf.d/size.conf.
- Loopback-Only Binding: Every server and dev port MUST bind strictly to 127.0.0.1 (never 0.0.0.0 or tailscale0). Never open UFW ports.
- No Arbitrary Command Execution: Map static action_id values to hardcoded command arrays using subprocess.run(..., shell=False, timeout=15). Unknown action_id MUST return HTTP 403.
- Credential Hygiene: Store optional tokens (e.g., Telegram) in .env (chmod 600). Never hardcode tokens, Tailscale IPs (100.x.x.x), or Telegram chat IDs.
- MicroSD Endurance: SQLite WAL mode (PRAGMA journal_mode=WAL; PRAGMA synchronous=NORMAL;), 5-minute collector intervals, automatic 30-day telemetry pruning.

## 2. Stack & Layout
- Backend: Python 3.11+ (FastAPI, Uvicorn, Pydantic v2, httpx, sqlite3) inside backend/.venv
- Frontend: React + TypeScript + Vite + Tailwind CSS (dark NOC/SOC theme #0b0f17) + Recharts + Lucide React
- Serving: FastAPI serves /api/v1/* and frontend/dist/ on 127.0.0.1:8080 via systemd user unit (pi5-command-center.service)
- Collector: backend/collector.py run every 5 minutes via systemd user timer (pi5-collector.timer)

## 3. Demo Mode (Portfolio Screenshots & Live Demos)
- Support DEMO_MODE=true via .env or query/toggle switch in the UI header.
- Include backend/seed_demo.py which generates an isolated SQLite database at data/demo.db (never touches data/command_center.db).
- Demo data must include: 7 days of realistic thermal/load/disk curves (including a brief >75C warning spike), a simulated invalid-user SSH probe wave vs. legitimate ed25519 logins using RFC 5737 documentation IPs (198.51.100.x / 203.0.113.x), mock Tailscale peers, sample action_runs, and sample CISA KEV / ATS job hits.
- Display a clear amber "DEMO MODE" banner in the header whenever active.

## 4. SQLite Tables (data/command_center.db & data/demo.db, chmod 600)
Store all timestamps in UTC ISO-8601; convert to America/Chicago in UI.
- telemetry_samples (ts_utc, cpu_temp_c, load_1m/5m/15m, ram_used_mb, ram_total_mb, disk_used_pct, disk_free_gb, failed_sys_units, failed_usr_units, gateway_active, anomaly_score REAL NULL)
- ssh_events (event_hash UNIQUE, ts_utc, event_type, username, source_ip, source_port, raw_message)
- action_runs (action_id, triggered_by TEXT DEFAULT 'ui', ts_utc, exit_code, duration_ms, output_text)
- dev_projects (slug UNIQUE, name, repo_path, status, preview_port, updated_at)
- watchers (name, watcher_type, config_json, interval_minutes, enabled, last_run_utc, last_status)
- watcher_items (watcher_id, item_key UNIQUE, title, summary, url, category, status, created_at)
- inbox_notes (source, tags, content, pinned, created_at)

## 5. API Endpoints (/api/v1)
- Tab 1 (/infra):
  - GET /summary (ALERT if disk>=80, temp>=75, failed_units>0, or gateway inactive)
  - GET /telemetry?range=24h|7d|30d
  - GET /ssh-events?hours=24&type=all
  - GET /tailscale (tailscale status --json, supports REDACT_IPS=true)
  - GET /services (read-only status of openclaw-gateway, tailscaled, ssh, and journald disk usage via journalctl --disk-usage)
- Tab 2 (/openclaw):
  - GET /status (gateway PID/RSS/uptime, skills list, 700/600 permission drift check, and SHA-256 File Integrity Monitoring hashes of ~/bin/pi-health-check.sh and ~/bin/ssh-log-triage.sh)
  - GET /crons
  - GET /tokens?days=7
  - POST /run/{action_id} (allowlist: health-check, ssh-triage, perm-audit; else 403; logs triggered_by)
  - GET /runs
- Tab 3 (/studio):
  - GET/POST /projects (strict slug regex ^[a-z0-9-]+$)
  - GET /projects/{slug}/files
  - PUT /projects/{slug}/spec
  - POST /projects/{slug}/run-qa (Docker-sandboxed)
  - POST /dropzone/parse (nmap XML / Wazuh JSON, max 5MB)
- Tab 4 (/automations):
  - CRUD /watchers, POST /watchers/{id}/run (script-first diffing)
  - GET/PATCH /items (ATS Job Radar, CISA KEV, custom URLs)
  - CRUD /inbox

## 6. Phased Milestones (STOP AND REPORT AFTER EACH MILESTONE)
- v0.1 (feat/v0.1-infra): FastAPI + SQLite + React shell + Tab 1 (Infra & SOC) + collector.py + seed_demo.py + DEMO_MODE toggle + systemd user units.
- v0.2 (feat/v0.2-mission-control): Tab 2 (OpenClaw Mission Control) + FIM SHA-256 check + strict allowlist runner + security tests.
- v0.3 (feat/v0.3-dev-studio): Tab 3 (Dev Studio) + Docker-sandboxed QA runner + log/nmap dropzone. (Pause and provide exact command if docker.io needs sudo install.)
- v0.4 (feat/v0.4-automations): Tab 4 (Automations & Watchers Hub: ATS Job Radar, CISA KEV, custom watchers, Telegram inbox).

## 7. Mandatory Pre-Handoff QA Gate
Before handing off any milestone, run QA-CHECKLIST.md, append results to AUDIT-LOG.md, and report:
1. Files created/changed
2. Exact pytest, npm run build, ss -tulpn | grep 8080, and secret-scan outputs
3. Any defects caught and fixed during self-audit
4. Exact SSH tunnel command for visual review
