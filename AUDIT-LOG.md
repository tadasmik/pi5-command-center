# Audit & Revision Log

(Entries appended automatically by lab-worker after each milestone QA pass.)

## v0.1 infra — 2026-12-19 14:50 America/Chicago

Branch: `feat/v0.1-infra`
Host toolchain (no sudo): Python 3.13.5, Node v24.24.0, npm 11.21.3.

### QA gate

- `backend/.venv/bin/pytest -v` from repo root: **19 passed**, 1 warning.
  Warning is Starlette's upstream `anyio.abc.BlockingPortal` deprecation inside the venv, not a test failure.
- Alert math: disk >= 80 and CPU temp >= 75 are inclusive; failed units and inactive gateway also alert. Covered by unit and API tests.
- Non-allowlisted `action_id` returns **403**. Path-traversal slugs return **400**. Allowlisted ids return **501** until the v0.2 runner (no host scripts are executed in v0.1).
- `DEMO_MODE` toggle reads `data/demo.db` only. Test keeps a SHA-256 snapshot of `command_center.db` unchanged across demo reads. `seed_demo.py` refuses to seed the live database.
- `npm run build` (`tsc --noEmit && vite build`): **success, zero TypeScript errors**. Vite printed a non-blocking chunk-size warning (recharts bundle ~570 kB).
- `ss -tulpn | grep 8080`: one listener, local address `127.0.0.1:8080`. The `0.0.0.0:*` field on that line is the remote wildcard, not the bind address.
- Permissions: `.env`, `data/command_center.db`, and `data/demo.db` are mode **600**. SQLite journal mode on app connections is WAL; `synchronous=NORMAL` is set on every app connection (asserted in tests).
- Secret and Tailscale CGNAT grep (sources, excluding `.venv`, `node_modules`, `dist`, and database files): **CLEAN**.
- Extra grep for `0.0.0.0` / `shell=True` hits only the spec's prohibition sentence, a "never shell=True" comment, and tests that assert those strings are absent from the unit and Vite config. No `shell=True` call and no wildcard bind.
- Protected paths unchanged and gateway still active. SHA-256 before and after:
  - `openclaw-gateway.service` `5302532c99e54a63db2a32cef90bd406385bee191611eedc7be03565016c9566`
  - `~/bin/pi-health-check.sh` `481b58ccac4d73f6fe1d392d69665f5c2cf7655dedd498c07d40925511c11cd4`
  - `~/bin/ssh-log-triage.sh` `9be5a181f3b0283de5491cce3a145f3ac3e8f778bc678a03080f701e82a2ad47`
  - `systemctl --user is-active openclaw-gateway.service` = active

User units installed and enabled: `pi5-command-center.service` (active), `pi5-collector.timer` (5 min, active). Collector result: success. Live `/api/v1/infra/summary` at handoff was OK (about 49°C, disk ~9.9%, gateway active). Privacy mode redacts peer IPs to `[redacted]` with no leftover v4/v6 text.

### Defects caught and fixed during self-audit

1. After `frontend/dist` existed, the SPA catch-all turned unknown API POSTs into **405**. Unmatched `/api/*` now returns **404** for every method, and the allowlist still returns **403**.
2. Screenshot privacy mode regex-redacted compressed IPv6 only partially (`[redacted]` plus a leftover hextet). IP fields are replaced wholesale, and free-text redaction strips compressed leftovers.

### Not in this milestone

Tabs 2–4 are shell placeholders. v0.2 has not been started.

## v0.2 mission control — 2026-12-19 18:50 America/Chicago

Branch: `feat/v0.2-mission-control` (from `main` at `7fe11bb`).

### QA gate

