# Deploy JobMatch BD

Two ways, both free:

- **[Render + Neon + Brevo](#r-render--neon--brevo-current)**: the current choice, used while Oracle has
  no free Arm capacity in Mumbai. The API sleeps when idle and has 512 MB.
- **Oracle Cloud Always Free** (sections 1 to 12): one VM with everything on it. Move there when an A1 instance can
  be created; [Move the data from Neon](#5-move-the-data-from-neon-one-time) covers the move.

## R. Render + Neon + Brevo (current)

| Part | Where | Free plan limits |
|---|---|---|
| API | Render web service (`render.yaml`, Docker) | 512 MB, 0.1 CPU, sleeps after 15 min idle (first request then takes about a minute) |
| Database | Neon Postgres | 0.5 GB (CV PDFs are stored here too) |
| Fetches and daily maintenance | GitHub Actions `.github/workflows/scheduled.yml` every 6 h | Render's free plan has no background workers |
| Email | Brevo HTTP API | 300 emails a day; the app caps itself at 200 + 80 for account emails. Render's free plan blocks SMTP |
| Website | Cloudflare Pages (section 7) | |

1. **Neon:** use the existing project, or create one in **AWS Asia Pacific (Singapore)**. Copy the connection string
   (`postgresql://…?sslmode=require`). The API's start-up (`app/migrate.py`) adopts the old Neon schema by itself.
2. **Brevo:** create a free account at <https://www.brevo.com> (read its terms first). **Senders, domains & dedicated
   IPs → Senders → Add a sender** with the app's own Gmail address and confirm it from that inbox. **SMTP & API → API
   keys → Generate** a key. A Gmail sender sent through Brevo can land in spam; a domain of your own with DKIM fixes
   that later.
3. **Render:** **New → Blueprint** → this repository. Fill in the values it asks for:
   `DATABASE_URL` (Neon), `BREVO_API_KEY`, `SMTP_FROM` (the Brevo sender), `SITE_URL` and `CORS_ORIGINS`
   (the Pages address, e.g. `https://jobmatch-bd.pages.dev`), `CONTACT_EMAIL`, `RAPIDAPI_KEY`, `GOOGLE_CLIENT_ID`.
   `ADMIN_KEY` is generated: copy it from the service's **Environment** page.
4. **GitHub:** repository **Settings → Secrets and variables → Actions**: variable `API_URL` = the Render address
   (`https://jobmatch-bd-api.onrender.com`), secret `ADMIN_KEY` = the value from step 3. Then **Actions → Scheduled
   jobs → Run workflow** once and check it is green.
5. **Website:** section 7, with `VITE_API_URL` = the Render address.
6. **Check:** create an account on the site; the confirmation email must arrive (Render logs show `Sent email … via
   Brevo`, or the reason it failed).

Don't add pings to keep the free service awake; the 6-hourly jobs and uptime check are the only scheduled calls.
Backups: Neon keeps a short restore history only. Before risky changes, dump it with section 5's `pg_dump` command.
The manual encrypted-backup workflow and restore drill are in `docs/operations/backup.md`;
UptimeRobot/Sentry setup (mind the keep-awake warning) is in `docs/operations/monitoring.md`.
Health: Render restarts on `/healthz` (liveness, no database); `/readyz` also checks Neon.
`render.yaml` sets `FORWARDED_ALLOW_IPS` to private + Cloudflare ranges so per-IP limits see
the real visitor IP; re-check Cloudflare's list (cloudflare.com/ips) when editing it.


Everything runs at zero cost:

| Part | Where | Free plan |
|---|---|---|
| API, worker, Postgres 17, HTTPS (Caddy) | One Oracle Cloud **Always Free** Arm VM, Docker Compose | 2 OCPU, 12 GB RAM (limit since 2026-06-15) |
| Website (React build) | Cloudflare Pages | Commercial use allowed |
| API hostname | DuckDNS subdomain | Free |
| Backups | Oracle Object Storage bucket, same account | Always Free allowance (check the current size in Oracle's docs) |
| Email | A dedicated Gmail account (app password) | ~500 emails a day; the app caps itself at 400 |
| Uptime alarm | GitHub Actions (`.github/workflows/uptime.yml`) | Free |

Secrets live only in `.env` on the server and in each dashboard. Never commit `.env`.

> **Idle reclaim:** Oracle may reclaim an Always Free VM if, over 7 days, CPU
> (95th percentile), network **and** memory all stay under 20%. The owner
> accepted this risk. Don't inflate usage to dodge the rule. The uptime
> workflow emails you if the API stops answering. Then follow
> [Rebuild after a reclaim](#11-rebuild-after-a-reclaim).

---

## 1. Create the VM

1. Oracle Cloud console → **Compute → Instances → Create instance**.
2. Image: **Canonical Ubuntu 24.04**. Shape: **VM.Standard.A1.Flex**, **2 OCPU, 12 GB**.
   That is the whole Always Free Arm allowance. More gets the instance disabled.
3. Add your SSH public key. Keep the default boot volume (well inside the 200 GB free block storage).
4. If creation fails with "Out of host capacity", try another availability domain, or try again later.
5. **Networking → the instance's subnet → Security list → Add ingress rules:**
   TCP **80** and **443** from `0.0.0.0/0`.
6. Oracle's Ubuntu images also block those ports in the VM's own firewall. SSH in (`ssh ubuntu@<public-ip>`) and run:
   ```bash
   sudo iptables -I INPUT 6 -m state --state NEW -p tcp --dport 80 -j ACCEPT
   sudo iptables -I INPUT 6 -m state --state NEW -p tcp --dport 443 -j ACCEPT
   sudo netfilter-persistent save
   ```

## 2. Install Docker

```bash
curl -fsSL https://get.docker.com | sudo sh
sudo usermod -aG docker ubuntu   # log out and back in afterwards
```

## 3. API hostname (DuckDNS)

1. Sign in at <https://www.duckdns.org>, add a subdomain, e.g. `jobmatch-bd`.
2. Set its IP to the VM's public IP. The IP stays the same while the instance exists.
3. Your API address is `https://jobmatch-bd.duckdns.org`.

## 4. Start the stack

```bash
sudo mkdir -p /opt/jobmatch-bd && sudo chown ubuntu /opt/jobmatch-bd
git clone https://github.com/DURJOYSAHA21/jobmatch-bd /opt/jobmatch-bd
cd /opt/jobmatch-bd
cp .env.example .env
nano .env        # fill in every value; generate secrets with: openssl rand -hex 24
chmod 600 .env
docker compose up -d --build
docker compose ps            # api "healthy", worker and caddy "Up"
curl https://jobmatch-bd.duckdns.org/    # {"status":"ok",...}
```

The first build takes several minutes (it downloads the embedding model into the image).
The `api` container runs `alembic upgrade head` on every start. The `worker` fetches JSearch every
`JSEARCH_EVERY_HOURS`, and sends reminders and computes embeddings daily.

## 5. Move the data from Neon (one time)

Skip this for a fresh install. On the VM, after step 4. Docker supplies a matching `pg_dump`:

```bash
cd /opt/jobmatch-bd
# pg_dump must be the same major version as Neon's Postgres or newer. Neon shows the
# version in its dashboard; the stack runs Postgres 17, which can restore 17 and older.
docker run --rm postgres:17-alpine pg_dump "<Neon connection string>" -Fc --no-owner --no-acl   | gzip > /tmp/neon.dump.gz
./deploy/restore.sh /tmp/neon.dump.gz
rm /tmp/neon.dump.gz
```

If Neon runs a version newer than 17, change `postgres:17-alpine` both here and in `docker-compose.yml`
to that version first.

`restore.sh` notices that the Neon database predates Alembic, stamps it as revision `0001`, and the API's start-up
upgrades it. The first start also removes the jobs the old LinkedIn/BDjobs scrapers collected
(the log shows `[compliance] scraped jobs purged: ...`). Jobs that someone tracks are kept as title, company and link only.
When everything works, delete the Neon project and the Render service.

## 6. Email (Gmail)

1. Create a **new Gmail account used only for this app**. Don't use your personal one.
2. Turn on **2-Step Verification** (authenticator app or passkey, not SMS).
3. <https://myaccount.google.com/apppasswords> → create an app password.
4. In `.env`: `SMTP_USER` and `SMTP_FROM` = that address, `SMTP_PASSWORD` = the app password, then `docker compose up -d`.
5. Check it: create an account on the site. The confirmation email must arrive. Without SMTP, sign-up can't be
   finished (the link is only printed to `docker compose logs api`).

Send only emails users asked for. If Google suspends the account, emails stop.
The upgrade path is a domain plus a transactional email provider.

## 6b. AI (optional: CV import now, tailoring later)

Without `LLM_API_KEY` the app works and imports CVs as plain text. To switch AI on:
1. Read Groq's current terms: commercial use and Zero Data Retention must both be allowed on your plan.
   If not, leave AI off.
2. Groq console: create an API key and turn on **Zero Data Retention**.
3. In `.env`: `LLM_API_KEY=<key>`; check `LLM_MODEL` is a model Groq still offers. Set `AI_GLOBAL_DAILY_CAP`
   below your plan's daily limit. `docker compose up -d`.

Never use a provider whose free tier trains on prompts (for example Gemini's free tier): prompts contain users' CVs.

## 7. Website (Cloudflare Pages)

1. Cloudflare dashboard → **Workers & Pages → Create → Pages → Connect to Git** → this repo.
2. Project name `jobmatch-bd` (the site becomes `https://jobmatch-bd.pages.dev`).
3. Build settings: root directory `frontend`, build command `npm run build`, output `dist`.
4. Environment variables (Production **and** Preview):
   `VITE_API_URL=https://jobmatch-bd.duckdns.org`, `VITE_GOOGLE_CLIENT_ID=<client id>`,
   `VITE_SOURCE_URL=https://github.com/DURJOYSAHA21/jobmatch-bd`.
5. If you chose another project name, put its address in `CORS_ORIGINS` and `SITE_URL` in `.env`.
   Allow only your own `*.<name>.pages.dev`, never all of `*.pages.dev`.

## 8. Google sign-in

1. <https://console.cloud.google.com/> → **APIs & Services → OAuth consent screen**: External, app name "JobMatch BD",
   your support email, default scopes. **Publish** the app.
2. **Credentials → Create credentials → OAuth client ID → Web application.** Authorized JavaScript origins:
   `https://jobmatch-bd.pages.dev`, plus `http://localhost:5173` and `http://localhost` for local development.
3. Put the client ID in `GOOGLE_CLIENT_ID` (`.env`) and `VITE_GOOGLE_CLIENT_ID` (Cloudflare Pages). Redeploy both.

## 9. Backups

1. Oracle console → **Storage → Buckets → Create bucket** `jobmatch-backups` (Standard tier).
2. Bucket → **Lifecycle policy rules → Create rule**: delete objects older than **14 days**.
3. Bucket → **Pre-Authenticated Requests → Create**: target **Bucket**, access **Permit object writes**,
   expiry far in the future (e.g. 5 years; note the date). Copy the URL. It ends in `/o/`.
4. Put it in `.env` as `OCI_BACKUP_PAR_URL`. It can't read or list backups, but it could overwrite one with the
   same name, so keep `.env` private (`chmod 600`).
5. Test it: `./deploy/backup.sh`. The bucket now has `jobmatch-YYYY-MM-DD.dump.gz`.
6. Schedule it (02:15 in Dhaka):
   ```bash
   (crontab -l 2>/dev/null; echo '15 20 * * * cd /opt/jobmatch-bd && ./deploy/backup.sh >> /home/ubuntu/backup.log 2>&1') | crontab -
   ```
7. **Restore drill (once, before launch):** download a backup from the bucket, run `./deploy/restore.sh <file>`,
   and check that the site shows the same jobs.

## 10. Uptime alarm

GitHub repo → **Settings → Secrets and variables → Actions → Variables → New repository variable**:
`API_URL` = `https://jobmatch-bd.duckdns.org`. The **Uptime** workflow then checks it every 30 minutes,
and a failed run emails you. GitHub switches scheduled workflows off after 60 days without commits to the repo.
Check **Actions → Uptime** now and then, and re-enable it if needed.

## 11. Rebuild after a reclaim

If the VM is gone or stopped for good:
1. Steps 1 to 4 (new VM, Docker, point DuckDNS at the new IP, clone, the same `.env`, `docker compose up -d --build`).
   Keep a copy of `.env` somewhere safe for this.
2. Download the newest backup from the bucket and run `./deploy/restore.sh <file>`.
3. Re-add the cron line (step 9.6).

## 12. Updating

```bash
cd /opt/jobmatch-bd && git pull && docker compose up -d --build
```

Database changes are Alembic migrations, applied by the API as it starts. See [CHANGES.md](CHANGES.md) for what each release needs.

---

## Env cheat sheet

Server (`.env`, from `.env.example`): `API_DOMAIN`, `POSTGRES_PASSWORD`, `SITE_URL`, `CORS_ORIGINS`, `CONTACT_EMAIL`,
`ADMIN_KEY`, `RAPIDAPI_KEY`, `JSEARCH_EVERY_HOURS`, `WORKER_TICK_SECONDS`, `JOB_MAX_AGE_DAYS`, `JOB_MAX_POSTED_DAYS`, `GOOGLE_CLIENT_ID`,
`SMTP_*`, `MATCH_EMAIL_THRESHOLD`, `EMAIL_DAILY_CAP`, `LLM_API_KEY`, `LLM_BASE_URL`, `LLM_MODEL`,
`AI_IMPORTS_PER_DAY`, `AI_TAILORS_PER_DAY`, `AI_GLOBAL_DAILY_CAP`, `OCI_BACKUP_PAR_URL`.

Render adds: `BREVO_API_KEY` (email over HTTPS), `WEB_CONCURRENCY=1`, `DATABASE_URL` (Neon); GitHub: variable
`API_URL`, secret `ADMIN_KEY`.

Website (Cloudflare Pages): `VITE_API_URL`, `VITE_GOOGLE_CLIENT_ID`, `VITE_SOURCE_URL`.

Admin-only API calls send the `X-Admin-Key` header, e.g. a manual fetch:
`curl -X POST https://jobmatch-bd.duckdns.org/jobs/fetch -H "X-Admin-Key: $ADMIN_KEY"`.

Add a company's job board (only companies that publish a Greenhouse, Lever or Ashby board; the slug is the part of the
board's URL after the host, e.g. `jobs.lever.co/<slug>`):
`curl -X POST $API_URL/jobs/boards -H "X-Admin-Key: $ADMIN_KEY" -H "Content-Type: application/json" -d '{"kind":"lever","slug":"<slug>","company":"<Name>"}'`.
