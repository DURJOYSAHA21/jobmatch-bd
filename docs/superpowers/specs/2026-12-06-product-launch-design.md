# JobMatch BD: product launch design

Date: 2026-12-06. Status: approved by the owner on 2026-12-06.

## 1. Intent

JobMatch BD becomes a real product for job seekers in Bangladesh, not a demo.
Three things must be true at launch:

1. People have proper accounts (email and password, or Google) and can use them on any device.
2. Before applying, a user can tailor their CV to a specific job in one step, then edit the result in a CV editor.
3. The product runs at **zero hosting cost** and follows every third-party term it depends on.
   The owner said: "this will be an product and we cannot go beyond there terms".

The app should handle at least 5,000 registered users. Section 9 defines what that means.

## 2. Goals, non-goals, anti-goals

**Goals**
- Email/password sign-up with email verification, login, logout and password reset. Google sign-in stays.
- A structured CV per user that can be created from an uploaded PDF or DOCX, or from scratch.
- A CV editor: edit, add, remove, rename and reorder sections, with a live preview and PDF export.
- "Tailor my CV for this job": the job comes from our database, a pasted description, or an allowed URL.
  The result is saved as a new CV version the user can edit.
- Job sources that are all official APIs or public feeds, used within their terms.
- A new landing page that uses real numbers from the database.
- A LICENSE file, a privacy policy and terms of use.
- Docker Compose deployment to one Oracle Cloud Always Free VM. The frontend moves to Cloudflare Pages.

**Non-goals (v1)**
- OCR for scanned PDFs. Users with a scanned CV get an error asking for a text PDF, DOCX, or to start from scratch.
- Employer accounts and employers posting jobs.
- Cover letters and interview prep.
- The "7-agent pipeline" from the pasted spec. Its useful ideas are listed in section 6.4. Its structure is not copied.
- Payments and premium tiers.
- A browser extension.

**Anti-goals (failure even if it works)**
- **Fabrication.** A tailored CV must never add an employer, job title, date, degree, certificate or skill
  that is not in the user's base CV. Rewording and reordering are allowed. Inventing is not.
- **Breaking a source's terms.** That means no scraping, no faked browser User-Agent, no hidden attribution,
  and no use of a source in a way its terms forbid (see section 6).
- **Fake numbers.** The landing page shows only counts computed from the database.
- **Sending CVs to an AI provider that trains on them** without the user being told and agreeing.
- **Surprise bills.** No component can start charging money without the owner choosing to upgrade.

## 3. What exists today (2026-12-06)

FastAPI + SQLAlchemy backend and React (Vite, Tailwind) frontend. It already has: CV upload (PDF, pdfplumber),
skill extraction (spaCy PhraseMatcher + taxonomy), hybrid matching (fastembed MiniLM embeddings stored per job),
Google sign-in with per-browser tokens (`login_tokens`), anonymous profiles with a secret token,
shortlist and application tracker with reminder emails, saved filters, alert emails, insights, and 115 pytest tests.
Hosting: Render free (512 MB, sleeps when idle), Neon Postgres free (0.5 GB), Vercel Hobby, GitHub Actions daily fetch.

**Terms problems found in the current code**
- `backend/app/fetchers/linkedin.py` scrapes LinkedIn's guest endpoint with a spoofed Chrome User-Agent.
- `backend/app/fetchers/bdjobs.py` scrapes BDjobs HTML with a spoofed Chrome User-Agent.
- The frontend is on Vercel Hobby, which is limited to non-commercial use.

## 4. Approaches considered

| | A. Oracle Always Free VM + Docker Compose (chosen) | B. Google Cloud Run + Neon | C. Render free, slimmed |
|---|---|---|---|
| Capacity | 2 OCPU Arm, 12 GB RAM, always on | Scales to zero, free request quota | 512 MB, sleeps after 15 min |
| NLP code | Runs as is (spaCy, fastembed) | Embeddings must move to an API | Embeddings must move to an API |
| Ops work | Owner maintains a VM | Managed | Managed |
| Cost risk | None while within Always Free limits | Bill possible on traffic spikes | None |
| Weak point | Single machine; idle reclaim rule | Cold starts; NLP rewrite | ~50 s wake-up; not acceptable for a product |

The owner picked **A**.

**Verified facts about A** (Oracle docs, read 2026-12-06):
- The Always Free Arm allowance is 1,500 OCPU hours and 9,000 GB hours a month, which is **2 OCPU and 12 GB**.
  It was halved on 2026-06-15.
