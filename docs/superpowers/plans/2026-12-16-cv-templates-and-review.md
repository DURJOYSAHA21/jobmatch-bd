# CV templates and per-change review Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Download any saved CV as a real PDF (three Typst templates) or Word file, and accept/reject each AI change of a tailored CV.

**Architecture:** `app/render/` turns `CVData` into PDF (Typst, in-process, JSON data file) or DOCX (python-docx). `tailor.tailor()` records its AI changes; the route stores them in `CVDocument.review`; the editor shows word diffs and applies Reject in the CV it autosaves.

**Tech Stack:** FastAPI, SQLAlchemy/Alembic, `typst==0.15.2`, `python-docx`, React.

**Spec:** `docs/superpowers/specs/2026-12-16-cv-templates-and-review-design.md`

## Global Constraints

- User text never becomes Typst source: it is written to `data.json` and read with `json("data.json")`.
- `typst.compile(..., ignore_system_fonts=True, font_paths=[FONT_DIR])`; at most 2 renders at once; over 30,000 characters of CV text → 422.
- Paper: A4. Hidden sections and empty items are not rendered.
- Owner-only routes (`require_profile_owner`); tests never hit the network or the LLM.
- Code adapted from resume-tailor keeps the MIT notice; Inter keeps its OFL licence file.
- No Claude attribution in commits.

## Review Focus

1. Typst markup in user text (`#import "x"`, `]`, `*`, `$`) renders literally and never breaks the compile.
2. A CV with every section hidden or empty still renders a valid PDF and DOCX (name only), not a 500.
3. A filename from a title with quotes, slashes or non-ASCII is safe in `Content-Disposition`.
4. Reject when the person edited the bullet afterwards: nothing changes, a message says why.
5. The same bullet text twice in one CV: Reject restores only one occurrence (the first) and the second stays.

---

### Task 1: PDF rendering

**Files:** Create `backend/app/render/__init__.py`, `backend/app/render/pdf.py`, `backend/app/render/templates/{classic,modern,compact}.typ`, `backend/app/render/fonts/Inter-{Regular,Bold,Italic,BoldItalic}.ttf` + `OFL.txt`; modify `backend/requirements.txt`, `backend/requirements-dev.txt`. Test: `backend/tests/test_render.py`.

**Interfaces — Produces:** `pdf.TEMPLATES = ("classic", "modern", "compact")`, `pdf.MAX_TEXT_CHARS = 30_000`, `class RenderError(Exception)`, `class RenderBusy(Exception)`, `render_pdf(data: CVData, template: str) -> bytes`, `render_payload(data: CVData) -> dict` (header + visible, non-empty sections; also used by DOCX).

- [ ] Tests (fail first): `test_each_template_renders_the_cv_as_text` (PDF starts `%PDF`; pdfplumber text has name, a bullet, a skills line), `test_hidden_sections_are_left_out`, `test_typst_markup_in_text_is_literal` (`#import "x" ] * $` in a bullet appears verbatim), `test_an_empty_cv_still_renders`, `test_too_long_is_refused` (RenderError), `test_unknown_template_is_refused`.
- [ ] Implement; `.venv/Scripts/python -m pytest tests/test_render.py` → all pass.
- [ ] Commit.

### Task 2: Word file

**Files:** Create `backend/app/render/docx.py`. Test: `backend/tests/test_render.py`.

**Interfaces — Consumes:** `render_payload`. **Produces:** `render_docx(data: CVData) -> bytes`.

- [ ] Tests: `test_docx_has_headings_and_bullets` (python-docx reads it: paragraph 0 style Heading 1 = name; a Heading 2 per visible section; bullets use "List Bullet"; no tables), `test_docx_of_an_empty_cv`.
- [ ] Implement, tests pass, commit.

### Task 3: Download routes and the `compact` template

**Files:** Modify `backend/app/routers/cv.py` (`Template` adds "compact"; routes). Test: `backend/tests/test_cv_api.py`.

**Interfaces — Produces:** `GET /cv/{profile_id}/documents/{doc_id}/pdf` → `application/pdf`; `/docx` → `application/vnd.openxmlformats-officedocument.wordprocessingml.document`; `Content-Disposition: attachment; filename="<safe>.pdf"` where safe = title reduced to `[A-Za-z0-9 _-]`, max 80, default "cv". RenderError → 422, RenderBusy → 503.

- [ ] Tests: `test_download_pdf_and_docx`, `test_download_uses_the_saved_template`, `test_only_the_owner_can_download` (403), `test_unknown_document_is_404`, `test_download_filename_is_safe` (title `a"b/c\nä`), `test_compact_template_is_accepted`.
- [ ] Implement, tests pass, commit.

### Task 4: Recording and reviewing AI changes

**Files:** Create `backend/app/textdiff.py`, `backend/alembic/versions/0009_cv_review.py`; modify `backend/app/models.py` (`CVDocument.review: Text, nullable`), `backend/app/tailor.py`, `backend/app/routers/cv.py`. Tests: `backend/tests/test_textdiff.py`, `backend/tests/test_tailor.py`.

**Interfaces — Produces:** `textdiff.diff_words(original: str, proposed: str) -> list[dict]` (`{"op": "equal"|"insert"|"delete", "text"}`, lossless); `Tailored.review: list[dict]` (`id` 8 hex, `kind`, `where`, `original`, `proposed`, `status="pending"`); `DocumentOut.review: list[ReviewChange]` with `diff`; `POST /cv/{pid}/documents/{did}/review/{change_id}` body `{"decision": "accepted"|"rejected"}` → `DocumentOut`.

- [ ] Tests: `test_diff_is_lossless_both_ways`, `test_rewritten_phrase_is_one_delete_and_one_insert`; `test_kept_rewrites_and_summary_are_recorded`, `test_rejected_rewrites_and_unchanged_bullets_are_not_recorded`, `test_rules_tailoring_records_nothing`; route `test_tailored_document_lists_its_changes_with_diffs`, `test_a_decision_is_stored`, `test_unknown_change_is_404`, `test_only_the_owner_can_decide` (403), `test_bad_decision_is_422`. `tests/test_migrations.py` still passes.
- [ ] Implement, tests pass, commit.

### Task 5: Editor: downloads, compact, review panel

**Files:** Create `frontend/src/cvreview.js`, `frontend/src/cvreview.test.js`, `frontend/src/components/ReviewPanel.jsx`; modify `frontend/src/api.js`, `frontend/src/components/CVEditor.jsx`, `frontend/src/index.css`.

**Interfaces — Produces:** `rejectChange(data, change) -> data | null` (null when the proposed text is not found; replaces the first match only); `api.downloadCVFile(profileId, docId, format, filename)`, `api.reviewChange(profileId, docId, changeId, decision)`.

- [ ] Tests (`node --test`): `rejectChange` restores a bullet, restores a summary, returns null when edited, touches only the first of two equal bullets, does not mutate its input.
- [ ] Implement: template select gets "Compact"; Download PDF / Download Word buttons; `ReviewPanel` above the editor when the document has pending changes (diff with deletions struck through, insertions highlighted; Accept, Reject, Accept all); `.cv-compact` CSS.
- [ ] `npm test`, `npm run build` pass; commit.

### Task 6: Docs

- [ ] `THIRD_PARTY_NOTICES.md` (templates and diff from resume-tailor, Inter OFL), CHANGES step 21, README, AGENTS repo map, CONTEXT (decision rows, data model), DEPLOY (no new env; bigger build). Full `pytest` and `npm run build`; commit.
