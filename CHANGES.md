# Changelog

Every change since the first deployed version (2026-09-19), newest last.
Each step says **why**, **what changed**, **how it was tested** and what it
teaches.

---

## Step 1: Automated tests, a hidden spaCy bug, cleanup (2026-11-10)

### Why

- **No tests.** The two `test_*.py` files were manual scripts that call
  LinkedIn and RapidAPI over the network. They weren't real tests, and pytest
  would have run them (and hit the network) because of their names.
- **A hidden bug that the next deploy would trigger.** spaCy 3.8.2 imports
  `click`, but recent versions of `typer` (a spaCy dependency) no longer
  install it. On a fresh install, spaCy fails to load. `extract_skills()`
  catches that error and returns an empty set, so **the skill signal (35 % of
  the score) silently stops working**: there's no error, just worse rankings.
  Render's current build is from September, before the `typer` change, so the
  live site still works. Any new deploy would have broken it.
  Shown in a fresh Python 3.11 environment:
  ```
  without click: set()
  with click:    {'Django', 'Python', 'SQL'}
  ```
- `backend/config.py` was an empty file next to the real `app/config.py`.

### What changed

| File | Change |
|---|---|
| `backend/requirements.txt` | `click>=8.1,<9` added under `spacy`, with a comment saying why |
| `backend/requirements-dev.txt` | **New.** Test dependencies, without PyTorch or sentence-transformers |
| `backend/pytest.ini` | **New.** Runs only `tests/` |
| `backend/tests/conftest.py` | **New.** Each run gets a throwaway SQLite database. The embedding model is replaced by a small bag-of-words fake, so the real matcher runs without the 1 GB PyTorch install |
| `backend/tests/test_nlp.py` | **New.** Skill extraction (aliases, multi-word skills), each scoring signal, weights summing to 1, and full matches |
| `backend/tests/test_api.py` | **New.** Health, seeding, ranked matches, profile update, shortlist, CV type check |
| `backend/test_jsearch.py` → `backend/scripts/check_jsearch.py` | Moved and renamed, so pytest no longer collects it |
| `backend/test_scrape.py` → `backend/scripts/check_linkedin_scrape.py` | Same |
| `backend/config.py` | Deleted (empty) |

### Tested

`python -m pytest` in `backend/`: **20 passed**. The extractor tests fail if
spaCy can't load, so the `click` problem can't come back unnoticed.

### Learn

- **"Works on the server" isn't the same as "will work on the next deploy."**
  Unpinned sub-dependencies change over time. A fresh install in a clean
  environment is the only way to know.
- **Graceful fallbacks hide bugs.** Returning an empty set instead of crashing
  kept the site up, but it also hid the failure. Tests that check the
  *result* (not just "no crash") catch this kind of bug.
- **Fake the slow, heavy part, not the logic.** The tests replace only the
  embedding vectors. All the scoring code that runs is the real code.

---

## Step 2: Admin key for destructive endpoints, cooldown on job fetching (2026-11-10)

### Why

Anyone on the internet could call these on the live API (all confirmed by
tests that failed on the old code):

| Endpoint | Problem |
|---|---|
| `DELETE /jobs/clear` | deletes **every job and every shortlist** with one request, no login |
| `GET /match/debug/self-check` | shows server tracebacks (file paths, library versions) to anyone |
| `POST /jobs/fetch` (the "Fetch more jobs" button) | anyone could call it in a loop, making the server scrape LinkedIn non-stop: a quick way to get the server's IP blocked |

### What changed

| File | Change |
|---|---|
| `backend/app/security.py` | **New.** `require_admin`: the `X-Admin-Key` header must equal the `ADMIN_KEY` env var (constant-time compare). If `ADMIN_KEY` isn't set, admin endpoints are switched off |
| `backend/app/config.py` | `ADMIN_KEY` and `FETCH_COOLDOWN_MINUTES` (default 30) |
| `backend/app/routers/jobs.py` | `DELETE /jobs/clear` requires the admin key. `POST /jobs/fetch`: visitors get one fetch per cooldown (HTTP 429 with "try again in N minute(s)"); the admin key skips the wait. A bad `source` is rejected before the cooldown starts |
| `backend/app/routers/match.py` | `/match/debug/self-check` requires the admin key |
| `frontend/src/components/JobFeed.jsx` | A failed fetch (e.g. the 429) now shows as a red banner above the matches. Before, the whole list was replaced by an error box |
| `backend/.env.example`, `render.yaml` | `ADMIN_KEY` (Render generates a random value) and `FETCH_COOLDOWN_MINUTES` |
| `backend/tests/test_admin.py` | **New.** 9 tests |

**After deploying:** in Render → Environment, set `ADMIN_KEY` to a long
random value (`python -c "import secrets; print(secrets.token_urlsafe(32))"`).
Admin calls then look like:
```bash
curl -X DELETE https://jobmatch-bd.onrender.com/jobs/clear -H "X-Admin-Key: <key>"
```

### Tested

- **Before the fix** (the new tests run against the original code): 6 of the
  9 fail. `/jobs/clear` deleted all 16 jobs without a key, the self-check
  answered 200, and a second fetch straight away was allowed. The other 3
  check things that should still work (the admin can clear, the admin can
  fetch, a bad source gets 400).
- **After:** all 29 tests pass. A missing, wrong, padded (`"key "`) or
  wrong-case key, or the key sent twice, all get 403.
- **Bug found by trying to break it:** an admin key header containing a
  non-ASCII byte (`\xe9`) crashed the server with HTTP 500, because
  `secrets.compare_digest` raises on non-ASCII `str`. Fixed by comparing
  bytes. A test now covers it.

### Learn

- **Every endpoint is public.** Hiding a button in the UI doesn't protect an
  API; anyone can call it with `curl`. Protection has to be on the server.
- **"Off unless configured" is the safe default.** If someone forgets to set
  `ADMIN_KEY`, the admin endpoints stay locked instead of open.
- **Compare secrets in constant time** (`secrets.compare_digest`), so the
  response time doesn't reveal how much of a guess was right.
- **Rate-limit anything that costs you.** Scraping or paid APIs triggered by
  visitors need a limit, even a simple in-memory one.

---

## Step 3: Profiles are private (secret token per profile) (2026-11-10)

### Why

Profile ids are 1, 2, 3…, and nothing checked who was asking. Anyone could:
- read every profile (name, **email**, skills from the CV) by counting through ids
- change someone's profile, upload a CV to it, or change their shortlist
- see anyone's matches

The 14 new tests all fail on the old code.

### How it works

1. `POST /profile` creates a random 43-character token
   (`secrets.token_urlsafe(32)`) and returns it **once**, as `access_token`.
2. The database stores only its **SHA-256 hash** (`profiles.access_token_hash`),
   so a database leak doesn't give anyone working tokens.
3. The browser keeps the token in `localStorage`
   (`jobmatch-bd:profile-token`) and sends it as the `X-Profile-Token` header
   on every request.
4. Every route that uses a profile checks it: wrong or missing token → 403,
   unknown id → 404.

There are no passwords and nothing new to remember: the browser that made the
profile keeps working. **Profiles created before this change have no token, so
they're locked.** Those visitors see the start page again and make a new
profile (there were 7 on the live site).

### What changed

| File | Change |
|---|---|
| `backend/app/models.py` | `Profile.access_token_hash` (nullable) |
| `backend/app/main.py` | `_ensure_schema()` adds the column to existing databases (`ALTER TABLE profiles ADD COLUMN access_token_hash VARCHAR(64)`), the same way `email` was added before |
| `backend/app/security.py` | `new_profile_token()`, `hash_token()`, `get_owned_profile()`, and the dependency `require_profile_owner` |
| `backend/app/schemas.py` | `ProfileCreatedOut` = `ProfileOut` + `access_token` (used only by `POST /profile`) |
| `backend/app/routers/profile.py` | create returns the token; `GET`/`PUT /profile/{id}` and `POST /profile/{id}/cv` require the owner |
| `backend/app/routers/match.py` | `GET /match/{id}` requires the owner |
| `backend/app/routers/shortlist.py` | `GET /shortlist/{id}` requires the owner; `POST /shortlist` checks the token against `profile_id` in the body |
| `frontend/src/api.js` | Sends `X-Profile-Token` on every request; `createProfile` saves the token |
| `frontend/src/App.jsx` | Log out, or a profile that can't be loaded (unknown or locked), clears the token as well as the id |
| `backend/tests/test_privacy.py` | **New.** 14 tests |
| `backend/tests/test_api.py` | The flow tests now send the token |

### Tested

- **Unit/API tests: 43 passed.** They cover: the owner can do everything;
  missing, empty, wrong or another user's token → 403 for read, edit,
  matches, shortlist (read and change) and CV upload; the token isn't
  returned again after creation; old token-less profiles are locked; a
  non-ASCII token gets 403, not a crash.
- **Database upgrade:** created a database with the old code and added a
  profile, then started the new code on it. The column was added on startup,
  the old profile answered 403, and a new profile worked with its token.
  (Tested on SQLite. The `ALTER TABLE … ADD COLUMN` statement is standard
  SQL and also valid on PostgreSQL.)
- **In a real browser** (Edge, local backend + Vite):
  1. built a profile with the form, and the token was saved (43 characters)
  2. loaded sample jobs → 16 ranked matches
  3. shortlisted one, reloaded → still signed in, shortlist kept
  4. API without the token → 403, with it → 200
  5. "Fetch more jobs" during the cooldown → red banner, the 16 matches stay (step 2)
  6. `DELETE /jobs/clear` without key → 403, with key → 200 (step 2)
  7. a second browser with only the profile id in `localStorage` → start page, id cleared
- Frontend production build (`vite build`) succeeds.