- `backend/.venv/bin/pytest -v`: **27 passed**, 1 warning (Starlette's upstream AnyIO deprecation in the venv).
- Alert thresholds unchanged and still covered (disk >= 80, temp >= 75).
- Unknown `action_id` returns **403**. Path-traversal slugs return **400**. Command-injection payloads (`health-check;id`, `$(id)`, pipes, `../bin/sh`, and similar) return 403 or 404 and do not call the runner.
- Allowlisted runner uses fixed argv only (`shell=False`, timeout 15) for `health-check`, `ssh-triage`, and `perm-audit`. Live `POST /api/v1/openclaw/run/health-check` returned exit 0 in 26 ms. Runs log `triggered_by` and output in `action_runs`.
- DEMO_MODE serves synthetic status, crons, tokens, and action output from the demo path and does not execute host commands or modify `command_center.db`.
- `npm run build`: **success, zero TypeScript errors**. Vite chunk-size warning remains (bundle ~580 kB).
- `ss -tulpn | grep 8080`: local address `127.0.0.1:8080` only. `0.0.0.0:*` is the remote wildcard.
- `.env`, `data/command_center.db`, and `data/demo.db` are mode **600**.
- Secret and Tailscale CGNAT grep: **CLEAN**.
- `shell=True` grep hits only the "never shell=True" comment and a test that asserts the runner source does not contain it.
- `pi5-command-center.service` restarted. `GET /api/v1/health` reports version `0.2.0`. Gateway still active. FIM status ok for both watched scripts. Permission drift check ok.
- Protected SHA-256 unchanged:
  - `openclaw-gateway.service` `5302532c99e54a63db2a32cef90bd406385bee191611eedc7be03565016c9566`
  - `~/bin/pi-health-check.sh` `481b58ccac4d73f6fe1d392d69665f5c2cf7655dedd498c07d40925511c11cd4`
  - `~/bin/ssh-log-triage.sh` `9be5a181f3b0283de5491cce3a145f3ac3e8f778bc678a03080f701e82a2ad47`

### Defects caught and fixed during self-audit

No QA failure required a follow-up patch. The first full pytest run and production build passed. Live status, crons, and 7-day token totals were checked without printing secrets, session keys, or peer IPs.

### Not in this milestone

Tabs 3 and 4 are still placeholders. v0.3 has not been started.

## v0.3 dev studio — 2026-12-19 19:15 America/Chicago

Branch: `feat/v0.3-dev-studio` (from `main` at `04a6526`).

### Docker

`/usr/bin/docker` is installed, but `docker info` exits 1: `/var/run/docker.sock` is `root:docker` mode 660 and `openclaw-pi` is not in group `docker`. No sudo was used. QA therefore uses a static fallback (`ast.parse` and spec checks only). Project code is not executed on the host. The Docker runner is implemented and covered by tests (`--network none`, `--read-only`, `--cap-drop ALL`, uid 65534) for when the socket becomes usable.

Operator commands, not run by this milestone:

```
sudo usermod -aG docker openclaw-pi
```

Log out and back in, then `systemctl --user restart pi5-command-center.service`. The docker group is root-equivalent. If the engine itself is missing: `sudo apt-get update && sudo apt-get install -y docker.io && sudo systemctl enable --now docker`. After access works, `docker pull python:3.12-alpine` once; QA will not pull images itself.

### QA gate

- `backend/.venv/bin/pytest -q`: **35 passed**, 1 Starlette/AnyIO deprecation warning in the venv.
- Path traversal slugs return **400** and do not create directories outside the studio root. Unknown `action_id` still returns **403**.
- Oversized dropzone uploads return **413**. Malformed XML and XXE (`<!DOCTYPE` / external entity) return **400** and do not expand a canary file. Parsing uses `defusedxml`.
- DEMO MODE creates synthetic projects under `data/demo-studio` and serves sample nmap/Wazuh parses. It does not write `~/dev-studio` or modify `command_center.db`.
- `npm run build`: **success, zero TypeScript errors**. Vite chunk-size warning remains (~586 kB).
- `ss -tulpn | grep 8080`: local address `127.0.0.1:8080` only.
- `.env`, `data/command_center.db`, and `data/demo.db` are mode **600**.
- Secret and Tailscale CGNAT grep: **CLEAN**.
- `pi5-command-center.service` restarted. `GET /api/v1/health` reports `0.3.0`. Live bad slug returned 400. Live nmap parse returned 1 host / 1 open port. `~/dev-studio` was left empty.
- Protected SHA-256 unchanged:
  - `openclaw-gateway.service` `5302532c99e54a63db2a32cef90bd406385bee191611eedc7be03565016c9566`
  - `~/bin/pi-health-check.sh` `481b58ccac4d73f6fe1d392d69665f5c2cf7655dedd498c07d40925511c11cd4`
  - `~/bin/ssh-log-triage.sh` `9be5a181f3b0283de5491cce3a145f3ac3e8f778bc678a03080f701e82a2ad47`
  - `openclaw-gateway` still active.

### Defects caught and fixed during self-audit

No QA failure required a follow-up patch. The first full pytest run and production build passed.

### Not in this milestone

Tab 4 is still a placeholder. v0.4 has not been started.

## v0.4 automations — 2026-12-20 00:03 America/Chicago

Branch: `feat/v0.4-automations` (from `main` at `4826b7f`).

### QA gate

- `backend/.venv/bin/pytest -q`: **46 passed**, 1 Starlette/AnyIO deprecation warning in the venv.
- Covered: watcher CRUD, ATS diff dedup, SSRF blocks for loopback/LAN/link-local/metadata/CGNAT, Greenhouse/Lever/Ashby/SmartRecruiters parsers, the 28 pre-seeded boards, returning-to-school and 3+/CISSP/senior-title exclusions, score 81 for the Chicago junior SOC fixture, uptime up/down transitions, morning-brief dry-run plus mark-sent idempotency, quiet hours, application tracker follow-up, inbox CRUD, and demo-mode isolation with outbound fetch and Telegram disabled.
- `npm run build`: **success, zero TypeScript errors**. Vite chunk-size warning remains (~596 kB).
- `ss -tulpn | grep 8080`: local address `127.0.0.1:8080` only.
- `.env`, `data/command_center.db`, and `data/demo.db` are mode **600**.
- Secret and Tailscale CGNAT grep: **CLEAN**. CGNAT checks are built from integers, not a dotted literal.
- `pi5-command-center.service` restarted. Health reports `0.4.0`. Live watchers seeded: ATS digest with 28 boards, CISA KEV digest, uptime immediate. Loopback custom URL returned 400. Morning brief dry-run returned 200.
- `pi5-watchers.timer` is active (30 minutes). First oneshot result was success. `pi5-morning-brief.timer` next run is 08:00 America/Chicago.
- Protected SHA-256 unchanged and `openclaw-gateway` still active:
  - `openclaw-gateway.service` `5302532c99e54a63db2a32cef90bd406385bee191611eedc7be03565016c9566`
  - `~/bin/pi-health-check.sh` `481b58ccac4d73f6fe1d392d69665f5c2cf7655dedd498c07d40925511c11cd4`
  - `~/bin/ssh-log-triage.sh` `9be5a181f3b0283de5491cce3a145f3ac3e8f778bc678a03080f701e82a2ad47`

### Defects caught and fixed during self-audit

Watcher runs bound `fetch_text` as a default argument, so a replacement client was ignored and the dedup test inserted nothing. The runner now resolves the fetcher when the call starts.

### Notes

Telegram stays a silent no-op until `TELEGRAM_BOT_TOKEN` and `TELEGRAM_CHAT_ID` are set in `.env`. Demo mode does not fetch or send. Uptime state changes notify immediately, including during quiet hours. Other immediate and high-score (default 85) alerts wait out 23:30–07:30 America/Chicago. Docker socket access is unchanged from v0.3.
