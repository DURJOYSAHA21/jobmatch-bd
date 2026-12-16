# CONTEXT.md

The background a person or an AI agent needs before changing this project:
what it is for, how it works, the decisions behind it, and where it stands.
For commands and coding rules see [AGENTS.md](AGENTS.md); for the history of
changes see [CHANGES.md](CHANGES.md).

## The problem

Students and junior developers in Bangladesh look for tech jobs across
several sites. Keyword search misses jobs that describe the same skills in
different words. A bare "78 % match" doesn't help either: they need to know
**why** a job fits and **what's missing**.

## Who it's for

Computer science students and early-career developers in Bangladesh. The
skills taxonomy, seed jobs and fetch queries are all tech/CS. Locations are
Bangladeshi cities or remote.

## What it does

1. **Profile:** the user uploads a PDF CV (text extracted with pdfplumber;
   skills and degree detected) or fills in a form: name, optional email,
   education, skills, interests, experience, location.
2. **Match:** every job in the database is scored 0–100 against the profile
   and the list is sorted.
3. **Explain:** each result lists matched skills, missing skills, a one-line
   summary and the 5 signal scores.
4. **Act:** shortlist or hide jobs, open the original posting, browse and
   search all jobs.
5. **Stay updated:** a worker process fetches new jobs from the JSearch API
   on a schedule. Profiles with an email get a digest of new jobs scoring 50
   or more, if SMTP is configured.

## How matching works

`backend/app/nlp/matcher.py`, `compute_match(profile, job)`:

| Signal | Weight | Method |
|---|---|---|
| skill_overlap | 0.35 | share of the job's skills that the profile has. Skills come from a ~55-skill taxonomy with aliases, matched by spaCy `PhraseMatcher` (case-insensitive, multi-word aware). A job with no recognised skills gets a neutral 70 |
| semantic_similarity | 0.30 | cosine similarity of `all-MiniLM-L6-v2` embeddings (profile text vs. job description), scaled ×140 and capped at 100, because MiniLM rarely goes above ~0.7 even for great matches. If the model can't load: neutral 50 |
| location_match | 0.15 | same/remote 100, partial ("Dhaka" in "Gulshan, Dhaka") 85, different 40, unknown 70 |
| education_match | 0.10 | the profile's degree text appears in the posting → high; otherwise a neutral default |
| experience_match | 0.10 | seniority keywords (intern … lead) in the job vs. the profile; no level in the job → 80 |

The explanation is built from the matched and missing skill lists by plain
Python, so it always agrees with the score.

## Architecture

```
React (Cloudflare Pages) ──HTTPS + X-Profile-Token──▶ Caddy ──▶ FastAPI (api container)
                                                         ├─ NLP: extractor, embeddings (lazy), matcher
                                                         └─ SQLAlchemy ──▶ Postgres 17 (container; SQLite locally)
worker container (python -m app.worker) ──▶ JSearch API, SMTP (Gmail), same Postgres
All on one Oracle Cloud Always Free Arm VM (Docker Compose); nightly pg_dump to Oracle Object Storage.
```

