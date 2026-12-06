# Compliance and Hosting Implementation Plan (plan 1 of 6)

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Remove every source that breaks a third party's terms, license the code under AGPL-3.0, and move the app
from Render, Neon and Vercel to one Oracle Always Free VM running Docker Compose, with the frontend on Cloudflare Pages.

**Architecture:** The FastAPI app stays as it is and gains a `worker` process that replaces the GitHub Actions refresh.
Postgres runs in Docker on the VM, Caddy terminates HTTPS, and Alembic owns the schema.
Phases 1 and 2 of the design doc are in this plan. Accounts, CV editor, tailoring, new sources and the landing page are plans 2 to 6.

**Tech Stack:** Python 3.11, FastAPI, SQLAlchemy 2, Alembic, Postgres 16, Docker Compose, Caddy 2, Cloudflare Pages, GitHub Actions.

**Spec:** `docs/superpowers/specs/2026-12-06-product-launch-design.md`

## Global Constraints

- Follow every third party's terms. No scraping and no faked browser User-Agent (spec §2, §6).
- Outgoing HTTP requests send `User-Agent: JobMatchBD/1.0 (+<SITE_URL>/about)` (spec §6.3).
- Zero hosting cost. Nothing may start billing without the owner choosing it (spec §2).
- Oracle A1 Always Free is 2 OCPU / 12 GB. Never inflate usage to avoid idle reclaim (spec §4, §5).
- Images must run on `linux/arm64` (spec §5).
- License: GNU AGPL-3.0, the unmodified official text. The site links to its source code (spec §7.5).
- `CONTACT_EMAIL` is read from the environment and never committed (spec §13).
- AGENTS.md rules still apply: ownership checks, `open_jobs_filter()` on user-facing job lists,
  no network in tests, no module-level `fastembed` import, `click>=8.1,<9` in both requirements files,
  and a CHANGES.md step for every change.
