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

