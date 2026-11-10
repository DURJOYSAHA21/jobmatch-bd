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