### Learn

- **IDOR** (Insecure Direct Object Reference): when an id in the URL is the
  only thing protecting data, anyone can change the number. It's one of the
  most common real-world API bugs.
- **Authentication doesn't have to mean passwords.** A long random token
  ("bearer" or "capability" token) proves "I'm the one who created this".
  Many apps use this for guest carts and share links.
- **Store hashes of secrets, not the secrets.** It's the same idea as
  password hashing. Plain SHA-256 is enough here because the token is
  random and long (unlike a password).
- **Plan the migration.** New columns need to work on databases that already
  have data, and old rows need a safe default (here: locked, not open).

---

## Step 4: Continuous integration (GitHub Actions) (2026-11-10)

### Why

Tests only help if they run. Before, nothing checked a push before Render and
Vercel deployed it.

### What changed

| File | Change |
|---|---|
| `.github/workflows/ci.yml` | **New.** On every push and pull request: **backend** installs `requirements-dev.txt` on Python 3.11 and runs `pytest`; **frontend** runs `npm ci` and `npm run build` on Node 20 |

The backend job doesn't install PyTorch (the tests fake the embeddings), so
it takes about a minute instead of several.

### Tested

- `requirements-dev.txt` installed into a brand-new Python 3.11 environment →
  **43 passed**. The file is complete on its own, and the `click` pin from
  step 1 works.
- `npm ci` + `vite build` → builds.
- The workflow file parses as YAML (2 jobs, push and pull_request triggers).
  It runs for real on the first push to GitHub; the result shows in the
  repo's **Actions** tab and as a ✓/✗ next to each commit.

### Learn

- **CI is a second computer with no memory.** If it passes there, the project
  doesn't depend on something that only exists on your laptop.
- **Keep CI fast**, or people stop waiting for it. Faking the 1 GB ML model in
  tests is what makes a one-minute run possible.

---

## Step 5: Scoring fix, whole words only for seniority and degree (2026-11-10)

### Why

Found while writing CONTEXT.md and checking every claim against the code.
Two signals used plain substring checks (`"intern" in text`):

- **Experience (10 %):** `"intern"` matched **"international"** and
  **"internal"**. A *Senior Backend Engineer* job "in an international team"
  was treated as an internship, so a senior candidate got 50 instead of 100.
- **Education (10 %):** the CS-term list contains `"it"`, which matched
  inside almost any text ("w**it**h", "comm**it**"). A profile with education
  "IT" got the CS-degree bonus for any job.

### What changed

| File | Change |
|---|---|
| `backend/app/nlp/matcher.py` | `_find_level()`: whole-word regex per level (`intern`, `interns`, `internship(s)` still count as intern). `_has_word()`: whole-word match with lookarounds (`(?<!\w)…(?!\w)`) rather than `\b`, so degrees ending in punctuation ("B.Sc.") still match. Both are used in `score_experience` and `score_education` |
| `backend/tests/test_nlp.py` | 6 new tests |

### Tested

- **Before the fix:** 3 of the new tests failed ("international", "internal",
  "with").
- **After:** **49 passed**.
- None of the 16 seed jobs changes level (compared old vs. new detection on
  each one), so the fix only removes false matches.
- **Edge case found while testing the fix:** the first version used `\b`,
  which never matches after punctuation, so an education of "B.Sc." would
  stop matching "B.Sc." in a posting. Switched to lookarounds and added a test.

### Learn

- **Substring checks on natural language are a trap.** Short keywords hide
  inside longer words. Use word boundaries, or tokenise first.
- **`\b` isn't "word edge" for every character.** It needs a word character
  on one side, so `\bB\.Sc\.\b` fails. `(?<!\w)…(?!\w)` means what you
  actually want: "not glued to another word character".
- **Writing documentation is a good code review.** Explaining exactly how
  each signal works is how these bugs were found.

---

## Step 6: Project documentation (2026-11-10)

### Why

The README only described the first version. There was nothing to tell a new
developer, or an AI coding agent, how to run the tests, which security rules
to follow, or why the project is built this way.

### What changed

| File | For |
|---|---|
| `README.md` | CI badge; "private profiles" feature; **Tests** and **Security** sections; an *Access* column in the API table (anyone / owner / admin); `ADMIN_KEY` in deployment; updated limitations; links to the docs below |
| `CONTEXT.md` | **New.** The problem, users, features, exactly how each scoring signal works, architecture and data model, **key decisions with their trade-offs**, current state, known limitations, possible next steps |
| `AGENTS.md` | **New.** For developers and AI coding agents: commands, repo map, security rules (`require_profile_owner`, `require_admin`), code rules (no top-level torch import, how to add a column, route order), testing rules, definition of done, gotchas |
| `CLAUDE.md` | **New.** Imports `AGENTS.md` and `CONTEXT.md` (`@AGENTS.md`), so Claude Code loads the same rules automatically |
| `DEPLOY.md` | `ADMIN_KEY` and `FETCH_COOLDOWN_MINUTES` in the Render table, example admin `curl` calls, an "Upgrading an existing deployment" section |
| `CHANGES.md` | **New.** This file |

### Tested

Every number and behaviour described in the docs was checked against the
code: weights, fallback scores, the 16 seed jobs, ~55 skills, routes and
their access, env var names, Python 3.11.9 and test counts. Doing this
uncovered the scoring bugs fixed in step 5.

### Learn

- **README is for visitors, CONTEXT is for decisions, AGENTS is for the
  people (and tools) changing the code.** Splitting them keeps each one short.
- **Write down the *why*.** Code shows what was done. Only docs keep the
  reason, e.g. why the model loads in a background thread.

---

## Step 7: Sign in with Google, hide jobs past their deadline (2026-11-25)

### Why

- **Profiles were lost too easily.** A profile lived only in the browser that
  made it (a token in `localStorage`). Clearing browser data, a new phone or
  a second laptop meant starting again, shortlist included.
- **Closed jobs kept showing.** Matches and All Jobs listed every job ever
  fetched, including ones whose application deadline had already passed.
  Nothing stored a deadline at all.

### What changed

| File | Change |
|---|---|
| `backend/app/routers/auth.py` | **New.** `POST /auth/google` takes the Google ID token and opens the account's profile, links this browser's existing profile (only with its token), or creates an empty one (`is_new`). `POST /auth/logout` revokes this browser's token only |
| `backend/app/google_auth.py` | **New.** Verifies the ID token with `google-auth`: signature, expiry, issuer, audience = our client ID, verified email |
| `backend/app/security.py` | A profile opens with its creation token **or** any of its `LoginToken`s; `new_login_token()` |
| `backend/app/deadlines.py` | **New.** `open_jobs_filter()` (deadline not passed in Bangladesh time; no deadline → seen in a fetch within `JOB_MAX_AGE_DAYS`), date parsing for "30 Nov 2026", "Nov 30, 2026", "30/11/2026", ISO, timestamps |
| `backend/app/models.py`, `main.py` | `Job.deadline`, `Job.last_seen_at`, `Profile.google_sub` (unique), `Profile.google_email`, new `login_tokens` table; columns and the unique index added in `_ensure_schema()` |
| `backend/app/routers/jobs.py`, `match.py` | Only open jobs in `GET /jobs` (`?include_closed=true` for all), `/jobs/count` (`count` open, `total` all) and matches; a clear 404 when every job has closed |
| `backend/app/fetchers/*` | JSearch expiry and BDjobs "Deadline:" text / JSON-LD `validThrough` are saved. A re-fetched job gets `last_seen_at` refreshed and a later deadline if it was extended; already-closed jobs aren't inserted |
| `backend/app/notifications/alerts.py` | No alerts for closed jobs; digests show "Apply by" |
| `backend/requirements*.txt` | `google-auth`, `requests` |
| `frontend/src/components/GoogleSignInButton.jsx` | **New.** Loads Google Identity Services and renders its button |
| `frontend/src/App.jsx`, `LandingPage.jsx`, `api.js` | Sign-in on the landing page and in the profile panel ("Keep your profile on every device"); a new account goes to CV upload first; "Sign out" for Google accounts |
| `frontend/src/deadline.js`, `components/DeadlineBadge.jsx` | "Closes today / in 3 days / Apply by 6 Dec / Closed" on job cards, All Jobs and the shortlist |
| `backend/tests/test_google_auth.py`, `test_deadlines.py` | **New**, 47 tests |
| README, DEPLOY, CONTEXT, AGENTS, `.env.example` ×2, `render.yaml` | New env vars, Google Cloud setup, API table, data model |

### Tested

- `python -m pytest`: 96 passed (49 before). `npm run build` works.
- Tried to break it: invalid / empty / missing credential (401 / 422);
  sign-in switched off (503); linking someone else's profile with my own
  token (gets a new profile instead, theirs untouched); a stale profile id;
  linking a profile already tied to another Google account (409, nothing
  changed); setting `google_sub` / `google_email` through `PUT /profile`
  (ignored); logout with no or a bogus token (harmless); a deadline of
  "31 Feb" or "ASAP" (treated as no deadline).
- Migration: a SQLite database made by the previous version upgraded in
  place, twice (idempotent); old jobs stay visible, old profiles keep working.
- In a browser with Google's script stubbed: sign in → CV/form onboarding →
  dashboard; a second device opens the same profile; signing out on one
  leaves the other signed in. Deadline badges render; a closed job is gone.
- The real verifier rejects a forged token (401).

### Upgrading

1. Create an OAuth client and set `GOOGLE_CLIENT_ID` (Render) and
   `VITE_GOOGLE_CLIENT_ID` (Vercel); see DEPLOY.md → Google sign-in. Without
   them everything works as before, just without the button.
