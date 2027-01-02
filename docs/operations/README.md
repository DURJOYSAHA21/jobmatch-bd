# Operations runbooks

Short, manual-first runbooks for running JobMatch BD in production.
Nothing here runs by itself: each file lists the dashboard steps and
secrets a human must set up, and what to check afterwards.

| File | Covers |
|---|---|
| [backup.md](backup.md) | Database backups: Neon today, Oracle later, restore drill |
| [backup-workflow.yml.txt](backup-workflow.yml.txt) | Manual-only GitHub Actions backup workflow (template, not active) |
| [monitoring.md](monitoring.md) | UptimeRobot monitors + Sentry error tracking |
| [cloudflare-workers.md](cloudflare-workers.md) | Cloudflare Workers dashboard settings for the frontend |
| [token-phase2.md](token-phase2.md) | Short access token + rotating refresh token: what is built, what is deferred |

Health endpoints (backend/app/main.py):

- `GET /healthz` — liveness only, no database, no config details.
  Render's healthCheckPath and the Docker healthcheck use this.
- `GET /readyz` — readiness: also runs `SELECT 1`; 503 when the
  database is unreachable. Uptime checks use this.
- `GET /` and `GET /health/ready` — the old paths, kept working.
