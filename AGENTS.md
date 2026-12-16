# AGENTS.md

Instructions for AI coding agents (Claude Code, Codex, Cursor, Copilot…) and
new developers working on this repo. Read [CONTEXT.md](CONTEXT.md) for *what*
the product is and *why* it's built this way; this file is *how* to work on it.

## Project in one paragraph

JobMatch BD ranks tech jobs in Bangladesh against a job seeker's profile or
PDF CV and explains every score. **Backend:** FastAPI + SQLAlchemy in
`backend/`, with the NLP code in `backend/app/nlp/`. **Frontend:** React +
Vite + Tailwind in `frontend/`. **Production:** Cloudflare Pages (frontend); one Oracle
Always Free Arm VM with Docker Compose (Caddy, API, worker, Postgres). **Local:** SQLite.

## Commands

All backend commands run from `backend/` with Python **3.11**, the same as
the Docker image (`.python-version` is 3.11.9). The pinned spaCy 3.8.7 (3.8.5+ is the first with Arm Linux wheels) fails to install
on the newest Python versions (checked on 3.14).

| Task | Command |
|---|---|
| Install (full, with the embedding model) | `pip install -r requirements.txt` |
| Install (tests only, no embedding model) | `pip install -r requirements-dev.txt` |
| Create/upgrade the database | `alembic upgrade head` |
| Run the API | `uvicorn app.main:app --reload` → <http://localhost:8000/docs> |
| Load sample jobs | `curl -X POST http://localhost:8000/jobs/seed` |
| **Run tests** | `python -m pytest` |
| Frontend dev server | `cd frontend && npm install && npm run dev` → <http://localhost:5173> |
| Frontend build | `cd frontend && npm run build` |

CI (`.github/workflows/ci.yml`) runs `pytest` and `npm run build` on every push.

## Repo map

```
backend/app/
  main.py            app, CORS, startup: scraped-job purge + model preload thread
  compliance.py      purge_scraped_jobs(): removes jobs from the old scrapers
  config.py          every env var (read once at import)
  security.py        require_admin, require_profile_owner, profile + login tokens
  passwords.py       scrypt hash_password / verify_password
  accounts.py        email normalising, emailed link tokens, login limits, daily clean-up
  cvdoc.py           structured CV schema, cv_text, sync_profile (base CV → profile fields)
  cvimport.py        PDF/DOCX text, LLM structuring (only when cvparse can't read the file)
  cvparse.py         rules-based CV import: headings, entries, bullets, skills, contacts
  tailor.py          tailor a CV to a job: LLM proposal + guards against invented skills/numbers
  rank.py            tailoring without AI: BM25 + skill bonus reorder bullets, projects, skills
  rewrite_rules.py   per-bullet rewrite checks: closed synonyms, scope words, negations, numbers
  textdiff.py        word diff of an AI change, for the review list
  render/            CV as PDF (pdf.py: Typst, templates/cv.typ, bundled Inter font) or Word (docx.py)
  jobtext.py         job text from a URL: Greenhouse/Lever/Ashby APIs, blocklist, robots.txt, SSRF checks
  llm.py             OpenAI-compatible client (Groq); off without LLM_API_KEY
  google_auth.py     verify a Google ID token (google-auth)
  deadlines.py       open_jobs_filter(), deadline parsing, Bangladesh "today"
  models.py          Job, Profile, Shortlist, LoginToken, CVFile, EmailToken, LoginAttempt, SentEmail, FetchRun,
                     CVDocument, AIUsage, CompanyBoard
  schemas.py         Pydantic request/response models
  routers/           account (email/password), auth (Google sign-in), profile, cv, jobs, match, shortlist
  nlp/               skills_taxonomy, extractor (spaCy), embeddings, matcher, cv_parser
  fetchers/          jsearch, feeds (Himalayas, Remote OK, company boards), manager (dedupe + insert + alerts)
  worker.py          scheduler process: fetches + daily maintenance, state in fetch_runs
                     (on Render, GitHub Actions calls POST /jobs/run-scheduled instead)
  migrate.py         start-up migrations; stamps the pre-Alembic Neon database as 0001
  routers/site.py    public /stats (landing page numbers) and /about (operator details for the legal pages)
  notifications/     email digests; outbox.send_counted() for every email (daily cap)
  seed_data/         16 hand-written sample jobs
backend/alembic/     schema migrations (alembic upgrade head)
backend/tests/       pytest; conftest.py fakes the embedding model
backend/scripts/     manual network checks (not tests; they call real APIs)
backend/loadtest/    Locust script (design doc §9); run against staging only
frontend/src/
  api.js             every backend call; adds the X-Profile-Token header
  App.jsx            profile restore from localStorage, Google sign-in, tabs
  deadline.js        "Closes in 3 days" labels (Asia/Dhaka dates)
  components/        LandingPage, ProfileForm, JobFeed, JobCard, BrowseJobs, Shortlist,
                     GoogleSignInButton, DeadlineBadge, SavedCV, CVEditor, TailorPanel,
                     LandingSections, LegalPage (#/privacy, #/terms), SiteFooter
```

## Rules

### Security (the tests enforce these)

- **Any route with a profile id** (path or body) must check ownership:
  `profile: models.Profile = Depends(require_profile_owner)` for
  `/{profile_id}` routes, or `get_owned_profile(id, x_profile_token, db)` when
  the id is in the body. Never `db.get(models.Profile, id)` directly in a route.