2. After deploying, press **Fetch more jobs** once (or call it with the admin
   key). Existing LinkedIn jobs have no `last_seen_at`, so ones fetched more
   than 45 days ago are hidden until a fetch sees them again.

### Learn

- **Verify ID tokens on the server, and check the audience.** A Google token
  is a signed JWT, but a valid token made for *another* site is still valid;
  only the `aud` check stops it being replayed here.
- **Signing in isn't consent to email.** The Google email is stored apart
  from the alerts address.
- **A date has a time zone.** "Deadline 25 Nov" means the end of the 25th in
  Dhaka, not in UTC on a server somewhere else.
- **"Not seen lately" is a usable proxy** when a source gives no deadline.

---

## Step 8: Save uploaded CVs in the database (2026-11-25)

### Why

Profiles and shortlists were already in the database (Neon Postgres), but
the CV itself was thrown away after its skills were extracted. People
couldn't see which CV their profile came from, download it on another
device, or remove it.

### What changed

| File | Change |
|---|---|
| `backend/app/models.py` | **New `CVFile` table**: one per profile, the PDF bytes, extracted text, filename, size, upload time. `content` and `text` are deferred so a profile load doesn't pull the PDF. Created by `create_all`, no `ALTER` needed |
| `backend/app/routers/profile.py` | `POST /profile/{id}/cv` now saves (or replaces) the CV. It refuses files over `MAX_CV_MB` (413), files that don't start with `%PDF-` (400), and returns 400 instead of a 500 for an unreadable PDF. New `GET` (download) and `DELETE` on the same path, owner only. Filenames are sanitised before going into the download header |
| `backend/app/schemas.py` | `ProfileOut.cv`: filename, size, upload date, never the content |
| `backend/app/config.py` | `MAX_CV_MB` (default 10, same as the frontend's limit) |
| `frontend/src/components/SavedCV.jsx` | **New.** "CV" card in the profile panel: name, size, date, Download, Remove |
| `frontend/src/api.js` | `downloadCV` (fetches with the token, then saves the blob), `deleteCV` |
| `frontend/src/components/ProfileForm.jsx` | "Replace your CV" when one is saved |
| `backend/tests/test_cv_storage.py` | **New**, 19 tests with a real generated PDF |
| README, CONTEXT, AGENTS, DEPLOY, `.env.example` | New endpoints, table, env var |

### Tested

- `python -m pytest`: 115 passed. `npm run build` works.
- Tried to break it: another user's token, no token, a guessed token
  (403 for download and delete); a file over the limit (413, nothing saved);
  plain text, an empty file and an .exe renamed to PDF (400); a file that
  starts like a PDF but is garbage (400, not 500); filenames with quotes and
  newlines (header injection), `../` paths, Windows paths and Bengali text.
- Upload twice → still one row, the newer file. Delete → 404 on download,
  skills kept, deleting again is harmless.
- Google sign-in on a second device sees and downloads the same CV.
- In a browser: upload from the landing page → the CV card shows →
  Download gives back the identical file → still there after reload →
  Remove clears it.

### Learn

- **Free hosting disks are temporary.** Render wipes its filesystem on each
  deploy, so anything users upload has to go to the database or object storage.
- **Don't trust the content type.** The browser says whatever the file name
  suggests; the first bytes say what the file is.
- **User-supplied names end up in headers.** A quote or newline in a
  filename can break `Content-Disposition`; sanitise before using it.
- **`deferred` columns** keep large blobs out of every query that only
  needs the small fields.

---

## Step 9: Cap CV storage so uploads can't fill the database (2026-11-25)

### Why

Anyone can create an anonymous profile, and each profile could store a
10 MB CV. Neon's free tier is 0.5 GB, so about 50 uploads would fill the
database and take the whole site down.

### What changed

| File | Change |
|---|---|
| `backend/app/config.py` | `MAX_CV_MB` default 10 → 2 (a text CV is usually well under 1 MB); new `MAX_TOTAL_CV_MB` (default 300) |
| `backend/app/routers/profile.py` | An upload is refused with 507 "CV storage is full" when all saved CVs plus the new one would pass `MAX_TOTAL_CV_MB`. The uploader's own current CV doesn't count, since it's about to be replaced |
| `frontend/src/components/LandingPage.jsx` | Checks for 2 MB before uploading |
| `backend/tests/test_cv_storage.py` | 2 new tests |
| README, DEPLOY, `.env.example` | New limits |

### Tested

- `python -m pytest`: 117 passed. `npm run build` works.
- Both new tests failed before the fix and pass after it.

---

## Step 10: Light mode, new job cards, filters, application tracker and insights (2026-11-26)

### Why

Job seekers asked for a light mode and easier-to-scan cards, and the app
stopped at "here are matches": nothing helped narrow them down, keep track
of applications made on other sites, or show what the market wants.

### What changed

- **Light / dark mode** (theme colours are CSS variables) and a **Cards / List** switch.
- **Job cards:** company initial, score ring, fact chips, one-line reason, "Apply on LinkedIn".
- **LinkedIn job pages:** each fetch reads up to `MAX_LINKEDIN_DETAILS` public job
  pages for the full description; before, LinkedIn jobs only had "title · company ·
  location", so skill matching had almost nothing to read.
- **Job facts** (`app/job_facts.py`): job type, remote / hybrid / on-site and minimum
  years, guessed from the text. None means the posting doesn't say.
- **Filters** on Matches and All Jobs, one **saved set** per profile that the
  new-jobs email also follows (`PUT /profile/{id}/filters`).
- **Application tracker:** stages applied / interview / offer / rejected, applied date,
  notes, next step with a date (`PATCH /shortlist/entry/{id}`), and **reminder
  emails** sent from the daily fetch, at most once a day per application.
- **Insights** page (`GET /insights`), cached until the open jobs change.
- The daily GitHub Actions refresh makes one fetch per run, so the visitor
  cooldown can't block it.

### Tested

- `python -m pytest`: 192 passed. `npm test`: 18 passed. `npm run build` works.
- Clicked through a local build (real API on SQLite, live job listings): mark as
  applied, filter to remote (20 → 16 matches), save filters (stored on the server),
  notes save, stage change, remove, theme switch. Checked both themes and 390 px width.


---

## Step 11: Follow every source's terms, AGPL-3.0, and move to an Oracle VM (2026-12-06)

### Why

JobMatch BD is becoming a product (design doc
`docs/superpowers/specs/2026-12-06-product-launch-design.md`). A product
must stay inside every third party's terms, and must run at zero hosting
cost. The LinkedIn and BDjobs scrapers broke those sites' terms and faked a
Chrome User-Agent. Render's free plan (512 MB, sleeps after 15 minutes) and
Vercel's Hobby plan (non-commercial only) don't fit a product either.

### What changed

| File | Change |
|---|---|
| `backend/app/fetchers/linkedin.py`, `bdjobs.py`, `scripts/check_linkedin_scrape.py`, `tests/test_linkedin_details.py` | Deleted |
| `backend/app/fetchers/manager.py` | JSearch only; stores each job's `source`; new `daily_maintenance()` |
| `backend/app/compliance.py` | `purge_scraped_jobs()`, run at start-up: deletes scraped jobs, strips tracked ones to title/company/link and marks them `legacy` |
| `backend/app/deadlines.py` | `open_jobs_filter()` hides `legacy` jobs |
| `backend/app/config.py` | Honest `USER_AGENT` (`JobMatchBD/1.0 (+SITE_URL/about)`), `JSEARCH_EVERY_HOURS`, `WORKER_TICK_SECONDS`; CORS defaults for `jobmatch-bd.pages.dev`; `MAX_LINKEDIN_DETAILS` and `FETCH_COOLDOWN_MINUTES` removed |
| `backend/alembic/` | Migrations: 0001 = the old Neon schema, 0002 `jobs.source`, 0003 `fetch_runs`. `_ensure_schema()` removed |
| `backend/app/worker.py`, `models.FetchRun` | Scheduler process; schedule kept in the database |
| `backend/app/routers/jobs.py`, `frontend/src/components/JobFeed.jsx`, `api.js` | `POST /jobs/fetch` is admin-only; the "Fetch jobs" buttons are gone |
| `backend/Dockerfile`, `docker-entrypoint.sh`, `docker-compose.yml`, `deploy/Caddyfile`, `.env.example` | Caddy + API + worker + Postgres; model baked into the image; only the api migrates |
| `deploy/backup.sh`, `deploy/restore.sh`, `.github/workflows/uptime.yml` | Nightly backups to Oracle Object Storage, restore into an emptied schema (stamps a pre-Alembic dump at 0001), uptime ping |
| `LICENSE`, `frontend/src/components/SourceFooter.jsx` | AGPL-3.0; every page links to the source code |
| `render.yaml`, `frontend/vercel.json`, `.github/workflows/refresh-jobs.yml` | Deleted |
| README, CONTEXT, AGENTS, DEPLOY | Rewritten for the new hosting and sources |

### Tested

- `python -m pytest`: 204 passed. `npm test`: 18 passed. `npm run build` works.
- New tests failed first: scrapers gone, honest User-Agent, purge (delete, strip, idempotent),
  legacy jobs hidden from Browse/Matches but kept in the tracker, migrations equal the models,
  a pre-Alembic database upgrades, worker schedule survives a restart, worker records errors,
  visitors get 403 on `POST /jobs/fetch`.
- Docker (x86, locally): `docker compose up -d --build`. The API is healthy behind Caddy over HTTPS,
  migrations reach 0003, and the worker records its first maintenance run. The model loads with `--network none`.
- Restore drill: backup → `down -v` → restore gives the same job count. A pre-Alembic dump
  (with one LinkedIn job) restores, is stamped 0001, upgrades to 0003, and the purge deletes that job.

### Learned

- `restore.sh` first used `docker compose start`, which fails on a fresh VM where the containers don't exist yet.
  The restore drill caught it, and it now uses `up -d`.
- Python in Docker buffers stdout when there's no terminal, so the worker's log was empty: `PYTHONUNBUFFERED=1`.
- Oracle halved the Always Free Arm allowance to 2 OCPU / 12 GB on 2026-06-15. Older guides saying 4 / 24 are out of date.
- spaCy 3.8.2 has no prebuilt wheel for Arm Linux, so the image tried to compile it from source,
  which fails without a C++ compiler. 3.8.5 is the first 3.8 release with aarch64 wheels, so it's now pinned at 3.8.7.
  `pip download --platform manylinux2014_aarch64 --only-binary=:all:` checks every dependency in seconds.
- Final review caught two bugs that the first drill missed:
  - The purge picked jobs by domain, but JSearch's apply links are often on linkedin.com.
    It now only touches rows from before `jobs.source` existed.
  - `pg_restore --clean` only drops what is in the dump. Restoring over a running stack
    (the runbook's order) kept the new `alembic_version`, so the old data never got `jobs.source`.
    `restore.sh` now empties the schema first, and the drill was re-run in the runbook's order.
- Postgres moved to 17, so dumps from a Postgres 17 Neon project restore. Backups are written to a private temp
  directory, never the repo, and are deleted even when the upload fails. `*.dump.gz` is git-ignored.

## Step 12: Accounts: email and password, verification, reset, deletion (2026-12-06)

### Why

People need an account that works on any device, not a profile tied to one
browser (design doc §7.1, plan `docs/superpowers/plans/2026-12-06-accounts.md`).

### What changed

| File | Change |
|---|---|
| `backend/app/models.py`, `alembic/versions/0004_accounts.py` | `Profile.account_email`, `password_hash`, `email_verified_at`; tables `email_tokens`, `login_attempts`, `sent_emails` |
| `backend/app/passwords.py` | scrypt hashing (stdlib); checking an unknown account costs the same as a wrong password |
| `backend/app/accounts.py` | Email normalising, emailed link tokens (verify 24 h, reset 1 h, single use), login limits, daily clean-up |
| `backend/app/routers/account.py` | `POST /auth/signup`, `/verify`, `/resend-verification`, `/login`, `/forgot-password`, `/reset-password` |
| `backend/app/routers/auth.py` | Google sign-in opens the account with the same email; drops the password of an unconfirmed sign-up |
| `backend/app/routers/profile.py` | `POST /profile` answers 410 (no new anonymous profiles); `DELETE /profile/{id}` with `confirm=DELETE` |
| `backend/app/notifications/outbox.py` | Every email counted; digests stop at `EMAIL_DAILY_CAP` (400), account emails always go |
| `backend/app/fetchers/manager.py` | Daily maintenance also runs the account clean-up |
| `frontend/src/components/AccountPanel.jsx`, `authlinks.js`, `App.jsx`, `LandingPage.jsx`, `api.js` | Sign in / create account / forgot / new password; banner for anonymous profiles; delete account |

### Tested

- `python -m pytest`: 244 passed. `npm test`: 21 passed. `npm run build` works.
- New tests failed first: sign-up → verify → login, email case, wrong vs unknown email give the same answer,
  6th failure per email and 21st per IP get 429, tokens work once and expire, reset revokes every sign-in,
  linking an anonymous profile (and not someone else's), Google joining accounts (pre-hijack guard),
  deletion, clean-up, the daily email cap.
- On the Docker stack (Postgres): sign-up, link from the API log, verify, login, reset (old token → 403), delete.

### Learned

- **Pre-account hijacking:** someone can sign up with your address before you do. They can't confirm it, but the
  final review showed two ways they could still get in: a Google sign-in that adopted their account (their browser
  token kept working), and the owner clicking the confirmation email the squatter triggered (their password kept
  working). Now an unconfirmed sign-up is only a claim: a new sign-up or a Google sign-in with that address releases
  it, and confirming needs the link **and** the password chosen at sign-up.
- **Account emails are an attack surface:** without limits, a script can burn the Gmail quota through
  forgot-password. Each address gets at most one link a minute, each IP at most 20 account requests or failed
  logins in 15 minutes, and account emails stop 80 above `EMAIL_DAILY_CAP`.
- A Python script that edits several files stops at the first failed assertion: the edits after it never happen.
  Check every file's diff, not just the commit.

## Step 13: Structured CV, import and editor (2026-12-06)

### Why

People want to edit their CV section by section and print it, and matching should use it
(design doc §7.2, plan `docs/superpowers/plans/2026-12-06-cv-editor.md`).

### What changed

| File | Change |
|---|---|
| `backend/app/models.py`, `alembic/versions/0005_cv_documents.py` | `cv_documents` (one base, up to 20 tailored), `ai_usage`, `profiles.ai_consent_at` |
| `backend/app/cvdoc.py` | The CV schema (header + typed sections, size limits), `cv_text`, `sync_profile`, blank and raw-text drafts |
| `backend/app/routers/cv.py` | Owner-only CRUD, blank draft, import, AI consent; saving the base CV refreshes the profile fields matching uses |
| `backend/app/llm.py` | OpenAI-compatible client (Groq by default), off without `LLM_API_KEY`; every failure is `Unavailable` |
| `backend/app/cvimport.py` | PDF/DOCX text (python-docx added), LLM structuring validated by the schema |
| `frontend/src/components/CVEditor.jsx`, `CVPreview.jsx`, `cvedit.js`, `index.css` | "My CV" tab: import or blank, consent screen, form + live preview, autosave, two templates, print |

### Tested

- `python -m pytest`: 270 passed. `npm test`: 25 passed. `npm run build` works.
- New tests failed first: schema limits and unknown types, sync into the profile (and matches change), one base CV,
  20 tailored, another user's document is 404, 200k-character cap, DOCX/PDF/bad files, no AI without consent,
  quotas (per user and global), AI failure falls back and costs no quota.
- Not run: migration 0005 on the Docker Postgres (the PC was low on memory); the migrations test runs it on SQLite.

### Learned

- Copying the base CV into the profile's existing fields made "matching uses the CV" a few lines, with no change to
  the matcher, alerts or insights.

## Step 14: Deploy on Render's free plan, email through Brevo (2026-12-06)

### Why

Oracle refused every Always Free A1 instance in Mumbai ("Out of capacity", 2 OCPU and 1 OCPU). The owner needs $0,
so the API goes back to Render's free plan. Render's free plan blocks outbound SMTP (ports 25, 465, 587, since
September 2025), has no background workers, and its Postgres expires after 30 days.

### What changed

| File | Change |
|---|---|
| `backend/app/notifications/email_sender.py`, `config.py` | `BREVO_API_KEY`: email goes through Brevo's HTTP API over HTTPS; SMTP stays for Oracle |
| `backend/app/routers/jobs.py` | `POST /jobs/run-scheduled` (admin): runs the worker's schedule (`worker.run_once`) |
| `.github/workflows/scheduled.yml` | Calls it every 6 hours (the work itself is due every 24 h / 72 h) |
| `.github/workflows/uptime.yml` | Every 6 hours instead of 30 min: a frequent ping would just keep the free service awake |
| `backend/app/migrate.py`, `docker-entrypoint.sh` | Start-up migrations stamp the pre-Alembic Neon database as 0001, then upgrade |
| `backend/Dockerfile` | Port from `PORT`, workers from `WEB_CONCURRENCY` (Render: 1 worker in 512 MB) |
| `render.yaml` | Blueprint: Docker web service, free plan, Singapore |
| DEPLOY, CONTEXT, AGENTS, both `.env.example` | Render + Neon + Brevo steps and limits |

### Tested

- `python -m pytest`: all pass. New tests failed first: Brevo request shape, Brevo error and timeout return False,
  `run-scheduled` refuses visitors, runs what is due off the event loop and nothing the second time, start-up
  migration adopts a pre-Alembic database and builds an empty one.
- The start command expands to port 10000 / 1 worker with Render's variables and 8000 / 2 without.
- Not run: a real Render deploy, a real Brevo email, the Docker image build (the PC was low on memory).

### Learned

- Free hosts restrict outbound SMTP. An HTTPS email API works anywhere.
- Keeping the schedule in the database (`fetch_runs`) let a cron job replace the worker with one endpoint.

## Step 15: Tailor my CV for a job (2026-12-06)

### Why

The core feature of the launch plan (design doc §7.3): one click to fit the base CV to a job, without the CV ever
claiming something the person didn't write.

### What changed

| File | Change |
|---|---|
| `backend/app/tailor.py` | Prompt (job and CV marked as untrusted data); the model returns only a summary, bullets per experience/project item, a skill order, missing keywords and notes. Guards: facts are copied from the base CV; a skill not on the CV goes to missing keywords; a summary or item that adds a skill or a number is dropped |
| `backend/app/jobtext.py` | Job text from a link: Greenhouse, Lever and Ashby through their public APIs; other sites only if not blocked and robots.txt allows; SSRF checks (public IPs only, ports 80/443, 3 redirects re-checked, 5 s, 2 MB) |
| `backend/app/routers/cv.py` | `POST /cv/{id}/tailor` (`job_id`, `text` or `url`): consent, 3 a day (`AI_TAILORS_PER_DAY`), the 20-copy limit checked before the AI call; saves a `tailored` document; before/after match score. Without AI: the keyword gap and score |
| `backend/app/models.py`, migration 0005 | `cv_documents.job_id` `ON DELETE SET NULL` (0005 was never deployed, so it was edited in place) |
| `backend/app/config.py`, env examples | `AI_TAILORS_PER_DAY`; default `LLM_MODEL` is `openai/gpt-oss-20b` (Groq's models page now lists llama-3.3-70b-versatile as Enterprise) |
| `frontend/src/components/TailorPanel.jsx`, `CVEditor.jsx`, `cvedit.js` | Tailor panel (paste, link or a job from the lists), consent once, result with score change, notes, "add only if true" keywords, compare with the base CV; switch between the base and tailored CVs, delete a tailored one |
| `JobCard.jsx`, `BrowseJobs.jsx`, `JobFeed.jsx`, `App.jsx`, `api.js` | "Tailor my CV" on every job opens the CV tab with that job |

### Tested

- `python -m pytest`: 330 passed. `npm test`: 31 passed. `npm run build` works.
- Each guard has a test that feeds the fake model an invented title, skill or number. The FK test failed on the old
  migration and passes on the new one.
- Not run: a real Groq call, a real job URL.

### Groq terms (read 2026-12-06)

Services Agreement §4.2: Groq may not train on inputs or outputs. "Your data" page: no retention by default, and all
customers may turn on Zero Data Retention. Nothing read forbids production use on the free plan, but the AI Policy
page wasn't read and free-plan limits weren't shown publicly. Read both in the Groq console before setting `LLM_API_KEY`.

### Learned

- Letting the model return only wording, and copying facts in code, removes a whole class of fabrication checks.

## Step 16: More licensed job sources (2026-12-06)

### Why

JSearch's free quota was the only live source. The design doc (§6.1) lists sources whose terms allow showing their
jobs on our site; their terms were re-read on 2026-12-06 (Himalayas terms §113, Remote OK's API `legal` entry and
/legal page, the Greenhouse, Lever and Ashby job-board API docs).

### What changed

| File | Change |
|---|---|
| `backend/app/fetchers/feeds.py` | Himalayas (cursor, 10 pages), Remote OK, Greenhouse/Lever/Ashby boards; honest User-Agent, 3 tries with backoff; only jobs open to Bangladesh and tech jobs (2+ skills) |
| `backend/app/fetchers/manager.py` | Sources `himalayas`, `remoteok`, `boards`, and `feeds` (all three in one run); per-source stats; saves `apply_url` and `source_attribution_url` |
| `backend/app/worker.py` | `feeds` every 24 hours: one alert email a day at most for them |
| `backend/app/models.py`, migration 0006 | `Job.apply_url`, `Job.source_attribution_url`; `company_boards` table |
| `backend/app/routers/jobs.py` | Admin `GET/POST/DELETE /jobs/boards` (slug checked against `[A-Za-z0-9_-]`) |
| `backend/app/schemas.py` | `JobOut` sends `source`, `apply_url`, `source_attribution_url` |
| `frontend/src/jobmeta.js`, `JobCard.jsx`, `BrowseJobs.jsx`, `Applications.jsx` | Apply uses `apply_url`; a "via Himalayas / Remote OK / <company> careers" link, followed and with the referrer |
| README, DEPLOY, CONTEXT, AGENTS | Sources, the boards API, the terms rules |

### Tested

- `python -m pytest` and `npm test` pass; `npm run build` works. Fetchers are tested with an `httpx.MockTransport`:
  location and tech filters, the legal entry, unlisted Ashby jobs, a failing board, the stored links, admin-only boards.
- Not run against the real APIs. Himalayas' cursor parameter name (`cursor`) is from its docs and wasn't tried live.

### Learned

- Running the three feeds as one scheduled job keeps alert emails to one a day without changing the alert code.

## Step 17: Landing page, privacy policy and terms, load test (2026-12-06)

### Why

Plan 6 of the launch (design doc §7.4, §7.5, §9, §13): a landing page that says what the product does with real
numbers, the legal pages a public service needs, an 18+ check, and a way to measure capacity.

### What changed

| File | Change |
|---|---|
| `backend/app/routers/site.py` | `GET /stats` (open jobs, added in 7 days, companies, sources; cached 10 min); `GET /about` (operator, `CONTACT_EMAIL`, Bangladesh law, 18+) |
| `backend/app/schemas.py` | Sign-up requires `adult: true` |
| `backend/app/models.py`, migration 0007 | Indexes on `jobs.deadline` and `jobs.last_seen_at` (`jobs.source` already had one) |
| `backend/loadtest/locustfile.py` | Locust: `/jobs`, `/stats`, `/match/{id}` with a test account's token |
| `frontend/src/components/LandingSections.jsx`, `LandingPage.jsx` | New promise, live numbers, how it works, a labelled before/after example, sources with links, privacy in plain words, FAQ |
| `frontend/src/components/LegalPage.jsx`, `main.jsx` | Privacy policy and terms at `#/privacy` and `#/terms` (hash links work on any static host) |
| `frontend/src/components/SiteFooter.jsx` | Privacy, Terms, License and Source code on every screen (was SourceFooter) |
| `frontend/src/components/AccountPanel.jsx`, `api.js` | "I am 18 or older and agree to the Terms and Privacy Policy" box; the same note under Google sign-in |
| README, CONTEXT, AGENTS, `backend/.env.example` | Features, deployment choices, `CONTACT_EMAIL` |

### Tested

- `python -m pytest`: 343 passed. `npm test`: 32 passed. `npm run build` works.
- New tests: stats count only open jobs and leave out samples, the 10-minute cache, `/about` reads the env var,
  sign-up without the 18+ confirmation is refused. The new indexes are checked by the migration-matches-models test.
- Not run: the load test (needs a staging copy and `pip install locust`), a visual check of the new pages.

### Learned

- The privacy policy has to follow the code: it lists every table that holds personal data and every provider, so
  AGENTS.md now says to update it with them.

## Step 18: CV import fixes after the first live test (2026-12-09)

### Why

The first import on the live site came back as raw text in one box, and its PDF had a blank first page. The page's
copy of the profile was loaded before `LLM_API_KEY` was set, so it never asked for AI consent and the server answered
`no_consent`. A failed AI call left no trace in the logs, and one small slip in the model's JSON threw the whole
answer away.

### What changed

| File | Change |
|---|---|
| `frontend/src/components/CVEditor.jsx` | When the server answers `no_consent`, ask for consent then (declining still imports the text) |
| `backend/app/cvimport.py` | `_clean()` fixes the answer's shape before validation: null, numbers, lists, unknown section types (kept as custom with their heading), extra keys, over-long fields; an answer with no content still fails |
| `backend/app/routers/cv.py` | Log why AI import or tailoring failed |
| `backend/app/cvimport.py`, `backend/app/tailor.py` | Failure messages name the fields, never the values (CV text stays out of logs) |
| `frontend/src/index.css` | Entries may split across pages (a long entry kept whole left page 1 blank); headings stay with what follows |

### Tested

- `python -m pytest`: 349 passed. `npm test`: 32 passed. `npm run build` works.
- New tests: an answer with slips is fixed field by field; an empty answer is still a failure; a failed import is
  logged without the CV text.
- Not checked: a real Groq import, and printing in a browser.

### Learned

- The page's profile can be older than the server's settings: decide from the server's answer, not the cached flag.

## Step 19: Hide jobs posted more than 90 days ago (2026-12-09)

### Why

The live site listed jobs posted months ago that no longer hire. 157 of its 184 jobs came from the pre-Alembic database
with no source and no posting date, and their age counted from the day they were copied (27 Nov). JSearch was asked for
jobs of any age, and no source's posting date was stored.

### What changed

| File | Change |
|---|---|
| `backend/app/models.py`, migration 0008 | `Job.posted_on`; rows with no source become `source = 'old'` |
| `backend/app/deadlines.py`, `config.py` | `open_jobs_filter` hides `old` rows and jobs without a deadline posted more than `JOB_MAX_POSTED_DAYS` (90) ago; `posted_too_long_ago()` |
| `backend/app/fetchers/jsearch.py` | `date_posted=month`; posting date from `job_posted_at_timestamp` or `job_posted_at_datetime_utc` |
| `backend/app/fetchers/feeds.py` | Posting date from Himalayas `pubDate` and Remote OK `epoch`/`date`; company boards send none (they list only open roles) |
| `backend/app/fetchers/manager.py` | Skips jobs posted too long ago (`too_old` count); a fetch that lists an `old` row again gives it its source and date |
| `.env.example` (both), README, DEPLOY, CONTEXT | `JOB_MAX_POSTED_DAYS` |

### Tested

- `python -m pytest`: 354 passed.
- New tests: 89 vs 91 days, a deadline ahead overrides the posting date, company boards without a date stay,
  `old` rows hidden and brought back by a fetch, too-old jobs skipped at fetch, posting dates from each feed, and the
  migration marks pre-Alembic rows `old`.
- Not run: a real fetch.

### Learned

- "Still listed" isn't "still hiring" for aggregators: their posting date has to count too.

## Step 20: CV import by rules, tailoring without AI, stricter rewrite checks (2026-12-09)

### Why

On the live site the CV import put a whole CV in one box and tailoring gave only a keyword list whenever the AI
failed. Most CVs follow simple patterns that rules can read, a CV can be tailored by reordering what the person
wrote, and the rewrite guards only caught new skills and numbers ("led a team" slipped through). The approach and
word lists are adapted from roybipro/resume-tailor (MIT); design in
`docs/superpowers/specs/2026-12-09-rules-import-and-tailoring-design.md`.

### What changed

| File | Change |
|---|---|
| `backend/app/cvparse.py` | **New.** Rules parser: headings (known names or ALL CAPS; unknown ones kept as custom sections), header contacts, entries by dates / `|` / sentence end, wrapped lines joined, two-column skill lines split, both education layouts |
| `backend/app/routers/cv.py` | Import: rules first (`reason "rules"`), AI only when they find fewer than 2 sections. Tailor: always saves a tailored CV; the 20-copy limit applies to both paths |
| `backend/app/rank.py` | **New.** BM25 + skill bonus; `deterministic()` reorders bullets, projects (experience keeps its order) and skills without changing text |
| `backend/app/rewrite_rules.py` | **New.** `rewrite_problems()` (closed synonyms, scope words, negations, numbers, from/to direction), `summary_problems()` |
| `backend/app/tailor.py` | Each rewritten bullet is matched to its original and checked alone; a failing one keeps the original; left-out bullets stay; the prompt states the rules |
| `frontend/src/components/CVEditor.jsx` | No consent question before import; asked only if the server needs AI |
| `frontend/src/components/TailorPanel.jsx` | Always shows the tailored CV; says when it was reordered without AI |
| `THIRD_PARTY_NOTICES.md` | **New.** MIT notice for the adapted code |
| README, AGENTS, CONTEXT | The above |

### Tested

- `python -m pytest`: 408 passed. `npm test`: 32 passed. `npm run build` works.
- A fresh reviewer read the whole branch; its 7 critical and important findings (entries merging without full stops,
  slow regexes on hostile files, spelled-out numbers, scope words out of context, caps entries read as headings,
  bracketed skills split, an invalid tailored CV saved) each got a failing test first, then a fix.
- New tests: two fake CVs in the two common layouts (every word kept, sections, entries, skills, education, inline
  bullets), import without AI, BM25 and alias bonus, the reorder never changes or drops text, faithful rewrites pass
  and seven kinds of unfaithful ones fail, per-bullet fallback, left-out bullets kept.
- The owner's real CV (a PDF on this machine, not committed) parsed into its 8 sections correctly.
- Not checked: a real Groq tailoring, the live site.

### Learned

- Test with a real file before calling an import done: the fake CVs passed while the real one had two-column skills
  and a degree-first education layout.

## Step 21: CV templates (PDF and Word) and reviewing the AI's changes (2026-12-16)

### Why

The owner: the tailored CV "looks like a single page with contents", not a CV, because the only output was the
browser's print of the preview. roybipro/resume-tailor (MIT) renders fixed templates with Typst and lets the person
accept or reject each AI change; both are ported. Design: `docs/superpowers/specs/2026-12-16-cv-templates-and-review-design.md`.

### What changed

| File | Change |
|---|---|
| `backend/app/render/pdf.py`, `templates/cv.typ`, `fonts/` | **New.** Typst PDF in-process from a JSON data file (CV text never becomes markup); classic, modern (bundled Inter, OFL), compact; at most 2 renders at once; over 30,000 characters refused |
| `backend/app/render/docx.py` | **New.** Plain Word file: headings, bullet paragraphs, no tables |
| `backend/app/textdiff.py` | **New.** Word diff, ported from resume-tailor |
| `backend/app/tailor.py` | Records each kept AI rewrite and summary (`Tailored.review`) |
| `backend/app/models.py`, `alembic/versions/0009_cv_review.py` | `CVDocument.review` (JSON text, nullable) |
| `backend/app/routers/cv.py` | `GET …/documents/{id}/pdf` and `/docx`; `POST …/documents/{id}/review/{change_id}`; `review` with diffs in every document; `compact` template |
| `frontend/src/components/ReviewPanel.jsx`, `src/cvreview.js` | **New.** Review list with Accept / Reject / Accept all; reject restores the original in the edited CV |
| `frontend/src/components/CVEditor.jsx`, `src/api.js`, `src/index.css` | Download PDF / Word buttons, compact template |
| `backend/requirements*.txt` | `typst==0.15.2` |
| THIRD_PARTY_NOTICES, README, AGENTS, CONTEXT | The above |

### Tested

- `python -m pytest`: 438 passed. `npm test`: 36 passed. `npm run build` works.
- The owner's real CV (local file, not committed) rendered in all three templates and checked by eye: compact fits
  one page, classic and modern two.
- In the browser against a local API: review panel, Reject restores the original, Accept all, PDF download.
- Not checked: the `typst` wheel installing on Render (the manylinux x86_64 wheel exists), a real Groq tailoring.

### Learned

- The editor autosaves the whole CV, so a server-side "undo" would race with it: the undo belongs where the edits are.

### Review fixes (after the push)

A fresh review of the branch found four problems, each fixed with a test that failed first:

- **Word download 500 on pasted text:** a soft line break from Word arrives as `\v`, which python-docx refuses.
  `render/pdf.py` `checked_payload` turns `\v`/`\f` into spaces and drops other control characters for both files.
- **Render cost bounded by structure too:** 50 jobs x 10 one-letter bullets is under the character limit but took
  minutes in python-docx. Both files now refuse over 150 entries or 300 bullets, and Word renders share the two
  render slots with PDF.
- **Two quick decisions:** the review buttons are disabled while one is in flight, and the server locks the row.
- **Reject recorded before the restored text was saved:** `cvreview.decideChange` saves the restored CV first and
  records "rejected" only after the save succeeds.

Tests: `python -m pytest` 441 passed, `npm test` 40 passed, build works; both Rejects clicked back to back in the
browser: both stored as rejected and both originals saved.

Deferred (minor): Reject matches by text, so identical text in another entry can be the one restored; a change whose
line was edited stays pending until accepted; empty bullets print a lone marker; Bangla text shows boxes in the PDF
with no warning; downloads stay disabled after a failed autosave until the next edit.


## Step 22: Replace the saved CV from a file (2026-12-16)

### Why

The owner's CV came out as one "From your file" block in every template. It was imported on 2026-12-08, before the
rules import (step 20), and once a CV was saved the editor offered no way to import again: the import button only
showed before the first save. Uploading in the profile form doesn't touch the CV either (it stores the PDF for
matching), so the dump stayed.

### What changed

| File | Change |
|---|---|
| `frontend/src/components/CVEditor.jsx` | "Replace from a PDF or Word file" on the saved CV: the import opens as a draft to check, and Save replaces the CV in place (tailored copies stay) |
| `frontend/src/cvedit.js` | `saveBase`: create the first CV, otherwise update the existing one with its template (a second base CV is refused with 409) |

### Tested

- `npm test`: 42 passed; `npm run build` works.
- Live API, with the owner's uploaded PDF: the import answers `reason: "rules"` with proper sections.
- Locally in the browser: a saved CV replaced from the owner's portfolio PDF (local test database): one PUT to the
  same document, 8 sections, and the modern PDF reads as a CV.

### Learned

- An import that only runs once can't recover from a bad first import; every import path needs a way back in.


## Step 23: Review fixes: confirmed alert emails, quieter account emails, CV contact details, phone layout (2026-12-26)

### Why

A review of the code and the live site found these, each now covered by a test that fails on the old code:

- **Alert and reminder emails went to any address typed in the profile.** One account could send our digests,
  with its own text in them (profile name, application notes), to a stranger.
- **Forgot-password and resend answered later for real accounts**, because the email was sent before the answer.
  The delay showed which addresses have an account.
- **CV upload stalled the server:** an `async` route ran pdfplumber and spaCy in the event loop, so every other
  request waited while a PDF was read.
- **Job links:** a malformed link (`:99999`, `http://[::1/`) gave a 500; a slow server could hold a fetch for a long
  time (the 5 s limit is per read); robots.txt was read whole before its size check; and the tailored-CV limit was
  checked after the link was fetched.
- **Profile fields had no length limits.** A 5,000-character name was accepted, then broke `/cv/{id}/blank`; on
  Postgres a value longer than its column is a 500.
- **Matching read the profile's skills again for every job**, and the application list made one query per entry.
- **The uploaded CV's name and city were ignored**, so a new account stayed "Your Profile" and the location signal
  had nothing to compare.
- **Landing page scrolled sideways on phones:** the blurred background circles are 384 px wide.
- **Accessibility:** the CV drop zone couldn't be opened from the keyboard, the profile panel had no dialog role,
  no Escape and an unlabeled close button, and error messages weren't announced.

### What changed

| File | Change |
|---|---|
| `backend/app/accounts.py` | `confirmed_alert_email()`: the alert email only if it is the confirmed sign-in email or the Google email |
| `backend/app/notifications/alerts.py`, `reminders.py` | Send only to `confirmed_alert_email()`; skip profiles without one |
| `backend/app/routers/account.py` | Sign-up, resend and forgot-password emails go out in `BackgroundTasks` (own session), after the answer |
| `backend/app/routers/profile.py` | `upload_cv` is a plain `def`; education cut to the column size; an empty name and location are filled from the CV's contact block (`cvparse` header; a name must look like one); the answer carries `name_guess`, `location_guess` |
| `backend/app/schemas.py` | `ProfileCreate` has length limits matching the columns; `ProfileOut` stays unlimited (`ProfileBase`) so older long rows still load |
| `backend/app/jobtext.py` | Malformed links raise `JobTextError`; 15 s deadline for the whole fetch; robots.txt streamed with a 512 KB cap |
| `backend/app/routers/cv.py` | The tailored-CV limit is checked before the job link is fetched |
| `backend/app/nlp/matcher.py` | `_profile_skills()` cached per profile text |
| `backend/app/routers/shortlist.py` | `joinedload(Shortlist.job)` |
| `frontend/src/components/LandingPage.jsx` | Hero `overflow-hidden`; drop zone is a keyboard button; errors `role="alert"`; shows the name and location found |
| `frontend/src/App.jsx` | Profile panel: `role="dialog"`, Escape and a click beside it close it on every screen size, labeled close button, `aria-current` on tabs |
| `frontend/src/components/AccountPanel.jsx`, `ProfileForm.jsx`, `LandingSections.jsx` | Input labels, `maxLength` matching the server, alert email hint, `dt` before `dd` |
| `backend/tests/*` | Tests for each fix; `make_profile(account_email=...)` |

### Tested

- `python -m pytest`: 458 passed; `npm test` 42 passed; `npm run build` works.
- With the new code removed (tests kept), the new tests fail.
- Locally against the API: sign-up, the emailed link, CV upload (name and city filled), matches.

### Not changed (worth a decision)

- **Client IP behind Render:** the Dockerfile trusts every `X-Forwarded-For` hop (`--forwarded-allow-ips '*'`), so
  the leftmost, client-written entry is used for the per-IP limits. Which hop is the real client depends on Render's
  proxy chain; check the header on Render before choosing it, or a wrong pick limits many users as one.
- **Repeated sign-ups for one unconfirmed address** each send an email (bounded by the per-IP limit). Refusing them
  would let someone block the real owner's sign-up; a per-address daily count needs a new column.
- **`POST /jobs/seed` is public** on purpose (the "load sample data" button); it only works on an empty job table.

### Learned

- An address a user types is a claim, like an unconfirmed sign-up: only send mail to one the account proved.
- Anything that waits on the mail server inside the request leaks timing; answer first, send after.


## Step 24: CV tailoring that reads like the CV (2026-12-26)

### Why

The owner found the tailor "buggy: it doesn't feel like my CV". Tailoring his own CV (imported from his PDF) to a
backend job showed why:

- **AI rewrites were refused for naming the project's own tools.** A bullet rewritten as "…with FastAPI and
  PostgreSQL…" was dropped because that bullet didn't say FastAPI, though the project's tech line did. Most useful
  rewrites failed this way, so the result was a patchwork of a few changed lines.
- **A tailored summary was refused for one area word** ("backend"), even with a "Backend" skills group on the CV.
- **Without AI, each entry's first bullet moved down.** "Developed a course marketplace…" landed below its own
  details, so every entry read backwards.
- **Links were lost on import.** "LinkedIn | GitHub | Portfolio" and each project's "Live Demo" are links in the
  PDF, but only their words were kept: the generated CV had dead words and no demo links.
- **Entries in other sections lost their shape.** A hackathon's "Title | tools  Oct 2026" stayed one plain line.
- **"Match score: 74 → 74"** looked like nothing happened; a reorder can't change which skills a CV states.

### What changed

| File | Change |
|---|---|
| `backend/app/rewrite_rules.py` | `rewrite_problems(..., context, allowed_words)`: a skill named in the same entry (tech line, title, other bullets) may appear in its bullets; every other word, number, scope word and negation still has to come from the bullet itself. `group_words()`: a summary may name the CV's own skill group areas |
| `backend/app/tailor.py` | Bullets are checked with their entry as context; the summary with the skill group words |
| `backend/app/rank.py` | Each entry's first bullet stays first; the others are reordered |
| `backend/app/cvimport.py` | `pdf_links()`: the PDF's link words and addresses (http, https, mailto only), in reading order |
| `backend/app/cvparse.py` | `parse_cv(text, links)`: header link words become short addresses ("github.com/asha"); "Live Demo" / "Source Code" on an entry go to its text as "Live Demo: app.example.com"; in a custom section a line with bullets under it is an entry (title, tools, date) |
| `backend/app/routers/cv.py` | The import passes the PDF's links |
| `backend/app/render/templates/cv.typ` | Emails, header addresses and "Label: address" lines are clickable; each header detail is boxed so an address never breaks across lines |
| `frontend/src/cvlinks.js`, `components/CVPreview.jsx` | The preview links the same text the PDF does |
| `frontend/src/components/TailorPanel.jsx` | "Match score stays 74: the order and wording changed, not the skills…" when the score doesn't move |
| `frontend/src/cvedit.js` | Custom entries show a subtitle and date; labels for a project's extra line |

### Tested

- `python -m pytest`: 468 passed; `npm test`: 43 passed; `npm run build` works. The new tests fail without the
  new code.
- The owner's own PDF, imported and tailored to a junior backend job locally: links and demo links come back and
  are clickable in the PDF, hackathons print as entries, each project's first bullet stays first, and a typical AI
  answer now keeps the FastAPI rewrites and the summary (3 bullet rewrites and the summary pass, against 2 before).

### Note

A CV saved before this keeps its dead link words: "Replace from a PDF or Word file" imports it again with links.

## Step 25: Fixes from using the live site (2026-12-26)

The whole signed-in site was used as a student would: Matches, All Jobs, My CV (import and tailor), Applications,
Insights and the profile panel.

### What was wrong

- **Tailoring changed nothing for a CV saved by an old import.** Such a CV is one "From your file" section of plain
  text, so there were no entries, bullets or skill groups to reorder or reword: the tailored copy came out the same.
- **"Computer Vision" as a matched skill on web jobs.** The alias "cv" matched "send your CV/resume" and "CV:".
- **Raw HTML and styled letters in job titles:** "Digital Marketing &#038; IT Support", "𝗛𝗶𝗿𝗶𝗻𝗴: 𝗔𝗜 𝗧𝗲𝗰𝗵 𝗟𝗲𝗮𝗱",
  "Job Title: Junior Software Engineer".
- **The same job twice** when two sources spell the company differently ("Sefbee Tech Limited" / "SefBee Tech").
- **"Remote (Albania, Algeria, …" cut mid-word** on job cards, and counted as a place called "Remote (Albania" in
  Insights.

### What changed

| File | Change |
|---|---|
| `backend/app/cvparse.py` | `is_raw()` spots a CV still in one block of text; `split_raw()` sorts it into sections by the import rules, keeping what the person typed in the header |
| `backend/app/routers/cv.py` | Tailoring sorts a one-block CV into sections first (the saved base CV is left as it is); `POST /cv/{id}/split` returns the saved CV sorted into sections as a draft, saving nothing |
| `frontend/src/components/CVEditor.jsx`, `cvedit.js`, `api.js` | A one-block CV shows "Split into sections": the result opens as a draft to check before it replaces the CV |
| `backend/app/nlp/extractor.py` | "CV" near résumé words (resume, cover letter, send, apply, your…) or as a label ("CV:") is not Computer Vision |
| `backend/app/jobclean.py` (new) | Entities decoded, styled letters made plain (NFKC), "Job Title:" labels removed; company and title keys for duplicates ignore case, punctuation and Ltd/Limited/PLC |
| `backend/app/fetchers/manager.py` | New jobs are stored clean; duplicates are found with those keys |
| `backend/app/schemas.py` | `JobOut` shows title, company and location clean, so jobs stored before this read right too |
| `backend/app/insights.py` | Every "Remote (…)" location counts as Remote |
| `frontend/src/jobmeta.js` and job cards | `shortLocation()`: "Remote (62 countries)" instead of a cut list |

### Tested

- `python -m pytest`: 477 passed; `npm test`: 45 passed; `npm run build` works.

### Note

Jobs already stored twice stay until they close; new copies are no longer added.

## Step 26: The AI step, job board titles and jobs listed twice (2026-12-26)

### What was wrong

- **AI tailoring failed on every live run**, and the app only said "The AI couldn't answer just now". Groq's free
  plan gives gpt-oss-20b 8,000 tokens a minute, prompt and answer budget together (its rate-limits page,
  2026-12-26). A tailoring prompt could hold 20,000 characters of job text plus the CV, with no answer budget
  set; an import prompt could hold 30,000 characters. The server logs weren't checked, so this is the likely
  cause, not a confirmed one: the new log line names the real one.
- **Bdjobs titles** read "Title - For Acme Ltd - Job ID: 1566823" under the company "Bdjobs.com", and one title
  started with a category in Bangla.
- **Jobs stored twice** before step 25 stayed visible.
- **Link words with no address** (LinkedIn, GitHub, Portfolio) came back from an old CV's text with nothing to say so.

### What changed

| File | Change |
|---|---|
| `backend/app/llm.py` | `max_completion_tokens` (`LLM_MAX_OUTPUT_TOKENS`, 3000) and, for gpt-oss, `reasoning_effort: low`; one retry for a busy provider (429) or an answer that isn't JSON; `Unavailable.kind`: key, too_big, busy, timeout, bad_answer, provider. The provider's error code and message are logged, never its `failed_generation` (the person's CV) |
| `backend/app/tailor.py`, `cvimport.py` | Job text sent to the AI capped at 6,000 characters, CV text for the AI import at 12,000; null fields in an answer count as empty |
| `backend/app/routers/cv.py` | Import and tailor answers carry `ai_error`; the log line names the kind |
| `frontend/src/aierrors.js`, `TailorPanel.jsx`, `CVEditor.jsx` | The note says why: "The AI is busy right now: try again in a minute", "This job post was too long for the AI", a refused key… A tailoring without AI no longer says the wording changed |
| `backend/app/jobclean.py` | "- For Acme Ltd - Job ID: 1" comes off the title and Acme becomes the company when a job board was named; a Bangla category in front of an English title is dropped |
| `alembic/versions/0010_job_duplicate_of.py`, `models.py`, `deadlines.py` | `jobs.duplicate_of`: a second copy is hidden from lists and matches but kept for trackers |
| `backend/app/fetchers/manager.py` | `tidy_jobs()` in the daily maintenance: stored open jobs get clean titles and employers, and second copies are hidden (the employer's own posting is kept over a job board's) |
| `frontend/src/cvlinks.js`, `CVEditor.jsx` | A draft whose links are words only says so, and how to add the addresses |

### Tested

- `python -m pytest`: 491 passed; `npm test`: 47 passed; `npm run build` works.

### Note

After the deploy, the Render log line "AI tailoring failed (…)" names the failure if one remains. The tidy runs
with the next job fetch or daily maintenance.

## Step 27: AI rewrites that change nothing, and change notes that weren't true (2026-12-26)

Checked live after step 26: AI tailoring now answers. Two things were off in its result:

- **Three "changes" to review only swapped "-" for a look-alike hyphen** (U+2011), so the review list showed
  rewrites that read the same.
- **The change notes were the model's own words**, such as "Rephrased bullets to use job terms" when no rewrite
  passed the checks, and "missing keywords such as Node.js" for a skill the CV states.

| File | Change |
|---|---|
| `backend/app/tailor.py` | Look-alike hyphens, curly quotes and no-break spaces in the answer are made plain before comparing, so a swap of them is no rewrite. The change notes now say what was applied: a new summary, N reworded bullets, bullets moved up, skills reordered, plus the notes on what was kept |

`python -m pytest`: 492 passed.

## Step 28: Recheck of the tailor and every page, phone and dark mode included (2026-12-26)

Checked live with step 27 deployed: AI tailoring works and its change notes are now true. What was still off:

| File | Change |
|---|---|
| `backend/app/jobclean.py` | A Bdjobs title with a bracket in the employer's name, "… (For Tekvision (BD) Limited) - Job ID: 1563010", now loses the suffix too, and the employer replaces "Bdjobs.com" |
| `backend/app/tailor.py` | Suggested skills get plain hyphens ("production‑ready" showed a look-alike hyphen) |
| `backend/app/routers/cv.py` | Tailoring twice for the same job names the copies "… (2)", "… (3)", so the CV list can tell them apart |
| `backend/app/insights.py`, `frontend/src/jobmeta.js` | "BD" as a location counts as "Anywhere in Bangladesh" in Insights and reads "Bangladesh" in job lists |
| `frontend/src/components/TailorPanel.jsx` | The chosen tab, "Paste the job" or "Job link", now shows as chosen (two border colours clashed, so both looked the same) |
| `frontend/src/App.jsx` | Phone tabs put the icon above the word so all five fit a 360 px screen, and sit in a labelled nav; the profile button has a name when only its initial shows; the profile panel shows four lines of the experience text with "Show all" instead of the whole CV |

### Tested

- `python -m pytest`: 494 passed; `npm test`: 47 passed; `npm run build` works.

## Step 29: Split view and a cleaner look (2026-12-26)

Durjoy asked for a better design and left the choice to me. On a computer the job list used a narrow strip
of the screen, icons were emoji (different on every device), the match score was small and each job had five
buttons that looked equally important.

| File | Change |
|---|---|
| `frontend/src/components/JobRow.jsx` | `SplitView`: on screens 1024 px and wider, the list view shows the jobs on the left and the chosen job in full on the right, which stays in view while the list scrolls. Phones keep the list that opens under each row |
| `frontend/src/components/JobFeed.jsx`, `BrowseJobs.jsx` | Matches and All Jobs use the split view; cards sit two to a row on wide screens. Matches opens with three tiles: the best match, matches posted this week and applications to follow up (a tap opens Applications) |
| `frontend/src/components/Icon.jsx` | Line icons drawn in the text colour, in place of emoji in the tabs, job facts, buttons, theme switch and empty states |
| `frontend/src/components/JobBits.jsx` | `JobActions`, shared by Matches and All Jobs: Apply filled, "Tailor my CV" in the accent colour, the tracking buttons quiet. Company badges take a colour from the name (`jobmeta.companyHue`); the score in list rows is larger |
| `frontend/src/components/ViewToggle.jsx`, `App.jsx` | The list (split) view is the default for new visitors; Matches and All Jobs get a wider page |

### Tested

- `npm test`: 49 passed (company colour and the Matches summary); `npm run build` works.

## Step 30: Review as a tester, an SRE and a user (2026-12-27)

| File | Change |
|---|---|
| `frontend/src/components/JobFeed.jsx` | "Not interested" now takes the job off Matches (it only changed the button before), with "Show them" to bring hidden jobs back. On phones the three summary tiles sit in one short row, so the jobs start near the top |
| `frontend/src/api.js`, `errors.js` | Reads are tried again twice (after 3 s and 8 s) when the server is waking from Render's free-plan sleep; writes never are. A server that still can't be reached says so in plain words instead of "Failed to fetch" |
| `frontend/vercel.json` | Security headers on every page: no sniffing, no framing (clickjacking), a strict referrer, HSTS, and camera, microphone, location and payment turned off |
| `frontend/public/favicon.svg`, `index.html` | A tab icon (the browser asked for one on every load) |
| `frontend/src/jobmeta.js`, `BrowseJobs.jsx` | In the split view, a posting's "•" bullets go on their own lines |
| `backend/app/routers/match.py` | When no job can be scored, the traceback goes to the log and the answer says to try again, instead of showing code paths to the browser. `limit` must be 1 to 100 |
| `backend/app/routers/jobs.py` | `skip` can't be negative and `limit` must be 1 to 1000 |
| `backend/app/main.py` | The health check no longer tells anyone how long ADMIN_KEY is |

### Tested

- `python -m pytest`: 496 passed; `npm test`: 51 passed; `npm run build` works.

## Step 31: The leftovers from step 30 that code can fix (2026-12-27)

| File | Change |
|---|---|
| `backend/app/main.py`, `.github/workflows/uptime.yml` | `GET /health/ready` runs `SELECT 1` and answers 503 when the database can't be reached; the uptime workflow checks it, so a Neon outage fails the run and GitHub emails you. Render still restarts on the cheap `/` |
| `frontend/vercel.json`, `src/csp.test.js` | A Content-Security-Policy: scripts only from the site itself, index.html's theme script (by its hash) and Google sign-in; no plugins, no framing, forms post only to the site. An injected script can't run, so it can't read the sign-in token. A test fails if the theme script changes without its hash |
| `backend/app/jobclean.py` | "DADA(DHAKA) LTD is hiring Software Engineer \| Join" reads "Software Engineer"; "\| Apply now" and "- Join our team" tails come off |
| `frontend/src/cvedit.js`, `CVEditor.jsx` | Tailored CVs made before step 28 that share a title show as "… (2)" in the CV list |

### Tested

- `python -m pytest`: 498 passed; `npm test`: 53 passed; `npm run build` works.

## Step 32: Privacy policy matches where the site runs now (2026-12-27)

The privacy policy and terms already existed (`#/privacy`, `#/terms`, linked from the footer, the landing page and the sign-up and Google sign-in forms). Checked line by line against the code:

| File | Change |
|---|---|
| `frontend/src/components/LegalPage.jsx` | The website is hosted on Vercel, not Cloudflare; hosts keep short request logs with IP addresses; the browser loads fonts from Google Fonts; local storage also keeps the list/cards choice. Date set to 27 December 2026. A comment says the page is a template, not legal advice |
| `frontend/src/legal.test.js` | Fails if the policy stops naming Vercel, Google Fonts (while index.html loads them) or anything the code keeps in local storage |

Still for the operator: set `CONTACT_EMAIL` on Render, or the policy has no address for requests.

### Tested

- `npm test`: 55 passed; `npm run build` works. No backend change.

---

## Step 33: Remaining hardening and operations fixes (2027-01-02)

### Why

Leftovers from the production review that code and docs could fix
without dashboard access: the API trusted no proxy on Render (per-IP
limits saw the proxy, not the visitor), health checks had no standard
liveness/readiness split, and backups, monitoring, the Workers
dashboard and token phase 2 had no written-down setup.

### What changed

| File | Change |
|---|---|
| `render.yaml` | `healthCheckPath: /healthz`; `FORWARDED_ALLOW_IPS` = loopback + private ranges + Cloudflare's published IPv4/IPv6 ranges (never `*`); `REFRESH_TOKEN_ENABLED=false`; optional `SENTRY_DSN` slot |
| `backend/app/main.py` | `GET /healthz` (liveness, no database, no config details) and `GET /readyz` (database check, 503 when unreachable); `/` and `/health/ready` keep working |
| `docker-compose.yml` | Docker healthcheck uses `/healthz`. The uptime workflow still checks `/health/ready` (kept working); switching it to `/readyz` is a one-line manual edit, since the GitHub integration cannot edit workflow files |
| `docs/operations/` | New runbooks: backups (+ manual-only encrypted workflow template `backup-workflow.yml.txt` and its secrets), UptimeRobot/Sentry monitoring, Cloudflare Workers dashboard, token phase 2 |
| `frontend/wrangler.jsonc`, `frontend/package.json` | Dashboard deploy settings in comments; `deploy:cf` scripts pinned to the Wrangler 4 major line (an exact pin needs the lockfile update described in the runbook) |
| `backend/loadtest/k6.js` | k6 version of the Locust checks (p95 < 500 ms) with a guard that refuses production-looking hosts |
| Refresh-token foundation | `refresh_tokens` table + migration 0011, rotation with reuse-revokes-family in `app/security.py`, `POST /auth/refresh` + `/auth/refresh/logout`, issuance in sign-in answers — all behind `REFRESH_TOKEN_ENABLED` (default off), so current sign-in is unchanged. Cookie transport, CSRF, short access tokens and the frontend work are deferred in `docs/operations/token-phase2.md` |
| `backend/tests/test_health_and_refresh.py` | Health probes (incl. database-down 503 with liveness still up) and refresh rotation/reuse/expiry/logout/flag-off/issuance |

### Tested

- New tests above; full verification is CI on the pull request
  (backend pytest + frontend test/build), since this change was made
  through the GitHub API without a local checkout.
- Not done here (needs a human in the dashboards): enabling the backup
  workflow and its secrets, creating UptimeRobot monitors and Sentry
  projects, checking the Workers Builds settings, and the token
  phase-2 cookie work. Each runbook lists its steps and checks.