- Commits: plain English, no AI attribution lines (owner's standing rule).

## Review Focus

1. **A tracker row pointing to a scraped LinkedIn job.** The user still sees title, company and link in their tracker,
   and the job never appears in Browse, Matches, Insights or alerts. Test in Task 2.
2. **The purge runs twice** (every API start). The second run changes nothing and doesn't fail. Test in Task 2.
3. **An existing production database (from Neon) meets Alembic.** `alembic stamp head` after restore,
   then `alembic upgrade head` is a no-op. Covered by the Task 4 migration test and the Task 7 runbook.
4. **The worker restarts often** (deploys, crashes). JSearch is still called at most once per `JSEARCH_EVERY_HOURS`,
   because the last run is read from the database, not memory. Test in Task 5.
5. **A visitor presses the old "Fetch more jobs" button**, or calls `POST /jobs/fetch` without the admin key.
   They get 403, and the RapidAPI quota is untouched. Test in Task 5.

---

## File map

| File | Responsibility |
|---|---|
| `backend/app/fetchers/manager.py` | Fetch, dedupe, insert; now JSearch only, sets `Job.source`; new `daily_maintenance()` |
| `backend/app/compliance.py` (new) | `purge_scraped_jobs()`: removes or strips LinkedIn/BDjobs rows |
| `backend/app/worker.py` (new) | The scheduler loop that replaces `refresh-jobs.yml` |
| `backend/app/models.py` | `Job.source`, new `FetchRun` |
| `backend/alembic/`, `backend/alembic.ini` (new) | Schema migrations; baseline = models after Task 2 |
| `backend/Dockerfile`, `docker-compose.yml`, `deploy/Caddyfile` | Containers for api, worker, postgres, caddy |
| `deploy/backup.sh`, `deploy/restore.sh` (new) | Nightly dump to Oracle Object Storage, restore |
| `.github/workflows/uptime.yml` (new) | Health ping every 30 min |
| `LICENSE` (new) | AGPL-3.0 text |
| Docs | DEPLOY.md rewritten; README, AGENTS, CONTEXT, CHANGES, `.env.example` updated; `render.yaml`, `frontend/vercel.json`, `refresh-jobs.yml` deleted |

---

### Task 1: Remove the LinkedIn and BDjobs scrapers

**Files:**
- Delete: `backend/app/fetchers/linkedin.py`, `backend/app/fetchers/bdjobs.py`, `backend/scripts/check_linkedin_scrape.py`, `backend/tests/test_linkedin_details.py`
- Modify: `backend/app/fetchers/manager.py` (module docstring, imports, `VALID_SOURCES`, the LinkedIn and BDjobs blocks, `_add_linkedin_details`)
- Modify: `backend/app/routers/jobs.py:115-140` (source validation and docstring)
- Modify: `backend/app/config.py` (remove `MAX_LINKEDIN_DETAILS`; add `SITE_URL`, `USER_AGENT`)
- Modify: `backend/app/fetchers/jsearch.py` (send `USER_AGENT`)
- Modify: `backend/tests/test_applications.py:175-190`, `backend/tests/test_deadlines.py:150-175` (fake `fetch_jsearch_jobs` instead of `fetch_linkedin_jobs`)
- Test: `backend/tests/test_compliance.py` (new)

**Interfaces:**
- Produces: `manager.VALID_SOURCES == {"jsearch"}`; `config.USER_AGENT: str`; `config.SITE_URL: str` (env `SITE_URL`, default `"http://localhost:5173"`).
- `manager` imports `fetch_jsearch_jobs` at module level (`from app.fetchers.jsearch import fetch_jsearch_jobs`), so tests can monkeypatch `manager.fetch_jsearch_jobs`.

- [ ] **Step 1: Write the failing tests** in `backend/tests/test_compliance.py`

```python
from pathlib import Path
from app.fetchers import manager
from app import config

FETCHERS = Path(manager.__file__).parent

def test_scraper_modules_are_gone():
    assert not (FETCHERS / "linkedin.py").exists()
    assert not (FETCHERS / "bdjobs.py").exists()

def test_only_licensed_sources():
    assert manager.VALID_SOURCES == {"jsearch"}

def test_fetch_rejects_scraper_sources(client):
    for source in ("linkedin", "bdjobs"):
        r = client.post(f"/jobs/fetch?source={source}", headers=ADMIN_HEADERS)
        assert r.status_code == 400

def test_user_agent_is_honest():
    assert config.USER_AGENT.startswith("JobMatchBD/1.0 (+")
    assert "Mozilla" not in config.USER_AGENT
```
(`ADMIN_HEADERS` comes from `conftest`.)

- [ ] **Step 2: Run them and see them fail.** Run `cd backend && python -m pytest tests/test_compliance.py -v`. Expected: 4 failures.

- [ ] **Step 3: Delete the four files.** In `manager.py`, remove the LinkedIn and BDjobs branches and `_add_linkedin_details`, and set `VALID_SOURCES = {"jsearch"}`.
  In `jobs.py`, validate with `if source and source not in VALID_SOURCES` (import it from manager), and the 400 detail becomes `"source must be 'jsearch' or omitted."`.
  In `config.py`, add `SITE_URL = os.getenv("SITE_URL", "http://localhost:5173").rstrip("/")` and `USER_AGENT = f"JobMatchBD/1.0 (+{SITE_URL}/about)"`.
  Pass `headers={"User-Agent": USER_AGENT, ...}` in jsearch's client. Repoint the two existing tests to `manager.fetch_jsearch_jobs` and `source="jsearch"`.

- [ ] **Step 4: Run the full suite.** Run `python -m pytest`. Expected: all pass. `test_linkedin_details.py` is gone, so the total drops by its count.

- [ ] **Step 5: Commit**: "Remove the LinkedIn and BDjobs scrapers: they break those sites' terms".

---

### Task 2: `Job.source` and purge of scraped jobs

**Files:**
- Modify: `backend/app/models.py` (`Job.source`)
- Modify: `backend/app/main.py` (`_ensure_schema` adds `jobs.source VARCHAR(40) DEFAULT ''`; startup calls the purge)
- Modify: `backend/app/fetchers/manager.py` (store `source_name` in `Job.source` instead of discarding it)
- Modify: `backend/app/routers/jobs.py` (`/jobs/seed` sets `source="seed"`)
- Modify: `backend/app/deadlines.py` (`open_jobs_filter` also requires `Job.source != "legacy"`)
- Create: `backend/app/compliance.py`
- Test: `backend/tests/test_compliance.py`

**Interfaces:**
- Produces: `models.Job.source: Mapped[str]` (`String(40)`, default `""`, indexed). Values in this plan: `"jsearch"`, `"seed"`, `"legacy"`.
- Produces: `compliance.purge_scraped_jobs(db: Session) -> dict` returning `{"deleted": int, "stripped": int}`.
  "Scraped" means `source_url` contains `linkedin.com` or `bdjobs.com`, and `source != "legacy"`.
  If a `Shortlist` row points to the job: `description=""`, `embedding=None`, `embedding_key=None`, `source="legacy"`. Otherwise delete the row.
- `open_jobs_filter()` keeps its signature.

- [ ] **Step 1: Write the failing tests**

```python
def test_purge_deletes_unreferenced_and_strips_tracked(db):
    free = Job(title="A", company="X", description="scraped text",
               source_url="https://bd.linkedin.com/jobs/view/1")
    tracked = Job(title="B", company="Y", description="scraped text",
                  source_url="https://jobs.bdjobs.com/details.asp?id=2")
    ok = Job(title="C", company="Z", description="api text", source="jsearch",
             source_url="https://example.com/job")
    # add the three jobs, plus a Shortlist row (status "applied") pointing to `tracked`
    result = purge_scraped_jobs(db)
    assert result == {"deleted": 1, "stripped": 1}
    assert db.get(Job, tracked.id).description == ""
    assert db.get(Job, tracked.id).source == "legacy"
    assert db.get(Job, ok.id).description == "api text"
    assert purge_scraped_jobs(db) == {"deleted": 0, "stripped": 0}   # idempotent

def test_legacy_jobs_hidden_from_lists_but_kept_in_tracker(client, db):
    # a profile with a shortlist entry on a legacy job
    # GET /jobs and GET /match/{id} do not include it; GET /shortlist/{id} does, with title and source_url
```
(Use the existing `db` and profile helpers in `conftest.py`, or the same setup as `test_applications.py`.)

- [ ] **Step 2: Run** `python -m pytest tests/test_compliance.py -v`. Expected: the new tests fail (`ImportError` for `compliance`).

- [ ] **Step 3: Implement** the column, the `_ensure_schema` entry, `purge_scraped_jobs`, the `open_jobs_filter` condition,
  `source` on insert and seed, and the startup call: `purge_scraped_jobs(SessionLocal())` inside the same `try` as `_ensure_schema()`,
  logging the result, and closing the session.

- [ ] **Step 4: Run** `python -m pytest`. Expected: all pass.

- [ ] **Step 5: Commit**: "Record each job's source and strip scraped LinkedIn/BDjobs jobs, keeping users' tracker records".

---

### Task 3: AGPL-3.0 license and source link

**Files:**
- Create: `LICENSE`
- Modify: `README.md` (License section), `frontend/src/App.jsx` (footer)
- Modify: `frontend/.env.example` (`VITE_SOURCE_URL=https://github.com/DURJOYSAHA21/jobmatch-bd`)

- [ ] **Step 1: Fetch the official text.** Run `curl -fsSL https://www.gnu.org/licenses/agpl-3.0.txt -o LICENSE`, then `head -3 LICENSE`.
  Expected: `GNU AFFERO GENERAL PUBLIC LICENSE` / `Version 3, 19 November 2007`. Do not edit the text.
- [ ] **Step 2: README.** Replace any license line with: "Licensed under the GNU Affero General Public License v3.0 (see LICENSE). If you run a modified version as a network service, you must offer its source code to its users."
- [ ] **Step 3: Footer.** Add a footer to `App.jsx`, shown on every screen: `Source code (AGPL-3.0)`, linking to `import.meta.env.VITE_SOURCE_URL`. Hide the link when that value is empty.
- [ ] **Step 4: Verify** with `cd frontend && npm test && npm run build`. Expected: both succeed.
- [ ] **Step 5: Commit**: "License the project under AGPL-3.0 and link the source code from the site".

---

### Task 4: Alembic owns the schema

**Files:**
- Create: `backend/alembic.ini`, `backend/alembic/env.py`, `backend/alembic/versions/0001_baseline.py`
- Modify: `backend/app/main.py` (delete `_ensure_schema` and `_add_missing_columns`; startup only runs the purge)
- Modify: `backend/requirements.txt`, `backend/requirements-dev.txt` (`alembic==1.14.0`)
- Modify: `AGENTS.md` ("Adding a database column" rule)
- Test: `backend/tests/test_migrations.py` (new)

**Interfaces:**
- `alembic/env.py` reads the URL from `app.config.DATABASE_URL` and uses `target_metadata = app.database.Base.metadata`.
- Baseline `0001_baseline` creates every table and index of the models as they are after Task 2,
  including `ix_profiles_google_sub` (unique) and `jobs.source`. Generate it with `alembic revision --autogenerate` against an empty SQLite file, then review it by hand.
- Tests keep using `Base.metadata.create_all` (`conftest.py` doesn't change).

- [ ] **Step 1: Write the failing test** `test_migrations.py`

```python
def test_baseline_matches_models(tmp_path):
    url = f"sqlite:///{(tmp_path / 'm.db').as_posix()}"
    cfg = Config(str(BACKEND / "alembic.ini")); cfg.set_main_option("sqlalchemy.url", url)
    command.upgrade(cfg, "head")
    insp = inspect(create_engine(url))
    for table in Base.metadata.sorted_tables:
        cols = {c["name"] for c in insp.get_columns(table.name)}
        assert cols == {c.name for c in table.columns}, table.name
```
`env.py` must prefer `sqlalchemy.url` from the config when it is set, so the test can point it at a temp file.

- [ ] **Step 2: Run** `python -m pytest tests/test_migrations.py -v`. Expected: FAIL (no `alembic.ini`).
- [ ] **Step 3: Implement** the Alembic files and the baseline, remove `_ensure_schema`, and update AGENTS.md.
  The rule now reads: "change `models.py`, then `alembic revision --autogenerate -m '<what>'`, review the file, and commit it.
  Production runs `alembic upgrade head` on start."
- [ ] **Step 4: Run** `python -m pytest`. Expected: all pass.
- [ ] **Step 5: Commit**: "Manage the schema with Alembic instead of ALTERs at startup".

---

### Task 5: Worker replaces the GitHub Actions refresh; fetching becomes admin-only

**Files:**
- Modify: `backend/app/models.py` (`FetchRun`); new Alembic revision `0002_fetch_runs`
- Modify: `backend/app/fetchers/manager.py` (split out `daily_maintenance`)
- Create: `backend/app/worker.py`
- Modify: `backend/app/routers/jobs.py` (`POST /jobs/fetch` gets `dependencies=[Depends(require_admin)]`; delete the cooldown code and `FETCH_COOLDOWN_MINUTES`)
- Modify: `frontend/src/components/JobFeed.jsx`, `frontend/src/api.js` (remove the fetch button and `fetchJobs`)
- Delete: `.github/workflows/refresh-jobs.yml`
- Modify: `backend/app/config.py` (`JSEARCH_EVERY_HOURS` default 72, `WORKER_TICK_SECONDS` default 3600)
- Test: `backend/tests/test_worker.py` (new); update any test that relied on the visitor cooldown (`test_admin.py`)

**Interfaces:**
- `models.FetchRun`: `id`, `source: str(40)` (indexed), `started_at: datetime`, `finished_at: datetime | None`, `result: Text` (JSON summary), `error: Text` (default `""`).
- `manager.daily_maintenance(db: Session) -> dict` returns `{"reminders": ..., "embedded": int}`, and is what the "no results" branch of `fetch_and_store` already does.
- `worker.is_due(last_started: datetime | None, every_hours: float, now: datetime) -> bool`
- `worker.run_once(db: Session, now: datetime) -> list[str]` returns the names it ran, from `{"jsearch", "maintenance"}`.
  jsearch every `JSEARCH_EVERY_HOURS`, maintenance every 24 h. Each run writes one `FetchRun` row and records `error` on an exception, without raising.
  jsearch is skipped (not recorded) when `RAPIDAPI_KEY` is empty.
- `python -m app.worker` loops: `run_once`, then sleep `WORKER_TICK_SECONDS`, forever, with a fresh session per tick.

- [ ] **Step 1: Write the failing tests**

```python
def test_is_due():
    now = datetime(2026, 12, 6, 12)
    assert is_due(None, 72, now)
    assert not is_due(now - timedelta(hours=71), 72, now)
    assert is_due(now - timedelta(hours=72), 72, now)

def test_run_once_survives_restart(db, monkeypatch):
    calls = []
    async def fake_fetch(db, source=None): calls.append(source); return {"status": "ok"}
    monkeypatch.setattr(worker, "fetch_and_store", fake_fetch)
    monkeypatch.setattr(worker, "daily_maintenance", lambda db: {"embedded": 0})
    monkeypatch.setattr(worker, "RAPIDAPI_KEY", "k")
    now = datetime(2026, 12, 6, 12)
    assert set(run_once(db, now)) == {"jsearch", "maintenance"}
    assert run_once(db, now + timedelta(hours=1)) == []        # state is in the DB, not memory
    assert calls == ["jsearch"]

def test_run_once_records_errors(db, monkeypatch):
    # fake_fetch raises RuntimeError("boom"); run_once returns normally and the FetchRun row has error containing "boom"

def test_public_fetch_is_forbidden(client):
    assert client.post("/jobs/fetch").status_code == 403
```
(Make `daily_maintenance` async if `_save_job_embeddings` stays async, and match the fake to it.)

- [ ] **Step 2: Run** `python -m pytest tests/test_worker.py -v`. Expected: FAIL (`ModuleNotFoundError: app.worker`).
- [ ] **Step 3: Implement** the model, revision `0002`, `daily_maintenance`, `worker.py`, the admin-only route, the frontend removal, and delete the workflow.
- [ ] **Step 4: Run** `python -m pytest`, then `cd ../frontend && npm test && npm run build`. Expected: all pass.
- [ ] **Step 5: Commit**: "Run fetches from a worker process with its schedule in the database; make manual fetches admin-only".

---

### Task 6: Containers for the Oracle VM

**Files:**
- Modify: `backend/Dockerfile`
- Create: `backend/docker-entrypoint.sh`, `docker-compose.yml` (repo root), `deploy/Caddyfile`, `.env.example` (repo root, for compose)
- Modify: `backend/app/config.py` (default CORS origins: replace `https://*.vercel.app` with `https://jobmatch-bd.pages.dev,https://*.jobmatch-bd.pages.dev`)
- Delete: `render.yaml`, `frontend/vercel.json`

**Interfaces and fixed values:**
- Dockerfile: `python:3.11-slim`; `ENV FASTEMBED_CACHE_PATH=/opt/fastembed`; at build, download the model with
  `python -c "from fastembed import TextEmbedding; TextEmbedding('sentence-transformers/all-MiniLM-L6-v2')"`;
  run as a non-root user; `ENTRYPOINT ["./docker-entrypoint.sh"]`.
  Check that fastembed honours `FASTEMBED_CACHE_PATH` (the container must not download at runtime: run it with `--network none` once to prove it).
- `docker-entrypoint.sh`: `alembic upgrade head`, then `exec "$@"`. The default `CMD` is `uvicorn app.main:app --host 0.0.0.0 --port 8000 --workers 2 --proxy-headers --forwarded-allow-ips='*'`.
- Compose services:
  - `postgres`: `postgres:16-alpine`, volume `pgdata`, `pg_isready` healthcheck, no published port.
  - `api`: build `./backend`, `env_file: .env`, `DATABASE_URL=postgresql+psycopg2://jobmatch:${POSTGRES_PASSWORD}@postgres:5432/jobmatch`, depends on postgres healthy, `restart: unless-stopped`.
  - `worker`: same image, `command: ["python", "-m", "app.worker"]`, same env.
  - `caddy`: `caddy:2-alpine`, ports `80:80` and `443:443`, mounts `deploy/Caddyfile`, volumes `caddy_data` and `caddy_config`.
- Caddyfile: `{$API_DOMAIN} { encode gzip; request_body { max_size 5MB }; reverse_proxy api:8000 }`.
- Root `.env.example` lists `API_DOMAIN`, `POSTGRES_PASSWORD`, `SITE_URL`, `CORS_ORIGINS`, `CONTACT_EMAIL`, `ADMIN_KEY`, `RAPIDAPI_KEY`, `GOOGLE_CLIENT_ID`, the `SMTP_*` variables (Gmail values: `smtp.gmail.com`, `587`, TLS on), `JSEARCH_EVERY_HOURS`, `JOB_MAX_AGE_DAYS`. All values are empty or safe.

- [ ] **Step 1: Validate the compose file** with `docker compose config -q`. Expected: no output, exit 0.
- [ ] **Step 2: Build for arm64** with `docker buildx build --platform linux/arm64 -t jobmatch-api ./backend`. Expected: success.
  Building on an x86 laptop needs QEMU (`docker run --privileged --rm tonistiigi/binfmt --install arm64`).
- [ ] **Step 3: Smoke test locally.** Use a `.env` with `API_DOMAIN=localhost`, then run `docker compose up -d --build`
  and `curl -k https://localhost/`. Expected: `{"status":"ok",...}`.
  Then `docker compose logs worker` shows one maintenance run, and `docker compose exec postgres psql -U jobmatch -c "select source from fetch_runs"` shows it.
- [ ] **Step 4: Run** `python -m pytest`. Expected: all pass. This covers the CORS default change, if a test pins the old default.
- [ ] **Step 5: Commit**: "Package the API, worker, Postgres and Caddy with Docker Compose for an arm64 VM".

---

### Task 7: Backups, uptime check and the deploy runbook

**Files:**
- Create: `deploy/backup.sh`, `deploy/restore.sh`, `.github/workflows/uptime.yml`
- Rewrite: `DEPLOY.md`
- Modify: `README.md`, `CONTEXT.md` (architecture, current state, known limitations), `AGENTS.md` (production line, gotchas: no more cold starts; Oracle iptables), `CHANGES.md` (one step for this plan)

**Fixed values:**
- `backup.sh`: `docker compose exec -T postgres pg_dump -U jobmatch -Fc jobmatch | gzip` to `jobmatch-$(date -u +%F).dump.gz`,
  then upload with `curl -fsS -T <file> "$OCI_BACKUP_PAR_URL<file>"`, where `OCI_BACKUP_PAR_URL` is a write-only pre-authenticated request for the bucket, kept in `.env`.
  Delete the local file after a successful upload. A non-zero exit on any failure (`set -euo pipefail`).
  Retention of 14 days is a lifecycle rule on the bucket, set in the console (DEPLOY.md says how).
- Cron on the VM: `15 20 * * * cd /opt/jobmatch-bd && ./deploy/backup.sh >> /var/log/jobmatch-backup.log 2>&1` (20:15 UTC is 02:15 Dhaka).
- `restore.sh <file>`: `gunzip -c` piped into `pg_restore --clean --if-exists -U jobmatch -d jobmatch`, then `docker compose exec api alembic stamp head` only if the dump has no `alembic_version` table.
- `uptime.yml`: `schedule: cron "*/30 * * * *"` plus `workflow_dispatch`; `curl -fsS --max-time 30 "$API_URL/"`, where `API_URL` is a repository variable. A failed run emails the owner (GitHub's default for scheduled workflows).
- DEPLOY.md sections, in order:
  1. Create the VM: A1 Flex, 2 OCPU, 12 GB, Ubuntu 24.04; open 80/443 in the security list **and** in the instance's iptables (Oracle's Ubuntu images block them by default).
  2. Install Docker.
  3. DuckDNS subdomain pointing at the VM's public IP.
  4. Clone the repo, fill `.env`, `docker compose up -d --build`.
  5. Migrate from Neon: `pg_dump` from Neon, `restore.sh`, then `alembic stamp head`.
  6. Gmail: a dedicated account, 2-step verification, an app password in `SMTP_PASSWORD`.
  7. Cloudflare Pages: root `frontend`, build `npm run build`, output `dist`, env `VITE_API_URL`, `VITE_GOOGLE_CLIENT_ID`, `VITE_SOURCE_URL`.
  8. Google OAuth: add the pages.dev origin.
  9. Bucket, pre-authenticated request and lifecycle rule; the cron line.
  10. The uptime workflow variable.
  11. **Rebuild after idle reclaim**: steps 1 to 4 plus `restore.sh` of the newest backup.
  12. Updating: `git pull && docker compose up -d --build`.

- [ ] **Step 1: Write the scripts and the workflow.** Run `bash -n deploy/backup.sh deploy/restore.sh`. Expected: no output.
- [ ] **Step 2: Test the restore locally.** With the Task 6 stack running and seed jobs loaded (`curl -k -X POST https://localhost/jobs/seed`),
  run `backup.sh` with `OCI_BACKUP_PAR_URL` pointing at a local `python -m http.server`-style PUT sink, or skip the upload step with `BACKUP_SKIP_UPLOAD=1`, which the script honours.
  Then `docker compose down -v && docker compose up -d` and `restore.sh <file>`.
  Expected: `select count(*) from jobs` equals the count before.
- [ ] **Step 3: Write the docs** listed above, and one CHANGES.md step covering Tasks 1 to 7 (why, file table, tested, learned).
- [ ] **Step 4: Run** `python -m pytest`, then `cd ../frontend && npm test && npm run build`. Expected: all pass.
- [ ] **Step 5: Commit**: "Add nightly backups, an uptime check and the Oracle deploy runbook".

---

## Owner actions after this plan (not code)

The owner does these by following DEPLOY.md: create the Oracle VM, DuckDNS name, dedicated Gmail app password,
Oracle bucket and pre-authenticated request, Cloudflare Pages project and the GitHub `API_URL` variable.
Then run one real restore drill before launch.