- Oracle may reclaim an Always Free instance if, over 7 days, CPU p95 < 20%, network < 20% **and** memory < 20%.
  The plan must not inflate usage artificially to dodge this rule, because that goes against the "follow the terms" goal.
  See open question Q2.

## 5. Architecture

```
Browser ── Cloudflare Pages (React static build, free, commercial use allowed)
   │ HTTPS, Authorization: Bearer <token>
   ▼
Oracle A1 VM (2 OCPU / 12 GB, Ubuntu, Docker Compose)
   ├─ caddy     HTTPS (Let's Encrypt), reverse proxy, request size limits
   ├─ api       FastAPI + uvicorn (2 workers), spaCy + fastembed in-process
   ├─ worker    same image; loop: fetch jobs, embed, send alerts and reminders, purge expired data
   └─ postgres  Postgres 16, data on the VM's block volume
        nightly pg_dump → Oracle Object Storage (same tenancy)
LLM: Groq API (OpenAI-compatible) with Zero Data Retention switched on
Email: a dedicated Gmail account over SMTP (see section 8)
```

- **Domains.** No paid domain (owner's decision). The API uses a free DuckDNS subdomain with HTTPS through Caddy.
  The frontend uses `*.pages.dev`. A custom domain can come later.
- **Idle reclaim** (owner accepts the risk). To make recovery quick:
  a scheduled GitHub Actions workflow calls the API health check every 30 minutes, and a failed run emails the owner;
  DEPLOY.md has a written runbook to rebuild the VM from scratch and restore the latest backup;
  the restore is tested once before launch. Usage is never inflated to avoid the rule.
- **Backups.** Nightly `pg_dump` (compressed) uploaded to an Oracle Object Storage bucket in the same tenancy,
  keeping 14 days. Check the Always Free object storage allowance before setting the retention.
- **Database.** Move from Neon to Postgres on the VM, because Neon's free 0.5 GB caps the number of CVs.
  Migrate once with `pg_dump` from Neon and restore on the VM.
- **CV files.** Stop storing uploaded PDF bytes. Keep only the extracted text and the structured CV.
  This saves space, and the user already has the original file.
  `CVFile.content` is dropped after migration, and the download endpoint is removed.
- **Scheduled work.** The worker container replaces `.github/workflows/refresh-jobs.yml`.
  It runs `fetch_and_store` per source on its own schedule (section 6), in a simple loop with sleeps.
- **Images.** Build for `linux/arm64`. spaCy, onnxruntime (fastembed) and psycopg2-binary publish arm64 wheels.
- **Schema.** Changes are now too many for `_ensure_schema()`. Add Alembic, with a baseline migration of the current schema.
- **Secrets.** Keep them in `.env` on the VM, never in the repo. Update `.env.example`.

## 6. Job sources

### 6.1 Allowed in v1

| Source | Why it's allowed | Rules to obey in code and UI |
|---|---|---|
| JSearch (RapidAPI) | Official paid/freemium API; it is the provider's job to get the data lawfully | Stay inside the free monthly quota (check the RapidAPI pricing tab; the code assumes 200/month); keep the existing 3-day schedule |
| Himalayas | API page allows commercial use on your own site or app | Visible "via Himalayas" link on every job; apply button uses `applicationLink` unchanged; don't re-publish to other boards or Google Jobs; use a free key, ≤ 60 req/min; only keep jobs whose `locationRestrictions` is empty or includes Bangladesh |
| Remote OK | Public API; terms require a link back | Followed (not `nofollow`) link to Remote OK on every page showing its jobs; keep only worldwide jobs; fetch at most a few times a day |
| Greenhouse / Lever / Ashby job boards | Official public job-board APIs that companies publish for embedding | Per-company list (`company_boards` table, managed by admin); apply link goes to the company's own posting |

### 6.2 Excluded, with reasons

- **LinkedIn and BDjobs scrapers.** They break those sites' terms. Delete the fetchers, their tests and
  `scripts/check_linkedin_scrape.py`. Existing jobs whose `source_url` is on linkedin.com or bdjobs.com:
  delete every row that no shortlist points to. Rows a shortlist points to (`Shortlist.job_id` is a foreign key)
  are kept with only title, company and `source_url`. Their description is emptied, their embedding is removed,
  their `source` is set to `legacy`, and they are hidden from every list except the owner's own tracker.
  *(Builder's call: users keep the record of jobs they applied to, and no scraped text is kept.)*
- **Remotive.** Its API terms call it a breach to show its jobs in order to collect sign-ups or emails.
  Our matches and alerts require an account, so we can't use it.
- **Arbeitnow.** Commercial use needs a paid agreement.
- **Jooble.** No Bangladesh coverage was found, and its terms forbid republishing.
- **The Muse, Jobicy, We Work Remotely.** Their terms pages blocked automated reading. They are excluded until someone
  reads the terms by hand and adds them in a later change.
- **USAJOBS, Reed, JobTech.** They only cover the US, UK and Sweden, which doesn't help users in Bangladesh.

### 6.3 Data model and UI rules for sources

- Add `Job.source` (`jsearch`, `himalayas`, `remoteok`, `greenhouse:<slug>`, `lever:<slug>`, `ashby:<slug>`,
  `seed`, `user_paste`), `Job.apply_url` and `Job.source_attribution_url`.
- Every job card and job page shows "via <Source>" with a link, as each source requires.
- Never add schema.org `JobPosting` markup. That would submit the jobs to Google Jobs, which Himalayas forbids.
- All outgoing requests use an honest User-Agent: `JobMatchBD/1.0 (+<site>/about)`.
- Each source gets a timeout and retries with backoff. Per-run telemetry (fetched, new, skipped, error) is saved in a `fetch_runs` table.
- **Honest expectation:** without scraping, the number of Bangladesh-based jobs will fall sharply. Most new volume
  will be remote jobs open to Bangladesh. Tailoring works on any pasted job, so the core feature doesn't depend on our job count.

### 6.4 Ideas taken from the pasted spec (ideas only, no code)

Per-source telemetry; treating job text as untrusted input and keeping it apart from instructions;
saying "not stated on CV" instead of "lacks skill"; ranking direct company apply links above aggregator links;
grouping duplicates by normalized (company, title).

## 7. Features

### 7.1 Accounts

- **Sign-up**: email + password (minimum 10 characters). Hash with `hashlib.scrypt` (stdlib) and a per-user salt.
  The account works only after the user clicks the verification email link (token valid 24 h).
- **Login**: returns a token stored as a `LoginToken` (existing table and pattern). The frontend sends it as `Authorization: Bearer`.
- **Password reset**: emailed link with a single-use token valid 1 h. Using it revokes every existing login token.
- **Brute-force protection**: at most 5 failed logins per email per 15 minutes, and 20 per IP per 15 minutes,
  counted in a Postgres table (works across both uvicorn workers).
- **Google sign-in** stays. If a Google account's verified email matches an existing password account, sign them into that account.
- **Anonymous profiles**: no new ones. Existing ones keep full access for a 30-day grace period after launch,
  with a banner asking the user to create an account. Creating one links the current profile (same idea as the existing Google linking flow).
  After 30 days, `X-Profile-Token` stops working and the code for it is removed.
  Profiles nobody linked are deleted 60 days after launch, and the banner says so.
  *(Builder's call: there are only about a hundred anonymous profiles, and two auth paths forever is a security cost.)*
- Browsing jobs and the landing page need no account. Matches, CVs, tailoring, tracker and alerts need one.
- **Account deletion**: deletes the profile, CVs, tailored versions and tracker rows (required by the privacy policy).

### 7.2 Structured CV and editor (item 8)

- **Table `cv_documents`**: id, profile_id, title, `data` (JSON), kind (`base` | `tailored`), job_id (nullable),
  job_snapshot (text of the job it was tailored to), created_at, updated_at.
  A user has one base CV and up to 20 tailored versions.
- **`data` schema** (validated with Pydantic):
  `header {name, headline, email, phone, location, links[]}`,
  `sections[]`, each with `{id, type, heading, visible, items[]}`.
  Types: `summary`, `experience`, `education`, `projects`, `skills`, `certifications`, `languages`, `custom`.
  Item fields depend on the type. Experience: title, org, location, start, end, bullets[].
- **Import**: upload a PDF (pdfplumber, already used) or DOCX (add `python-docx`), extract the text,
  then convert it into the JSON with one LLM call (counts against the daily quota). The user reviews the result before saving.
  If the LLM is unavailable, fall back to one `custom` section holding the raw text, which the user can split up.
  Users can also start from a blank template.
- **Editor page**: a form on the left, a live preview on the right (stacked on mobile).
  Section actions: add, delete, rename heading, hide/show, reorder (up/down buttons, keyboard accessible); same for items and bullets.
  Autosave with a debounce, plus "Saved" status.
- **Templates**: two ATS-friendly single-column templates: "Classic" (serif) and "Modern" (sans).
- **PDF export**: print CSS + `window.print()` in the browser. This needs no server-side PDF library or work on the VM.
- **Matching** uses the base CV's text from now on. The old Profile fields (skills, education, experience) are kept in step with it.

### 7.3 Tailor my CV for a job (item 3)

**Getting the job text**, in order of preference:
1. A job in our database: use the stored description.
2. Pasted text: a textarea, up to 20,000 characters.
3. A URL:
   - Greenhouse, Lever and Ashby URLs are converted to their public API call.
   - Other URLs are fetched only if the domain is **not** on a blocklist (linkedin.com, indeed.com, glassdoor.com,
     bdjobs.com, and others whose terms forbid automated access) **and** robots.txt allows our User-Agent.
     Main text is extracted with BeautifulSoup (already a dependency).
   - Blocked or failed URLs get the message: "This site doesn't allow automatic reading. Copy the job description and paste it here."
   - SSRF protection: only http/https; resolve DNS and reject private, loopback and link-local IPs;
     5 s timeout; 2 MB cap; at most 3 redirects, each re-checked.

**Tailoring step**
- Input: the base CV JSON plus the job text. The job text is wrapped as untrusted data and the model is told to ignore instructions inside it.
- Output (JSON, schema-validated): a rewritten summary; per experience and project item, reordered and reworded bullets;
  reordered skills; `missing_keywords[]` (requirements in the job not stated on the CV); and a short `changes[]` explanation.
- **Code-side guard against fabrication**, run after the model:
  - Employers, titles, dates, degrees and certificates must match the base CV exactly, or the change is rejected.
  - Any skill in the output that isn't in the base CV is removed and moved to `missing_keywords`.
  - Bullets can't introduce numbers (metrics) that don't appear in the same item of the base CV.
- `missing_keywords` are shown as "Add only if true", with a one-click add into the skills section.
  They are never added automatically.
- The result is saved as a `tailored` `cv_documents` row and opened in the editor, with a side-by-side diff against the base CV.
- Before/after match score with the existing matcher is shown, so the user sees the effect.

**LLM provider and limits**
- Provider: Groq, via its OpenAI-compatible API, with Zero Data Retention switched on in the Groq console.
  Groq's data page says it does not keep inference data by default. The base URL, model and key are config values,
  so changing provider is a config change.
- **Gemini's free tier is not used**: its terms let Google use free-tier prompts to improve its products, which would include users' CVs.
- Quotas, enforced in Postgres: per user, 3 tailorings and 2 CV imports a day (configurable).
  A global daily cap sits below Groq's free limits, which the owner reads from the Groq console.
- When a quota or the provider is exhausted, show a clear message, and still show the non-AI keyword gap from the existing matcher.
- **Consent**: before a user's first AI import or tailoring, a one-time screen says the CV and job text go to Groq,
  and Groq doesn't keep them. AI runs only after the user agrees, and the agreement is saved with a timestamp.
- **Check before phase 5**: read Groq's current Services Agreement for (a) commercial use on the free plan and
  (b) Zero Data Retention on the free plan. If either is not allowed, ship phases 4 and 5 with the AI features
  switched off by config (manual editor + keyword gap only) and tell the owner.
  *(Builder's call: never break the terms, and never block the rest of the launch.)*
- Calls are synchronous with a 30 s timeout. Groq usually answers in a few seconds. No queue in v1.

### 7.4 Landing page (item 11)

The existing `LandingPage.jsx` is replaced. Sections:
1. Hero: one-line promise ("Tailor your CV to every job in one click") with Sign up and Browse jobs.
2. Live numbers from a new public `GET /stats` endpoint, cached for 10 minutes:
   open jobs, jobs added in the last 7 days, companies, sources. Real counts only.
3. How it works: three steps (upload CV → see matches with reasons → tailor and apply).
4. A static before/after tailoring example made from a sample CV (labelled as an example).
5. Sources with their required attribution links.
6. Privacy in plain words: what is stored, that the AI provider doesn't keep data, how to delete your account.
7. FAQ, then a footer with Privacy, Terms and License links.
Works with light and dark themes (existing toggle) and on mobile.

### 7.5 Legal and repository

- `LICENSE` at the repo root: **GNU AGPL-3.0** (owner's decision), the unmodified official text.
  The README says so, and the site footer links to the source code, as the AGPL requires for a network service.
- Privacy policy and terms of use pages, covering CV data, AI processing by Groq, email use, retention
  (tailored versions are kept until the user deletes them; unverified accounts are deleted after 7 days) and account deletion.
- Update README, CONTEXT, DEPLOY and AGENTS to match the new architecture and sources.

## 8. Email

Verification, password reset, alerts and reminders use the existing SMTP sender with a **dedicated Gmail account**
(owner's decision), not the owner's personal one. Use `smtp.gmail.com:587` with STARTTLS and an app password,
which needs 2-step verification on that account.
- Gmail limits sending to roughly 500 recipients a day. The app caps itself at `EMAIL_DAILY_CAP` (default 400),
  counted in Postgres. Verification and reset emails always go first. Alert and reminder digests are batched
  and stop for the day once the cap is reached.
- Risk the owner accepted: automated sending sits in a grey area of Gmail's policies, and Google can suspend the account.
  Keep volume low, send only emails users asked for, and include an unsubscribe link in every non-account email.
  If the account is suspended, sign-up stops working, so moving to a domain plus a transactional provider is the upgrade path.
Alert emails get an unsubscribe link (one-click, token-based), and the alert address must be verified (double opt-in).

## 9. Capacity target and how it is checked

"5,000 users" means 5,000 registered accounts. We assume up to 200 active at the same time at peak.
On one 2 OCPU VM, this is the target:
- p95 < 500 ms for `GET /jobs`, `GET /match/{id}` and `GET /stats` with 5,000 open jobs and 200 virtual users.
- Tailoring is limited by the LLM provider and the quotas, not by the VM.
- Checked with a Locust script in `backend/loadtest/`, run against a staging copy of the stack.
- DB indexes on `jobs(source)`, `jobs(last_seen_at)`, `jobs(deadline)`, `login_tokens(token_hash)` (exists),
  `cv_documents(profile_id)`, and on the quota and login-attempt tables.
- Matching keeps using stored job embeddings. Only the profile is encoded per request, and that result is cached by CV text hash.

## 10. Order of work

Each phase ships on its own, and the tests pass at every step.
1. **Compliance**: remove the scrapers and the scraped jobs, add `Job.source`, LICENSE, honest User-Agent.
2. **Hosting**: Dockerfile for arm64, `docker-compose.yml` (caddy, api, worker, postgres), Alembic baseline,
   worker loop instead of the GitHub Actions refresh, backup script, Neon → VM migration guide in DEPLOY.md,
   frontend on Cloudflare Pages.
3. **Accounts**: email/password, verification, reset, rate limits, Google linking, account deletion.
4. **Structured CV + editor**: `cv_documents`, import, editor UI, templates, print export.
5. **Tailoring**: job text input (DB, paste, URL), Groq call, guards, quotas, diff view.
6. **New sources**: Himalayas, Remote OK, Greenhouse/Lever/Ashby, attribution UI, `fetch_runs`.
7. **Landing page, legal pages, docs.**
8. **Load test** and fixes.

## 11. Decided by the owner

- It is a product to launch, with no money for hosting (2026-12-06).
- Hosting option A, Oracle Always Free VM + Docker Compose (2026-12-06).
- Follow every third party's terms; never go beyond them (2026-12-06).
- Email through a dedicated Gmail account; no paid domain (2026-12-06).
- Accept the Oracle idle-reclaim risk, with monitoring and a tested restore (2026-12-06).
- Backups go to Oracle Object Storage (2026-12-06).
- License: AGPL-3.0 (2026-12-06).

## 12. Left to the builder

File layout, component split, exact API routes, Pydantic models, prompt wording, Groq model choice
(a model on the free plan with JSON output), Locust scenarios, Caddy config details and the exact quota numbers within the limits above.

## 13. Operator details (owner, 2026-12-06)

Used on the privacy policy, the terms of use and Google's OAuth consent screen:
- Operator: Durjoy
- Contact email for questions and data or deletion requests: the owner's address (owner's decision, 2026-12-06), set only in the `CONTACT_EMAIL` env var so it stays out of the repo
- Governing law: Bangladesh
- Minimum user age: 18 (sign-up asks the user to confirm they are 18 or older)
