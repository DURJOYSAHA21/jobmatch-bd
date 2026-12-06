# JobMatch BD: NLP Job Matching for Bangladesh

[![CI](https://github.com/DURJOYSAHA21/jobmatch-bd/actions/workflows/ci.yml/badge.svg)](https://github.com/DURJOYSAHA21/jobmatch-bd/actions/workflows/ci.yml)

Upload your CV (or fill in a short profile), and JobMatch BD ranks tech jobs
in Bangladesh against it. Each result shows **why** it matched: which of
your skills it asks for, which ones you're missing, and a score breakdown.

It combines **semantic similarity** (sentence embeddings, so "neural networks"
can match "deep learning") with **structured matching** of skills, education,
experience and location.

**Live demo: <https://jobmatch-bd.vercel.app>**
The API runs on Render's free plan, so the first request after a quiet period
can take about a minute while the server wakes up.

![Ranked job matches](docs/screenshots/02-matches.png)

---

## Features

- **CV upload:** extracts the text from a PDF CV and pulls out your skills
  automatically. The CV is saved to your profile (in the database), so you
  can download or remove it later, from any device you sign in on
- **Ranked matches:** every job gets a 0–100 score from 5 weighted signals
- **Explanations:** matched skills, missing skills, a one-line summary and a per-signal breakdown
- **Live job data:** fetches current tech postings in Bangladesh (see [Data sources](#data-sources))
- **Browse and search:** all jobs, searchable by title, company, location or skill
- **Filters:** city, remote / hybrid / on-site, job type (full-time, part-time,
  contract, internship), years of experience, posting age and (on Matches)
  minimum match score. Work mode, type and experience are read from the job
  text, so jobs that don't say are left out only when a filter needs them to
- **Saved filters:** one set per profile; the new-jobs email follows it too
- **Application tracker:** shortlist jobs, then "Mark as applied" after
  applying on the job's site. Track each one through Applied → Interview →
  Offer / Rejected with notes and a next step with a date; the board shows
  "Tomorrow: Technical interview" or "Applied 16 days ago, no news: follow up?"
- **Reminder emails (optional):** with an alert email on the profile, the day
  before and the day of a next step, and 14 days after applying with no update
- **Market insights:** most wanted skills (marked when they're on your
  profile), cities, remote vs office, job types and experience asked for
- **Full LinkedIn descriptions:** search results only show title, company and
  location, so each fetch also reads the job's public page for the full text
  and "Employment type", which matching and filters then use
- **Email alerts (optional):** when new jobs arrive, profiles with an email
  address get a digest of jobs scoring at least 50
- **Sign in with Google (optional):** your profile and shortlist are saved to
  your Google account, so they're there on any device and survive clearing
  browser data
- **Private profiles without sign-up:** you can still skip sign-in; each
  profile then gets a secret token, so only the browser that created it can
  open it
- **Closed jobs are hidden:** jobs whose deadline has passed drop out of
  Matches, All Jobs and email alerts; open ones show "Closes in 3 days"
- **Light and dark mode:** follows the phone or computer setting on the first
  visit; the ☀/☾ switch in the top bar remembers your choice
- **Cards or list:** full job cards (score ring, quick facts, skills, one-line
  reason, "Apply on LinkedIn") or a one-line-per-job list for fast scanning

## Screenshots

| Landing page: upload a CV | Score breakdown for one job |
|---|---|
| ![Landing](docs/screenshots/01-landing.png) | ![Breakdown](docs/screenshots/03-score-breakdown.png) |
| **Matches as cards (light mode)** | **Matches as a list (dark mode)** |
| ![Matches as cards](docs/screenshots/02-matches.png) | ![Matches as a list](docs/screenshots/05-matches-list-dark.png) |
| **Application tracker** | **Market insights (dark mode)** |
| ![Applications](docs/screenshots/06-applications.png) | ![Insights](docs/screenshots/07-insights-dark.png) |
| **All jobs, searchable** | |
| ![All jobs](docs/screenshots/04-all-jobs.png) | |

## How matching works

For each (profile, job) pair, `backend/app/nlp/matcher.py` computes five
scores from 0 to 100 and adds them up with these weights:

| Signal | Weight | How it's measured |
|---|---|---|
| Skill overlap | 35 % | skills found in your profile vs. skills found in the job, using a taxonomy of ~55 tech skills and their aliases |
| Semantic similarity | 30 % | cosine similarity between embeddings of your whole profile and the job description (`all-MiniLM-L6-v2`) |
| Location | 15 % | same city, remote, or partial match |
| Education | 10 % | whether your degree (e.g. "CSE") appears in the posting |
| Experience | 10 % | seniority keywords (intern, junior, mid, senior, lead) in the job vs. your profile |

**Skill extraction** uses spaCy's `PhraseMatcher` with a hand-made taxonomy
(`skills_taxonomy.py`) instead of a trained model. It needs no model
download, handles multi-word skills like "machine learning", and maps
aliases ("JS" → JavaScript) to one name.

**Explanations** are built from the matched and missing skill lists, not
generated by an LLM. They're deterministic, free to run, and always match
the score.

## Tech stack

| Layer | Tech |
|---|---|
| Backend | Python 3.11, FastAPI, SQLAlchemy, Pydantic |
| NLP | fastembed (`all-MiniLM-L6-v2` on ONNX Runtime), spaCy `PhraseMatcher`, pdfplumber |
| Job fetching | httpx, BeautifulSoup |
| Database | PostgreSQL in production (Neon); SQLite file for local development |
| Frontend | React, Vite, Tailwind CSS |
| Hosting | Vercel (frontend), Render (API), Neon (database) |

## Architecture

```mermaid
flowchart LR
    U[Browser<br/>React + Vite] -->|REST| A[FastAPI]
    A --> N[NLP core<br/>skill extraction,<br/>embeddings, scoring]
    A --> D[(PostgreSQL / SQLite)]
    F[Job fetchers<br/>LinkedIn, JSearch, BDjobs] --> A
    A --> E[Email alerts<br/>SMTP]
```

Fetching jobs is kept separate from matching, so a data source can be added
or replaced without touching the NLP code.

## Run it locally

You need **Python 3.11** and **Node.js 18+**. No database setup is needed:
without `DATABASE_URL`, the backend creates a SQLite file (`jobmatch.db`).

```bash
# 1. Backend: http://localhost:8000 (API docs at /docs)
cd backend
python -m venv venv
venv\Scripts\activate          # macOS/Linux: source venv/bin/activate
pip install -r requirements.txt
cp .env.example .env           # the defaults work locally
uvicorn app.main:app --reload

# 2. Load the 16 sample jobs (or click "Load sample jobs instead" in the app)
curl -X POST http://localhost:8000/jobs/seed

# 3. Frontend: http://localhost:5173 (in a second terminal)
cd frontend
npm install
cp .env.example .env           # points at localhost:8000
npm run dev
```

The first match request takes a few seconds while the embedding model
(~80 MB) downloads. It is cached after that.

The model runs on ONNX Runtime (fastembed) instead of PyTorch, so the API
fits in the 512 MB of Render's free plan.

## Tests

```bash
cd backend
pip install -r requirements-dev.txt   # no embedding model needed
python -m pytest
```

192 tests cover skill extraction, every scoring signal, the API flow, admin
protection, profile privacy, Google sign-in, job deadlines, CV storage, JSearch
parsing, LinkedIn job pages, job facts, filters, the application tracker and
reminders, and insights (Google is
faked, never called). They use a throwaway SQLite database and
replace the embedding model with a small fake, so they run in a few seconds.
The frontend has small tests too (theme choice, "Posted 3 days ago",
job-site names, filter query strings, application hints), run with Node's
built-in test runner:

```bash
cd frontend
npm test
```

GitHub Actions runs both test suites, plus a frontend build, on every push.

## Security

| Area | How it's handled |
|---|---|
| Profile privacy | `POST /profile` returns a random token once; every request about that profile must send it as `X-Profile-Token` (403 otherwise). Only a SHA-256 hash is stored |
| Saved CVs | stored in the database, never in profile responses; download is owner-only and sent with `Cache-Control: no-store`. Uploads are size-capped (`MAX_CV_MB` per file, `MAX_TOTAL_CV_MB` for all CVs together), must really be a PDF (`%PDF-`), and filenames are sanitised |
| Google sign-in | the backend checks Google's signature, expiry, issuer and that the ID token was issued for our `GOOGLE_CLIENT_ID`, and requires a verified email. Each signed-in browser gets its own token (hashed in `login_tokens`); signing out revokes only that one |
| Admin endpoints | `DELETE /jobs/clear` and `/match/debug/self-check` need `X-Admin-Key` = `ADMIN_KEY`; with no `ADMIN_KEY` set they're switched off |
| Scraping abuse | visitors can trigger `POST /jobs/fetch` once per 30 minutes (`FETCH_COOLDOWN_MINUTES`) |
| Secrets | compared in constant time; `.env` files are git-ignored |
| CORS | only the configured frontend origins can call the API from a browser |

What was fixed and how it was tested is in [CHANGES.md](CHANGES.md).

## API overview

| Method | Path | Access | What it does |
|---|---|---|---|
| `POST` | `/profile` | anyone | Create a profile; returns its `access_token` once |
| `POST` | `/auth/google` | anyone with a Google ID token | Sign in: opens, links or creates the account's profile; returns a token for this browser |
| `POST` | `/auth/logout` | owner | Revoke this browser's sign-in token |
| `GET` / `PUT` | `/profile/{id}` | owner | Read or update a profile |
| `POST` | `/profile/{id}/cv` | owner | Upload a PDF CV (max 2 MB); saves it, extracts text and skills |
| `GET` / `DELETE` | `/profile/{id}/cv` | owner | Download / remove the saved CV |
| `PUT` | `/profile/{id}/filters` | owner | Save the profile's filters (also used for alert emails) |
| `GET` | `/match/{profile_id}` | owner | Ranked matches with breakdown and explanation; takes the filters below plus `min_score` |
| `POST` / `GET` | `/shortlist`, `/shortlist/{profile_id}` | owner | Save or track a job (`shortlisted`, `applied`, `interview`, `offer`, `rejected`, `not_interested`) / list them |
| `PATCH` | `/shortlist/entry/{id}` | owner | Change an application's stage, notes or next step |
| `GET` | `/jobs`, `/jobs/{id}`, `/jobs/count` | anyone | List and read jobs (open ones only; `?include_closed=true` for all). Filters: `q`, `location`, `work_mode`, `job_type`, `max_years`, `posted_within_days` |
| `GET` | `/insights` | anyone | Top skills, cities, work modes, job types and experience across open jobs |
| `POST` | `/jobs/seed` | anyone | Load the sample jobs (only into an empty table) |
| `POST` | `/jobs/fetch?source=` | anyone, rate-limited | Fetch new jobs from `linkedin`, `jsearch` or `bdjobs` (or all) |
| `DELETE` | `/jobs/clear` | admin | Remove all jobs |
| `GET` | `/match/debug/self-check` | admin | Model and database diagnostics |

*Owner* = the `X-Profile-Token` header from profile creation. *Admin* = the
`X-Admin-Key` header. Interactive docs: `/docs` on the API.

## Data sources

| Source | How | Notes |
|---|---|---|
| Sample jobs | `backend/app/seed_data/jobs_seed.csv` | 16 hand-written postings for development and demos |
| LinkedIn | public job-search pages (no login) | gives title, company and location only, no full description |
| JSearch (RapidAPI) | official API, needs `RAPIDAPI_KEY` | aggregates Google Jobs, LinkedIn, Indeed; free plan is 200 requests a month |
| BDjobs | best-effort HTML scraper, only when requested with `source=bdjobs` | breaks if BDjobs changes its page layout |

New jobs are de-duplicated by title + company before they're saved.

**Deadlines:** JSearch gives an expiry date and BDjobs shows "Deadline: …"
on its listings; both are stored. A job closes the day after its deadline
(Bangladesh time). LinkedIn cards have no deadline, so a job without one is
hidden once no fetch has seen it for `JOB_MAX_AGE_DAYS` (default 45). Closed
jobs stay in your shortlist, marked "Closed".

LinkedIn and BDjobs don't offer a public API for this, and their terms limit
automated collection. These fetchers are for learning and demonstration. A
production version should use an official or licensed feed.

## Deployment

Step-by-step guide: **[DEPLOY.md](DEPLOY.md)**. In short:
- **Database:** a Neon Postgres database.
- **API:** `backend/` on Render (`render.yaml` is a ready Render Blueprint), Python 3.11.9.
- **Frontend:** `frontend/` on Vercel, with `VITE_API_URL` set to the Render URL.
- **CORS:** `CORS_ORIGINS` on Render must be the Vercel URL.
- **Admin:** set `ADMIN_KEY` on Render to a long random value.
- **Google sign-in (optional):** an OAuth client ID in `GOOGLE_CLIENT_ID`
  (Render) and `VITE_GOOGLE_CLIENT_ID` (Vercel).

## Known limitations

- **Accounts need Google.** Without signing in, a profile belongs to the
  browser that created it; clearing browser data loses it. There's no
  email/password sign-in.
- **Jobs without a deadline are guessed closed** after `JOB_MAX_AGE_DAYS`
  without being seen in a fetch, so the "Fetch more jobs" button needs
  pressing now and then to keep them.
- **Alert emails aren't verified,** so double opt-in is needed before relying on alerts.
- **Embeddings are computed on every match request.** That's fine for ~100
  jobs. For thousands, job embeddings should be computed once when the job is
  saved.
- **Some signals are simple keyword checks.** Education and experience use
  keyword heuristics, not real parsing of degrees or years.
- **LinkedIn jobs have little text,** so they are matched mostly on their title.
- **Only tech/CS jobs** are covered by the skills taxonomy.

## Project docs

| File | For |
|---|---|
| [CONTEXT.md](CONTEXT.md) | What the product is, how it works, design decisions and trade-offs |
| [AGENTS.md](AGENTS.md) | Commands, repo map and coding rules, for developers and AI coding agents |
| [CHANGES.md](CHANGES.md) | Every change with the reason, the files and how it was tested |
| [DEPLOY.md](DEPLOY.md) | Step-by-step deployment (Neon + Render + Vercel) |

## License

Licensed under the GNU Affero General Public License v3.0 (see [LICENSE](LICENSE)).
If you run a modified version as a network service, you must offer its source code to its users.
