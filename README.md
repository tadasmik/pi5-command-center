# Pi 5 Command Center

A hardened, self-hosted infrastructure, security observability, and automation dashboard built for a 24/7 Raspberry Pi 5 (Debian `aarch64`). Designed around strict least-privilege principles, script-first automation (zero LLM token cost for routine polling), and a completely isolated Demo Mode for safe public evaluation.

![Infrastructure & SOC Overview](docs/screenshots/01-infra-soc.png)

## Architecture

The application binds strictly to `127.0.0.1:8080` and is accessed remotely over an SSH tunnel on a Tailscale mesh, keeping the web interface off the LAN and public internet.

```text
[ Browser (Localhost) ]
          │  SSH Local Port Forward (-L 8080:127.0.0.1:8080)
          ▼
[ FastAPI + Static React SPA ] ──(127.0.0.1:8080)──► [ SQLite (WAL Mode, chmod 600) ]
          │                                                    ▲
          ├── Tab 1: Host Telemetry & SSH Auth Timeline ───────┤ (pi5-collector.timer, 5m)
          ├── Tab 2: OpenClaw Mission Control & SHA-256 FIM ───┤ (Allowlisted runner, shell=False)
          ├── Tab 3: Dev Studio & Hardened Docker QA Sandbox ──┤ (defusedxml dropzone, 5MB cap)
          └── Tab 4: Automations, ATS Job Radar & Watchers ────┘ (pi5-watchers.timer, 30m)
                                                                 (pi5-morning-brief.timer, 08:00)
```

**Tech Stack**
* **Backend:** Python 3.13, FastAPI, Uvicorn, `httpx`, `defusedxml`, SQLite (WAL mode)
* **Frontend:** React, TypeScript, Vite, Tailwind CSS, Recharts
* **Orchestration:** Rootless `systemd --user` services and timers (`pi5-command-center.service`, `pi5-collector.timer`, `pi5-watchers.timer`, `pi5-morning-brief.timer`)
* **Sandbox:** Docker (`python:3.12-alpine`) with automatic static `ast.parse` fallback

---

## Core Modules

### 1. Infrastructure & SOC (`Tab 1`)
* Live system KPIs (CPU temperature, load, memory, disk utilization) with 24h / 7d / 30d trend charts collected on a 5-minute `systemd` timer.
* SSH authentication event timeline, host service health (`openclaw-gateway`, `tailscaled`, `ssh`, `docker`), and Tailscale peer visibility.
* **Screenshot Privacy Mode:** One-click UI toggle that redacts all IPv4 and compressed IPv6 addresses across tables, peer lists, and free-text log outputs before sharing or capturing screenshots.

### 2. OpenClaw Mission Control (`Tab 2`)
* Tracks gateway PID, RSS memory, uptime, active agents, bundled/workspace skills, read-only cron schedules, and 7-day token totals.
* **File Integrity Monitoring (FIM):** Computes and compares live SHA-256 hashes of protected host scripts (`pi-health-check.sh`, `ssh-log-triage.sh`) against stored baselines and audits `700`/`600` permission drift.
* **Allowlisted Action Runner:** Executes only three hardcoded read-only actions (`health-check`, `ssh-triage`, `perm-audit`) with fixed `argv`, `shell=False`, and a 15-second timeout, logging every run to SQLite.

![OpenClaw Mission Control](docs/screenshots/02-mission-control.png)

### 3. Dev Studio & Security Dropzone (`Tab 3`)
* Workspace manager backed by `~/dev-studio` with strict slug validation (`^[a-z0-9-]+$`) and an inline `spec.md` editor.
* **Isolated QA Runner:** Runs project checks inside an ephemeral, hardened Docker container (`--network none`, `--read-only`, `--cap-drop ALL`, UID `65534`), or gracefully falls back to static `ast.parse` validation when the service user is intentionally kept out of the `docker` group.
* **Scan Dropzone:** Accepts `nmap` XML and Wazuh JSON uploads (5MB max) and generates structured Markdown summaries with XXE protection via `defusedxml`.

![Dev Studio & Dropzone](docs/screenshots/03-dev-studio.png)

