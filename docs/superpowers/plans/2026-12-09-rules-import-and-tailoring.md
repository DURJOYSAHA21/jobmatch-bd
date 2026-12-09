# Rules-based CV import, tailoring without AI, stricter rewrite checks: Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Import CVs into sections without AI, always return a tailored CV (AI or not), and reject AI rewrites that add seniority, new words, negations or moved numbers.

**Architecture:** Three pure-Python modules: `app/cvparse.py` (text → `CVData`), `app/rank.py` (BM25 + skill bonus, deterministic tailoring), and rule checks added to `app/tailor.py` in `app/rewrite_rules.py`. The routers call them; no new dependencies.

**Tech Stack:** FastAPI, Pydantic 2, pytest; React (TailorPanel/CVEditor notes).

**Spec:** `docs/superpowers/specs/2026-12-09-rules-import-and-tailoring-design.md`

## Global Constraints

- Adapted code carries: `# Adapted from roybipro/resume-tailor (MIT, Copyright (c) 2026 Roy Bipro).` and the MIT text goes in `THIRD_PARTY_NOTICES.md`.
- No new dependencies; nothing heavier than the standard library and what `requirements.txt` already has.
- Never drop text from an imported file; unknown headings become `custom` sections.
- Tailoring never changes employers, titles, dates, degrees; never adds a skill or number the base CV lacks (AGENTS.md).
- Tests never call the LLM (monkeypatch `llm.chat_json` / `llm.available`). The owner's real CV is never committed.
- Every change: test first, `python -m pytest` green, `npm run build` works, CHANGES.md step.

## Review Focus

1. A CV whose PDF text has wrapped bullet lines without markers: continuation vs new entry must not merge two projects.
2. A CV with no recognised headings: must fall back (AI or raw text), never return an empty CV.
3. Skills lines with parentheses (`C++ (STL), Python`) and `/` in categories (`AI / ML:`).
4. A rewrite that only reorders words or swaps a synonym must pass; one adding "team" must fail.
5. The deterministic tailored CV keeps every bullet (reorder only): bullet multiset equal to the base.

---

### Task 1: `app/cvparse.py` — rules parser

**Files:** Create `backend/app/cvparse.py`, `backend/tests/test_cvparse.py`, `THIRD_PARTY_NOTICES.md`

**Interfaces:** Produces `parse_cv(text: str) -> CVData` and `found_sections(data: CVData) -> int` (sections with at least one non-empty item).

- [ ] Step 1: tests (fixture `SAMPLE` = a fake CV with the owner's CV's shape: name line, `City, Country | +880 1700 000000 | a@b.com`, `LinkedIn | GitHub`, SUMMARY paragraph over 3 lines, PROJECTS with `Name: Sub | Tech, Tech Live Demo` heads, `•` bullets wrapping onto unmarked lines (one ending in a hyphenated word), SKILLS `Category: a, b` lines incl. `AI / ML:`, EDUCATION `Institution 2023 – 2027 (Expected)` + degree line, `RESEARCH PAPERS (ACCEPTED)` and `ACHIEVEMENTS & ACTIVITIES` bullets):
  - `test_header`: name, email, phone, location; links kept.
  - `test_sections_in_order`: types/headings `summary, projects, skills, education, custom "Research Papers (Accepted)", custom "Achievements & Activities"`.
  - `test_projects_split_and_bullets_joined`: 3 project items; titles; `org` holds the tech list; each has 2 bullets; wrapped lines joined (hyphen repaired: "sentence-embedding").
  - `test_skills_groups`: items `(title, text)` e.g. `("AI / ML", "PyTorch, scikit-learn")`.
  - `test_education_dates`: item with start "2023", end "2027 (Expected)" or end containing 2027; degree line kept as text/bullet.
  - `test_nothing_lost`: every word of `SAMPLE` appears in `cv_text(parse_cv(SAMPLE), visible_only=False)` or the header.
  - `test_no_headings_gives_few_sections`: plain prose → `found_sections(...) < 2`.
- [ ] Step 2: run, expect FAIL (module missing).
- [ ] Step 3: implement (heading synonyms + ALL-CAPS 3–40 chars, header contacts by regex, entry-start rule: date range or `|` or previous bullet ended `.!?`, wrapped-line join with hyphen repair, `Category: list` skills).
- [ ] Step 4: run, expect PASS.
- [ ] Step 5: commit.

### Task 2: import uses the rules first

**Files:** Modify `backend/app/routers/cv.py` (`import_cv`), `frontend/src/components/CVEditor.jsx` (notes), `backend/tests/test_cv_import.py`

