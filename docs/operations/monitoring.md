# Monitoring: UptimeRobot + Sentry

Two different questions: "is it up?" (UptimeRobot) and "what broke?"
(Sentry). Neither is wired in code yet; both need a human to create the
account/project first. Do not paste DSNs or API keys into the repo.

## UptimeRobot (is it up?)

Create monitors at uptimerobot.com (free plan checks every 5 minutes):

| Monitor | Type | URL | Keyword / expect |
|---|---|---|---|
| JobMatch BD website | HTTP(s) | the Pages/Workers site URL | 200 |
| JobMatch BD API ready | Keyword | `https://<api-host>/readyz` | keyword exists: `"database":"ok"` |
| JobMatch BD API live | HTTP(s) | `https://<api-host>/healthz` | 200 |

Then: **Alert Contacts** -> add your email and attach it to all three
monitors; send a test alert. Optional: a public status page, and SSL /
domain expiry alerts if the plan includes them.

Free-plan warning: Render's free API sleeps after ~15 idle minutes and
the first request takes about a minute. A 5-minute `/readyz` ping keeps
it awake around the clock. DEPLOY.md says not to add keep-awake pings.
Choose deliberately: either accept the sleep and use the longest
interval your plan allows for the API monitors (the 6-hourly GitHub
Uptime workflow already checks `/health/ready` (same database check; `/readyz` is its new name)), or decide that staying awake
is worth it and say so in DEPLOY.md. The website monitor is static
hosting and has no such cost.

A keyword monitor on `/readyz` catches the case that matters: the API
process is up but Neon is unreachable (503, or a body without the
keyword). `/healthz` alone would stay green through a database outage.

## Sentry (what broke?)

1. Create a Sentry organisation and two projects: `jobmatch-bd-api`
   (Python / FastAPI) and `jobmatch-bd-web` (React). Copy each DSN.
2. Backend: add `sentry-sdk` to `backend/requirements.txt` (and
   `requirements-dev.txt`), set `SENTRY_DSN` on Render (render.yaml has
   a `sync: false` slot), and initialise before `app = FastAPI(...)` in
   `backend/app/main.py`:

   ```python
   import os
   import sentry_sdk

   if os.getenv("SENTRY_DSN"):
       sentry_sdk.init(
           dsn=os.environ["SENTRY_DSN"],
           environment=os.getenv("SENTRY_ENVIRONMENT", "production"),
           traces_sample_rate=0.1,
           send_default_pii=False,
       )
   ```

   The FastAPI integration enables itself when FastAPI is installed.
   Keep `send_default_pii=False`: request bodies here contain CVs.
   Before enabling, add a `before_send` scrubber that drops
   `X-Profile-Token`, `X-Admin-Key`, cookies and request bodies, and
   test it with a deliberately raised error on staging.
3. Frontend: install `@sentry/react`, init in `frontend/src/main.jsx`
   with `VITE_SENTRY_DSN` (set in the Cloudflare dashboard, Production
   and Preview), `tracesSampleRate: 0.1`, and no session replay until
   the privacy policy covers it.
4. Privacy: Sentry is a new data processor. Update the privacy policy
   (`frontend/src/components/LegalPage.jsx`) to name it before turning
   either DSN on, and check `frontend/src/legal.test.js` still passes.
5. Alerts: in Sentry, create an alert rule per project (new issue ->
   email). Trigger one test error per project and confirm the email
   arrives; a monitor nobody has seen fire is not set up.
