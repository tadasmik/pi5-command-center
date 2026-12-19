# Mandatory Post-Build QA Checklist

Every milestone MUST pass all checks before handoff:
- [ ] Backend unit & security tests pass (backend/.venv/bin/pytest -v)
- [ ] Alert threshold math verified (disk >= 80%, CPU temp >= 75C)
- [ ] Non-allowlisted action_id returns 403; path traversal slugs return 400
- [ ] DEMO_MODE=true serves synthetic data from data/demo.db without modifying data/command_center.db
- [ ] Frontend production build succeeds with zero TypeScript errors (npm run build)
- [ ] Loopback-only binding verified (ss -tulpn | grep 8080 shows 127.0.0.1:8080 only)
- [ ] Database and .env permissions are 600
- [ ] Secret & Tailscale IP grep scan returns CLEAN
- [ ] pi-ops, ~/bin/, and openclaw-gateway remain untouched and active