**Interfaces:** Consumes `parse_cv`, `found_sections`. `ImportOut.reason` gains `"rules"` (sorted by rules, no AI).

- [ ] Step 1: tests: `test_import_sorts_by_rules_without_ai` (AI available + consent, a DOCX of `SAMPLE` lines → `ai_used False`, `reason "rules"`, no `chat_json` call, no AIUsage row); `test_unstructured_file_still_uses_ai_with_consent` (prose → AI called). Update existing tests whose fixture text now parses by rules (`Asha Rahman` docs) to use prose where they test the AI path.
- [ ] Step 2: run, FAIL.
- [ ] Step 3: `parsed = parse_cv(text)`; `if found_sections(parsed) >= 2: return ImportOut(data=parsed, ai_used=False, reason="rules")`; else existing AI/raw path. Frontend: `IMPORT_NOTES.rules = "We sorted your CV into sections. Check each part against your file, then save."`; `no_consent` re-ask logic unchanged.
- [ ] Step 4: PASS. Step 5: commit.

### Task 3: `app/rank.py` — BM25 and tailoring without AI

**Files:** Create `backend/app/rank.py`, `backend/tests/test_rank.py`

**Interfaces:** Produces `bm25_scores(docs: list[str], query: str) -> list[float]`, `deterministic(base: CVData, job_text: str) -> tailor.Tailored` (changes list explains the reorder; `missing_keywords` = job skills not in base).

- [ ] Step 1: tests: a doc sharing query terms outscores one that doesn't; skill alias bonus (job "Postgres" lifts bullet "PostgreSQL"); `deterministic`: bullets in each experience/project item reordered by score, experience item order unchanged, projects reordered, skills matching the job first, multiset of all bullets/text equal to base, base untouched.
- [ ] Step 2: FAIL. Step 3: implement (tokenize lowercase `[a-z0-9+#.]+`, stopwords, k1 1.5, b 0.75; skill bonus 1.5 per job skill found by `extract_skills` in both). Step 4: PASS. Step 5: commit.

### Task 4: tailoring route always returns a document

**Files:** Modify `backend/app/routers/cv.py` (`tailor_cv`), `frontend/src/components/TailorPanel.jsx`, `backend/tests/test_cv_api.py` or tailor route tests

**Interfaces:** Consumes `rank.deterministic`. `TailorOut.document` set in every path; `ai_used` False with `reason` when rules were used.

- [ ] Step 1: tests: AI off → document saved, `ai_used False`, `reason "no_ai"`, no AIUsage; AI failing → document from rules, `reason "ai_failed"`; MAX_TAILORED check applies to both paths.
- [ ] Step 2: FAIL. Step 3: implement; TailorResult shows `NO_AI_NOTES[reason]` rewritten as "…so we reordered your CV for this job without AI; the wording is yours." when `!result.ai_used`. Step 4: PASS + `npm run build`. Step 5: commit.

### Task 5: stricter rewrite checks

**Files:** Create `backend/app/rewrite_rules.py`, `backend/tests/test_rewrite_rules.py`; modify `backend/app/tailor.py` (per-bullet checks), `backend/tests/test_tailor.py`

**Interfaces:** Produces `rewrite_problems(candidate: str, source: str) -> list[str]` (empty = ok), `summary_problems(summary: str, sources: list[str]) -> list[str]`.

- [ ] Step 1: tests: synonym swap passes ("Built" → "Developed"); reorder passes; adding "team"/"led" fails; new content word ("scalable") fails; skill alias passes ("Postgres" for "PostgreSQL"); negation added/dropped fails; number not in source fails; `from 10 to 5` → `from 5 to 10` fails; summary sentence matching one CV sentence passes, combining two fails. Tailor: a proposal with one bad bullet keeps that bullet's original and uses the good ones (per bullet, matched to source by best word overlap within the item).
- [ ] Step 2: FAIL. Step 3: implement (SYNONYM_GROUPS, SCOPE_WORDS, FUNCTION_WORDS, NUMBER_WORDS, suffix forms from resume-tailor; negation cues not/no/never/without/none/neither/nor/n't/zero). Step 4: PASS (whole suite). Step 5: commit.

### Task 6: docs

**Files:** `CHANGES.md` (step 20), `CONTEXT.md` (decisions table: rules first, tailoring without AI), `AGENTS.md` (rule: rewrite checks in `rewrite_rules.py`), `THIRD_PARTY_NOTICES.md`, README feature lines.

- [ ] Step 1: write; run full `python -m pytest`, `npm test`, `npm run build`; commit.