### 4. Automations & Watchers Hub (`Tab 4`)
* **Script-First Polling:** Polls external JSON/RSS feeds every 30 minutes and deduplicates net-new hits in SQLite using unique `item_key` hashes (zero LLM calls).
* **Multi-ATS Job Radar:** Native public JSON connectors for Greenhouse, Lever, Ashby, and SmartRecruiters with deterministic 0–100 scoring, track/lane classification (IT/Networking vs. Cyber/SOC; Entry-Level vs. Senior-Eligible Internships), negative keyword filtering, an auditable "Filtered Out" reason log, and a built-in application tracker.
* **CISA KEV & Local Uptime Watchers:** Tracks stack-relevant Known Exploited Vulnerabilities and monitors local `systemd` services and Tailscale peers with immediate `UP <-> DOWN` state-change alerts.
* **Combined 8:00 AM Morning Brief:** Batches digest-mode watchers alongside the latest Pi health snapshot into a single Telegram digest with configurable quiet hours (`23:30–07:30`).

![Automations & Watchers Hub](docs/screenshots/04-automations.png)

---

## Security & Least-Privilege Hardening

| Control | Implementation |
| :--- | :--- |
| **Network Exposure** | Uvicorn binds exclusively to `127.0.0.1:8080`; no public ports or `0.0.0.0` listeners. |
| **No `sudo` / Least Privilege** | Runs under an unprivileged `systemd --user` account; passwordless `sudo` disabled. |
| **Filesystem Permissions** | `.env` and SQLite databases locked to `600`; private config/script directories locked to `700`. |
| **Command Injection Defense** | Hardcoded action allowlist (`shell=False`, fixed `argv`, 15s timeout); unknown `action_id` returns HTTP `403`. |
| **Path Traversal & XXE Defense** | Strict `^[a-z0-9-]+$` project slugs (HTTP `400` on traversal); `defusedxml` + 5MB cap (HTTP `413`) on uploads. |
| **SSRF Guard** | Custom URL/RSS watchers resolve DNS before connecting and block loopback, RFC1918 private LAN, link-local, cloud metadata (`169.254.169.254`), and Tailscale/CGNAT (`100.64.0.0/10`) ranges. |
| **Container Sandboxing** | Live QA containers execute with `--network none --read-only --cap-drop ALL --user 65534`. |
| **Demo Mode Isolation** | Reads strictly from `data/demo.db` and `data/demo-studio`; disables host execution, outbound HTTP fetches, and Telegram alerts. |

---

## Quickstart & Demo Mode

You can run the full UI locally using synthetic data without a Raspberry Pi, Tailscale, Docker, or Telegram credentials.

```bash
git clone [https://github.com/tadasmik/pi5-command-center.git](https://github.com/tadasmik/pi5-command-center.git)
cd pi5-command-center

# 1. Backend setup
python3 -m venv backend/.venv
source backend/.venv/bin/activate
pip install -r backend/requirements.txt

# 2. Seed synthetic Demo Mode database
python3 backend/seed_demo.py

# 3. Build frontend
cd frontend && npm ci && npm run build && cd ..

# 4. Run locally (loopback only)
cp .env.example .env
chmod 600 .env
backend/.venv/bin/uvicorn app.main:app --app-dir backend --host 127.0.0.1 --port 8080
```

Open `http://127.0.0.1:8080` and toggle **DEMO MODE** in the header to explore all four tabs with synthetic 7-day thermal spikes, mock SSH probe waves, sample `nmap`/Wazuh parses, and pre-populated ATS Job Radar and Morning Brief previews.

### Accessing a Live Pi Deployment Over SSH
```bash
ssh -N -L 8080:127.0.0.1:8080 openclaw-pi@<pi-tailscale-ip>
```

---

## Testing & Verification

The test suite covers API contracts, command-injection and `403` allowlist enforcement, FIM tamper detection, path traversal (`400`), oversized uploads (`413`), XXE canary blocking, SSRF IP-range rejection, ATS negative-filter accuracy, quiet-hours logic, and Demo Mode isolation.

```bash
# Run backend security and functional test suite (46 tests)
backend/.venv/bin/pytest -v

# Verify frontend TypeScript compilation and production bundle
cd frontend && npm run build
```
