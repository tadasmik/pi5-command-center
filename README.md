# Pi 5 Command Center

A self-hosted web dashboard running 24/7 on my Raspberry Pi 5 to monitor system health, check file integrity, test code safely in Docker, and automate daily alerts. Built on top of my hardened [Pi 5 Security Node](https://github.com/tadasmik/pi5-openclaw-security-node).

It is never exposed to the public internet or my local network, and it includes a built-in **Demo Mode** with fake data so anyone can run it locally without a Raspberry Pi.

## Hardware Setup

![Raspberry Pi 5 24/7 Node](docs/hardware/pi5-setup.jpg)

- **Hardware:** Raspberry Pi 5 (8GB) running headless Debian Linux
- **Cooling & Power:** Active cooler and case running 24/7
- **Network:** Wired Ethernet + private Tailscale VPN (no open LAN or public web ports)

## How It Works

The app only listens on localhost (`127.0.0.1:8080`). To open it from my laptop, I connect over a private Tailscale SSH tunnel. Background `systemd` timers handle all data collection and scheduled checks automatically.

```text
[ Laptop Browser ] ──(SSH Tunnel over Tailscale)──► [ Pi 5: 127.0.0.1:8080 ]
                                                              │
                                                  [ FastAPI + React + SQLite ]
                                                              │
             ┌────────────────────────┬───────────────────────┴────────────────────────┐
             ▼                        ▼                                                ▼
   System & SSH Telemetry     Security & Dev Tools                         Automated Watchers
   (Every 5 min)              (FIM, Allowlist, Docker QA)                  (Every 30 min + 8 AM Brief)
```

**Tech Stack:** Python (FastAPI), React, TypeScript, Tailwind CSS, SQLite, Docker, Tailscale, `systemd`

---

## Features

### 1. System Health & SSH Monitoring (`Tab 1`)
- Tracks live CPU temperature, memory, disk space, and system load with 24-hour, 7-day, and 30-day charts.
- Shows recent SSH login activity, running services, and connected Tailscale devices.
- Includes a **Screenshot Privacy** toggle that hides all IP addresses with one click.

![Infrastructure & SOC Overview](docs/screenshots/01-infra-soc.png)

### 2. Mission Control & Integrity Checks (`Tab 2`)
- Monitors the OpenClaw gateway status, uptime, memory usage, and scheduled jobs.
- **Tamper Detection:** Checks SHA-256 hashes of key scripts and audits file permissions (`600`/`700`) to catch unauthorized changes.
- **Safe Command Runner:** Only allows 3 hardcoded, read-only actions—no arbitrary shell commands and no `sudo`.

![OpenClaw Mission Control](docs/screenshots/02-mission-control.png)

### 3. Dev Studio & Scan Parser (`Tab 3`)
- Manage small coding projects in `~/dev-studio` with an inline editor.
- **Docker QA Sandbox:** Runs tests inside a throwaway `python:3.12-alpine` container with no internet access, a read-only filesystem, and no root privileges (automatically falls back to static syntax checks if Docker access is disabled).
- **Security Scan Dropzone:** Drag and drop `nmap` XML or Wazuh JSON files (5MB max) to get a clean Markdown summary.

![Dev Studio & Dropzone](docs/screenshots/03-dev-studio.png)

### 4. Automations & Daily Brief (`Tab 4`)
- **ATS Job Radar:** Polls 28 public company job boards every 30 minutes (Greenhouse, Lever, Ashby, SmartRecruiters), scores IT and cybersecurity listings, filters out senior/clearance-only roles, and tracks applications.
- **CISA KEV & Uptime Alerts:** Watches CISA's active vulnerability feed for relevant tech and pings Telegram immediately if a local service or Tailscale device goes offline.
- **8:00 AM Morning Brief:** Bundles overnight job matches, security alerts, and Pi health stats into one clean Telegram summary (with quiet hours from 11:30 PM to 7:30 AM).

![Automations & Watchers Hub](docs/screenshots/04-automations.png)

---

## Security Highlights

- **Localhost Only:** Bound strictly to `127.0.0.1:8080` behind Tailscale and SSH port forwarding.
- **Least Privilege:** Runs as a regular user under `systemd --user` (no root, no passwordless `sudo`), with `.env` and SQLite databases locked to `600`.
- **Safe Inputs & Parsing:** Blocks path traversal on project names, prevents XML injection (XXE) on uploaded scans using `defusedxml`, and blocks internal/private IP addresses (SSRF protection) on custom URL watchers.
- **Isolated Demo Mode:** Reads only from a synthetic database and disables all host commands, network fetches, and Telegram alerts.
- **Tested:** Verified with 46 automated `pytest` tests covering security boundaries and core features.

---

## Try It Locally (Demo Mode)

You can clone and run the dashboard on any machine using sample data—no Raspberry Pi, Docker, or Telegram keys required.

```bash
git clone [https://github.com/tadasmik/pi5-command-center.git](https://github.com/tadasmik/pi5-command-center.git)
cd pi5-command-center

# 1. Install backend dependencies
python3 -m venv backend/.venv
source backend/.venv/bin/activate
pip install -r backend/requirements.txt

# 2. Create the sample Demo Mode database
python3 backend/seed_demo.py

# 3. Build the frontend
cd frontend && npm ci && npm run build && cd ..

# 4. Start the app locally
cp .env.example .env
chmod 600 .env
backend/.venv/bin/uvicorn app.main:app --app-dir backend --host 127.0.0.1 --port 8080
```

Open `http://127.0.0.1:8080` and flip on **DEMO MODE** in the top bar.

**Connecting to the live Pi over SSH:**
```bash
ssh -N -L 8080:127.0.0.1:8080 openclaw-pi@<pi-tailscale-ip>
```

---

## Running Tests

```bash
# Backend security and API tests (46 tests)
backend/.venv/bin/pytest -v

# Frontend TypeScript check and build
cd frontend && npm run build
```
