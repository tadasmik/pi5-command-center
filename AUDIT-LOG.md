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