**Data model** (`backend/app/models.py`):
- `Job`: title, company, description, location, source_url, apply_url, source_attribution_url, source (`jsearch` |
  `himalayas` | `remoteok` | `greenhouse:<slug>` | `lever:<slug>` | `ashby:<slug>` | `seed` | `legacy`), created_at,
  deadline (nullable), last_seen_at (last fetch that still listed it),
  posted_on (the source's posting date; none for company boards). `source = old`: rows from the pre-Alembic
  database, hidden until a fetch lists them again
- `Profile`: name, email (alerts opt-in), education, skills (comma text),
  interests, experience, location, access_token_hash, google_sub,
  google_email, created_at
- `LoginToken`: profile_id, token_hash, created_at (one per signed-in browser)
- Accounts on `Profile`: account_email (login, lowercased, unique), password_hash (scrypt), email_verified_at
- `EmailToken`: profile_id, purpose (`verify` 24 h | `reset` 1 h), token_hash, expires_at; deleted when used
- `LoginAttempt` (failed logins, for the limits) and `SentEmail` (the daily email cap)
- `CVDocument`: profile_id, title, kind (`base` | `tailored`), template, data (JSON, `app/cvdoc.py`), job_id, job_snapshot
- `AIUsage`: profile_id, kind (`import` | `tailor`): the daily AI quotas; `Profile.ai_consent_at`
- A tailored `CVDocument` keeps its job's text in `job_snapshot`; deleting the job sets `job_id` to NULL
- `CVDocument.review`: a tailored CV's AI changes (original, proposed, accepted/rejected/pending) as JSON
- `CVFile`: profile_id (one CV per profile), filename, size_bytes, content
  (the PDF bytes), text (extracted), uploaded_at
- `Shortlist`: profile_id, job_id, status (`saved` | `shortlisted` | `not_interested`), created_at
- `FetchRun`: source, started_at, finished_at, result, error (the worker's schedule and log)
- `CompanyBoard`: kind (`greenhouse` | `lever` | `ashby`), slug, company: company boards the feeds run fetches

## Key decisions and why

| Decision | Why | Trade-off |
|---|---|---|
| Hybrid score (embeddings + structured signals) instead of one model | Embeddings catch meaning ("neural networks" ≈ "deep learning"); the skill list catches hard requirements ("must know Docker") that embeddings blur | Weights are hand-tuned, not learned |
| Explanations by rules, not an LLM | Free, instant, deterministic, never contradicts the score; easy to defend in an interview | Less natural wording |
| spaCy `PhraseMatcher` + taxonomy, not a trained NER model | No model download, predictable, handles aliases | Only knows the ~55 listed skills |
| `all-MiniLM-L6-v2` | Small (~80 MB), CPU-friendly, good enough for short texts | Runs on fastembed (ONNX Runtime): PyTorch peaked near 700 MB and crashed the 512 MB free plan |
| Model loaded lazily in a background thread | The API should answer at once; loading the model takes seconds | The first match after a restart can be slow |
| Accounts are profiles with a login email, not a separate users table | Every ownership check (`require_profile_owner`) stays as it was | One profile per account |
| Login limits and the email cap counted in Postgres | Both API workers share them | A few small tables to clean up daily |
| The base CV is copied into the profile's fields on save | Matching, alerts and insights use the CV unchanged | Sections other than summary, experience, projects, education and skills don't reach matching |
| CV import by rules first (`cvparse.py`), AI only when the rules find fewer than 2 sections | Most CVs follow headings, dates and bullets; no AI call, consent or quota for them (the first live import failed on AI) | Unusual layouts still need AI or splitting by hand |
| AI only with a key, the user's consent and quota | The product works with AI off; no CV leaves without agreement | — |
| CV files rendered on the server: Typst PDF from one shared layout (classic, modern, compact) and a plain Word file | The browser's print looked like a web page, not a CV; a PDF with selectable text and a plain .docx both pass ATS parsers | 34 MB `typst` package; Latin fonts only (Bangla text shows missing glyphs); A4 only |
| A tailored CV keeps the AI's changes for the person to accept or reject; Reject is applied in the editor | People trust a rewrite they can undo line by line; doing it in the editor means the autosave can't overwrite it | Only AI rewrites show up: tailoring without AI only reorders |
| Tailoring without AI reorders the person's own text (`rank.py`, BM25 + skill bonus) | Tailoring always gives a CV, even when the AI is off or fails | No rewording without AI |
| Tailoring with AI: the model proposes wording only; code copies facts and checks each bullet (`rewrite_rules.py`: closed synonyms, scope words, negations, numbers) | A tailored CV must never claim what the person didn't write | Rewrites are conservative; a true new number or word is rejected and the user adds it by hand |
| Job links read only through official job-board APIs or sites whose robots.txt allows us | Follow every site's terms; LinkedIn, Indeed, BDjobs and others are blocked outright | Users paste the text for many sites |
| Only a SHA-256 hash of the token is stored | A database leak doesn't expose working tokens | Lost tokens can't be recovered |
| Admin endpoints need `ADMIN_KEY` and are off without it | Safe default: forgetting to configure doesn't open them | One shared key, no admin users |
| Alembic migrations, run by the api container on start | The coming accounts, CV and tailoring tables need real migrations; revision 0001 equals the old Neon schema, so that database upgrades in place | One more step when changing models (AGENTS.md) |
| Only official job APIs; scrapers removed | The product must follow every source's terms; LinkedIn and BDjobs forbid automated collection | Far fewer Bangladesh jobs until more licensed sources are added |
| Render + Neon + Brevo for now, Oracle when it has capacity | Oracle refused every A1 request in Mumbai (out of capacity); the user needs $0 | Render sleeps, 512 MB, no SMTP and no free worker: Brevo's HTTP API and a GitHub Actions schedule fill the gaps |
| One Oracle Always Free VM + Docker Compose, not Render | Render's 512 MB plan slept after 15 minutes; the VM has 2 OCPU / 12 GB at $0 | One machine; Oracle may reclaim it if idle 7 days, so backups and a rebuild runbook (DEPLOY.md) matter |
| Worker schedule kept in `fetch_runs`, not memory | Restarts must not fetch early and spend the RapidAPI quota | One more table |
| SQLite locally, Postgres in production | No setup to run locally | Small SQL differences possible; keep queries in SQLAlchemy |
| Google sign-in alongside anonymous profiles, not instead | Nobody is forced to make an account to try it; signing in later keeps the browser's profile | Two ways in to keep secure |
| Token per signed-in browser (`login_tokens`), not one per profile | Signing out on the laptop doesn't sign out the phone | One more table |
| Google email kept apart from the alerts email | Signing in must not subscribe anyone to emails | The user types their alert email even though Google knows it |
| CV PDFs stored in Postgres, not on disk or S3 | Render's free disk is wiped on every deploy; no extra service or keys | Neon's free tier is 0.5 GB, roughly a few thousand CVs; move to object storage beyond that |
| Hide closed jobs by filtering, not deleting | Shortlists keep a record of jobs applied to; a re-posted job can reopen | Old rows stay in the database |
| Jobs without a deadline expire by "last seen", not "created" | A job still listed weeks later is still open | Needs fetches to keep them; no fetches for 45 days hides them all |
| Ingestion kept separate from matching | Data sources can change without touching the NLP | — |

## Current state (2026-12-06)

- **Hosting:** Render (API, free) + Neon (Postgres) + Brevo (email) + Cloudflare Pages, because Oracle had no free
  A1 capacity in Mumbai (2026-12-06). The Oracle VM setup stays ready for when capacity frees up (DEPLOY.md).
  The old live site was <https://jobmatch-bd.vercel.app>.
- **Jobs:** JSearch, Himalayas, Remote OK and admin-listed Greenhouse/Lever/Ashby boards, plus the 16 samples.
  The LinkedIn and BDjobs scrapers are gone.
- **Tests:** 345 pytest tests plus 32 frontend tests, run by GitHub Actions with a frontend build.
- **Accounts:** email/password with a confirmation email, or Google (CHANGES.md steps 7 and 12).
  Profiles from before accounts still open with their browser token and show a banner.
- **License:** AGPL-3.0. Privacy policy and terms at `#/privacy` and `#/terms`; sign-up asks for 18 or older.
- **Launch plan:** all six plans of the design doc are built (CHANGES.md steps 10 to 17). Not yet deployed.

## Known limitations

- **Few Bangladesh-based jobs:** the licensed feeds are mostly remote jobs; JSearch's free quota is about 200 requests a month.
- **Performance:** embeddings are recomputed for every match request (cached
  in memory only). That's fine for ~100 jobs; precompute and store them for
  thousands.
- **Simple heuristics:** education and experience are keyword checks.
- **Anonymous profiles:** removing the ones nobody turned into an account (design §7.1) waits for the launch date.
- **Email depends on one free Brevo account** (300 a day) sending from a Gmail address: mail may land in spam, and
  if the account is suspended nobody can confirm a sign-up. A domain of your own with DKIM is the upgrade.
- **Render's free plan:** the API sleeps after 15 minutes (first request takes about a minute) and has 512 MB and
  0.1 CPU, so the §9 target (200 users, p95 < 500 ms) is for the Oracle VM, not Render.
- **Unverified emails:** alert emails aren't verified, so someone could
  enter another person's address. Add confirmation before relying on alerts.
- **Narrow scope:** tech/CS jobs only.

## Possible next steps

1. Run the load test against a staging copy and fix what it finds (`backend/loadtest/`).
2. Email confirmation (double opt-in) and an unsubscribe link for alerts.
3. Learn the weights from shortlist / not-interested feedback.
4. Skill-gap view: the most-requested skills the user is missing across their top matches.
5. Expand beyond tech (taxonomy per category).
