# CV templates (PDF/Word) and per-change review: design

Date: 2026-12-16. Approved by the owner in chat ("approve").

## Why

The owner: the tailored CV "looks like a single page with contents", not a CV. Today the only output is the
browser's print of the HTML preview. roybipro/resume-tailor (MIT) renders fixed templates to a real PDF with Typst
and to a plain Word file, and lets the person accept or reject each AI change before using the CV. Both are ported.

## Goals

1. **Download PDF** and **Download Word** for any saved CV (base or tailored), next to the existing Print button.
2. Three templates: `classic` (serif), `modern` (sans, accent rule), `compact` (dense one page). The HTML preview
   follows the chosen template closely enough to edit against.
3. A tailored CV made with AI keeps a list of the changes the AI made (each rewritten bullet, the summary), each
   shown as a word diff with **Accept**, **Reject** and **Accept all**. Reject puts the original wording back.

## Non-goals

- resume-tailor's ATS-check report, cover letters, job-ad parsing, browser extension, NLI verifier.
- Bangla (or CJK) glyphs in the PDF: the bundled fonts are Latin only; such text shows as missing glyphs.
- Paper size choice: A4 only (Bangladesh uses A4).
- Reviewing the no-AI reordering: it changes no wording, so its review list is empty.

## Anti-goals

- User text must never become Typst source (it goes in as JSON data, read by the template).
- A render must not be able to take the 512 MB Render instance down: bounded concurrency and input size.
- Reject must never overwrite something the person typed after tailoring.

## Approaches

| Approach | Trade-off | Chosen |
|---|---|---|
| Typst on the server (the `typst` pip package, in-process) + `python-docx` | Real, identical PDFs everywhere, selectable text for ATS; 34 MB wheel; serif fonts only built in | **Yes** (the owner asked to port the templates) |
| Better print CSS only | No new dependency; output still depends on the browser, no Word file | No |
| Review before saving (option B) | Cleaner, but closing the tab loses the result and the AI call | No |
| Review on the saved copy (option A) | One new column; review any time later | **Yes** (owner chose A) |

## Decided

- `typst==0.15.2` (manylinux and Windows wheels, Python 3.9+) in both requirements files. Compiled with
  `ignore_system_fonts=True` and `font_paths=[app/render/fonts]`, so output is the same on every machine.
- Bundled font: Inter 4.1 Regular/Bold/Italic/BoldItalic TTF (SIL OFL 1.1, licence file committed beside them),
  for `modern`. `classic`/`compact` use Typst's embedded New Computer Modern / Libertinus Serif.
- Each render: a fresh temp dir with `main.typ`, `data.json`; deleted afterwards. At most 2 renders at once
  (`BoundedSemaphore`, 10 s wait, then 503). CV text over 30,000 characters is refused (413-style 422).
- Hidden sections and empty items are left out of both PDF and Word.
- Word file: name as Heading 1, section headings as Heading 2, bullets as "List Bullet", everything else plain
  paragraphs. No tables, columns, text boxes, headers or footers.
- Routes (owner only, `require_profile_owner`): `GET /cv/{profile_id}/documents/{doc_id}/pdf` and `/docx`,
  `Content-Disposition: attachment` with a safe filename from the CV title.
- `Template` gains `compact`.
- `CVDocument.review` (Text, nullable; JSON list), migration 0009. Each change:
  `{id, kind: "bullet"|"summary", where, original, proposed, status: "pending"|"accepted"|"rejected"}`.
  `DocumentOut.review` adds `diff` (word ops, port of resume-tailor's `tailor/diff.py`) per change.
- `tailor.tailor()` records a change for each AI bullet it keeps that differs from its source, and for a summary
  it uses; at most 100. The rules-only path records none.
- `POST /cv/{profile_id}/documents/{doc_id}/review/{change_id}` `{"decision": "accepted"|"rejected"}` stores the
  decision and returns the document. 404 for an unknown change.

## Left to the builder (my calls, marked)

- **Reject is applied in the editor**, not on the server: the editor finds the bullet whose text equals the
  proposed text, puts the original back, and saves through the normal autosave; then it records the decision.
  Reason: the editor autosaves the whole CV 1 s after each change, so a server-side rewrite would race with (and
  could be overwritten by) unsaved edits. If the proposed text is no longer in the CV, the editor says "You edited
  this bullet after tailoring, so it wasn't changed back" and records nothing.
- Template look: adapted from resume-tailor's `classic.typ`, `modern.typ`, `compact.typ` to our `CVData` shape.