- **Routes that change everyone's data or show internals** use
  `dependencies=[Depends(require_admin)]`.
- **A CV's bytes and text only leave through `GET /profile/{id}/cv`** (owner
  only). `CVFile.content` and `.text` are `deferred` so loading a profile
  doesn't load the PDF; keep it that way.
- **Never return `access_token_hash`, `password_hash`, `google_sub` or any token hash.**
  Plain login tokens are returned only by `/auth/google`, `/auth/verify`, `/auth/login` and `/auth/reset-password`.
- **Send email with `outbox.send_counted()`**, never `send_email` directly, so the daily cap holds.
- **Account answers must not reveal whether an email has an account** (login, forgot, resend). Sign-up's 409 is the one exception.
- **Sign-up needs `adult: true`** (18 or older, terms of use). The privacy policy (`LegalPage.jsx`) describes what is
  stored and who processes it: change it when you add data, a provider or a cookie.
- **An unconfirmed sign-up is only a claim** (`accounts.release_unverified_claim`): never adopt it, never trust its password.
  Confirming needs the emailed link and the sign-up password.
- **Job lists shown to users filter with `open_jobs_filter()`** (from
  `app/deadlines.py`) so closed jobs never appear. The shortlist is the
  exception: it keeps closed jobs on purpose.
- **Tests never call the LLM:** monkeypatch `llm.chat_json` and `llm.available` (see `tests/test_cv_import.py`).
  AI runs only with the user's `ai_consent_at` and within the `AIUsage` quotas.
- **Tests never fetch URLs:** `tests/test_jobtext.py` fakes DNS and puts an `httpx.MockTransport` in `jobtext._transport`.
- **Server-side fetches of user URLs go through `jobtext`** (SSRF checks). Never `httpx.get(user_url)` directly.
- **Tailoring never changes employers, titles, dates or degrees**, and never adds a skill or number the base CV lacks
  (`app/tailor.py`); `tests/test_tailor.py` pins each guard. A rewritten bullet must also pass
  `rewrite_rules.rewrite_problems` (`tests/test_rewrite_rules.py`). Code adapted from roybipro/resume-tailor
  keeps its MIT notice (`THIRD_PARTY_NOTICES.md`).
- **Tests never call Google:** monkeypatch `auth.verify_google_credential`
  (see `tests/test_google_auth.py`).
- Compare secrets with `secrets.compare_digest` on **bytes**. On `str` it
  raises for non-ASCII input, which turns a 403 into a 500.
- **Don't commit** `.env`, `*.db`, or real keys. `.env.example` lists every
  variable with an empty or safe value.

### Code

- **Never import `fastembed` at module level.** The
  import takes several seconds, and the API should answer before that.
  `embeddings._get_model()` imports lazily; keep it that way.
- **Changing the schema:** change `models.py`, then from `backend/` run
  `alembic revision --autogenerate -m "<what>"`, read the generated file
  (give new columns on existing tables a `server_default`), and commit it.
  Production runs `alembic upgrade head` before the server starts;
  `tests/test_migrations.py` checks the migrations match the models.
- In `routers/match.py`, `/debug/self-check` must stay **above**
  `/{profile_id}`, because routes match in order.
- Scoring weights live in `nlp/matcher.py` `WEIGHTS` and must add up to 1
  (a test checks this). New skills go in `nlp/skills_taxonomy.py` with their
  aliases.
- Keep `click>=8.1,<9` in both requirements files. spaCy 3.8 imports it, and
  without it skill extraction silently returns nothing (CHANGES.md step 1).
- Match the existing style: type hints, docstrings that explain *why*, small
  functions. Frontend: function components, Tailwind classes, all HTTP in
  `api.js`.

### Tests

- Every change ships with tests. Security fixes get a test that **fails on
  the old code** first.
- Tests must not hit the network: fake `fetch_and_store` (see
  `tests/test_admin.py`) and never call the real fetchers.
- The embedding model is replaced by `fake_embed` in `conftest.py`. Don't
  add tests that need the real model; CI doesn't install it.

### Definition of done

1. `python -m pytest` passes and `npm run build` works.
2. Tried to break it: wrong input, wrong user, missing header, odd bytes.
3. A new step in **CHANGES.md**: why, what changed (file table), tested, learn.
4. README / DEPLOY.md / `.env.example` (root and `backend/`) / `docker-compose.yml` updated if behaviour
   or env vars changed.
5. A commit message in plain English saying what changed and why.

## Gotchas

- **Server:** Oracle's Ubuntu images block ports 80/443 in iptables as well as in the
  security list (DEPLOY.md step 1). Only the `api` container runs migrations;
  the `worker` waits for it to be healthy.
- **CORS** errors appear in the browser as a bare "Failed to fetch". Check
  `CORS_ORIGINS` (startup logs print the parsed list).
- **Job sources:** only official APIs whose terms allow this use (design doc §6). Each feed's terms are summarised
  at the top of `fetchers/feeds.py`; job cards must keep the "via <source>" link (`attribution()` in `jobmeta.js`).
  Never add schema.org `JobPosting` markup or any feed that passes jobs on.
  Never add a scraper or a browser-like User-Agent; use `config.USER_AGENT`.
- **Windows:** `cp` in the README is for bash/PowerShell; in cmd use `copy`.
