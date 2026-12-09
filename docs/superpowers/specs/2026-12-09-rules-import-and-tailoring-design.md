# Rules-based CV import, tailoring without AI, stricter rewrite checks

Approved by the owner on 2026-12-09. Adapted from ideas and word lists in
[roybipro/resume-tailor](https://github.com/roybipro/resume-tailor) (MIT, Copyright (c) 2026 Roy Bipro).

## Why

On the live site the CV import put a whole CV in one box (AI skipped), and tailoring failed whenever the AI call
failed, leaving only a missing-skills list. Most CVs follow simple patterns that rules can read, and a tailored CV can
be built without AI by reordering what the person already wrote. The AI rewrite guards only caught new skills and
numbers; "led a team" slipped through.

## Goals

1. Import a typical CV (headings, date lines, bullets, `Category: a, b` skills) into sections without AI.
2. Tailoring always returns a tailored CV, with or without AI.
3. AI rewrites that add seniority, new words, a negation, or move a number are rejected bullet by bullet.

## Non-goals

Page budget, must-have coverage reservation, cover letters, DOCX/Typst export, NLI or embedding checks (too heavy
for 512 MB), new templates (next step).

## Anti-goals

- Losing any text from the imported file (unknown headings become custom sections; nothing is skipped).
- A tailored CV that states anything the base CV doesn't.

## Approaches

| Approach | Trade-off | Picked |
|---|---|---|
| Vendor their modules with adapters | Drags in their schema, ids and SkillVocab; two models of a CV | No |
| Rewrite each piece for `CVData`, using their rules and word lists | More work, fits our code | **Yes** |

## Design

**1. `app/cvparse.py`: `parse_cv(text: str) -> CVData`**
- Headings: a synonym table (summary, experience, projects, skills, education, certifications, languages, plus
  publications/research/achievements/activities/awards as custom) or an ALL-CAPS line of 3-40 chars. Unknown headings
  become `custom` sections with their own heading.
- Header (before the first heading): name (first line), email, phone, links, location.
- Experience/projects/education: a non-bullet line starts a new item when it holds a date range, a `|`, or follows a
  bullet that ended with `.`/`!`/`?`; otherwise it continues the previous bullet (hyphen repair). Dates go to
  start/end; `a | b` splits title/org (projects: name | technologies).
- Skills: `Category: a, b, c` lines become one item each (title, text).
- Summary and custom: text (custom keeps bullets as bullets).
- Import: rules first; if they find fewer than 2 sections, use AI (consent and quota as before), else raw text.

**2. `app/rank.py`: BM25 + skill bonus**
- `rank_bullets(base, job_text)`; tailoring without AI (`tailor.deterministic(base, job_text)`): within each
  experience/project item bullets by relevance; projects by relevance; experience keeps its order; skills the job asks
  for first. Text is never changed. Used whenever AI is off, failed, without consent or over quota.

**3. Stricter guards in `tailor.py`** (word lists from resume-tailor `grounding/rephrase.py`, `verify/relations.py`)
- Scope words (led, managed, team, senior, …) only if the source bullet has them.
- Closed rephrase: every content word comes from the source bullet, a synonym group, a function word, or a skill alias
  of a skill the source mentions.
- Negation cues (not, never, no, without, …) counted the same in source and rewrite.
- Numbers: each number in the rewrite is in the same source bullet; `from X to Y` keeps its order.
- Summary: each sentence passes the same rules against one sentence of the CV.

## Left to the builder

Exact regexes, the synonym table contents (start from theirs), BM25 parameters (k1 1.5, b 0.75), test fixtures
(a fake CV shaped like the owner's real one; the real CV is never committed).
