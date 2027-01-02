import os
import re

from dotenv import load_dotenv

load_dotenv()

# Local dev default: SQLite file, zero setup required.
# For deployment, set DATABASE_URL to a Postgres connection string
# (e.g. from Neon or Supabase) — see README "Deployment" section.
DATABASE_URL = os.getenv("DATABASE_URL") or "sqlite:///./jobmatch.db"


# ── CORS ──────────────────────────────────────────────────────────────────
#
# Split CORS_ORIGINS on commas into exact origins and wildcard patterns.
# A "*" is allowed inside an entry, e.g. "https://*.jobmatch-bd.pages.dev", so
# Cloudflare Pages preview deployments (a new hostname per deploy) don't break
# the production app. Never allow all of *.pages.dev: anyone can host there.
#
# Gotchas this handles, all of which look like "the API is broken" from the
# browser (the request fails the preflight with 400 "Disallowed CORS origin"
# and the frontend only sees a bare "Failed to fetch"):
#   - a trailing slash in the configured URL ("https://x.pages.dev/")
#   - whitespace around commas
#   - the Vite dev server falling back to 5174 when 5173 is taken
#
DEFAULT_CORS_ORIGINS = ",".join(
    [
        "http://localhost:5173",
        "http://localhost:5174",
        "http://127.0.0.1:5173",
        "http://127.0.0.1:5174",
        "https://jobmatch-bd.pages.dev",
        "https://*.jobmatch-bd.pages.dev",
    ]
)


def _parse_cors_origins(raw: str) -> tuple[list[str], str | None]:
    """
    Return (exact_origins, origin_regex).

    Entries without "*" are passed to CORSMiddleware.allow_origins verbatim.
    Entries containing "*" are compiled into a single regex for
    CORSMiddleware.allow_origin_regex.
    """
    entries = [o.strip().rstrip("/") for o in (raw or "").split(",")]
    entries = [o for o in entries if o]

    exact: list[str] = []
    patterns: list[str] = []
    for origin in entries:
        if origin == "*":
            # Plain "*" — allow everything. Starlette handles this itself.
            exact.append("*")
        elif "*" in origin:
            patterns.append(origin)
        else:
            exact.append(origin)

    regex = None
    if patterns:
        # re.escape the literal parts, then let "*" become ".*"
        escaped = [re.escape(p).replace(r"\*", ".*") for p in patterns]
        regex = "^(?:" + "|".join(escaped) + ")$"

    return exact, regex


CORS_ORIGINS_RAW = os.getenv("CORS_ORIGINS") or DEFAULT_CORS_ORIGINS
CORS_ORIGINS, CORS_ORIGIN_REGEX = _parse_cors_origins(CORS_ORIGINS_RAW)

# How many ranked matches to return per profile by default.
DEFAULT_MATCH_LIMIT = int(os.getenv("DEFAULT_MATCH_LIMIT", "20"))

# RapidAPI key for JSearch job fetching.
# Sign up free at https://rapidapi.com/letscrape-6bRBa3QguO5/api/jsearch
RAPIDAPI_KEY = os.getenv("RAPIDAPI_KEY", "")

# Email alerts when new jobs match a profile (SMTP).
# Leave SMTP_HOST empty to disable sending (emails are skipped quietly).
SMTP_HOST = os.getenv("SMTP_HOST", "")
SMTP_PORT = int(os.getenv("SMTP_PORT", "587"))
SMTP_USER = os.getenv("SMTP_USER", "")
SMTP_PASSWORD = os.getenv("SMTP_PASSWORD", "")
SMTP_FROM = os.getenv("SMTP_FROM", "") or SMTP_USER
SMTP_USE_TLS = os.getenv("SMTP_USE_TLS", "true").lower() in ("1", "true", "yes")
# Brevo's HTTP email API (https://www.brevo.com). When set, email goes through
# it instead of SMTP: Render's free plan blocks outbound SMTP ports. The
# sender (SMTP_FROM) must be a sender verified in the Brevo account.
BREVO_API_KEY = os.getenv("BREVO_API_KEY", "")

# Minimum overall match score (0-100) required to trigger an email alert.
MATCH_EMAIL_THRESHOLD = float(os.getenv("MATCH_EMAIL_THRESHOLD", "50"))
# Gmail sends about 500 a day; alert and reminder digests stop at this many.
EMAIL_DAILY_CAP = int(os.getenv("EMAIL_DAILY_CAP", "400"))

# AI features (CV import and tailoring): an OpenAI-compatible API,
# Groq by default. Empty LLM_API_KEY = AI off; the features fall back.
# Before setting the key: read the provider's terms and turn on Zero Data
# Retention (DEPLOY.md). Never use a provider that trains on users' CVs.
LLM_API_KEY = os.getenv("LLM_API_KEY", "")
LLM_BASE_URL = os.getenv("LLM_BASE_URL", "https://api.groq.com/openai/v1").rstrip("/")
# gpt-oss-20b: on Groq's self-serve plans with JSON output (Groq's models page, 2026-12-06).
LLM_MODEL = os.getenv("LLM_MODEL", "openai/gpt-oss-20b")
# Groq's free plan allows gpt-oss-20b 8,000 tokens a minute (its rate-limits page, 2026-12-26), counting
# the prompt and the answer budget. A request over that fails every time, so prompts and answers are capped.
LLM_MAX_OUTPUT_TOKENS = int(os.getenv("LLM_MAX_OUTPUT_TOKENS", "3000"))
AI_IMPORTS_PER_DAY = int(os.getenv("AI_IMPORTS_PER_DAY", "2"))
AI_TAILORS_PER_DAY = int(os.getenv("AI_TAILORS_PER_DAY", "3"))
# All users together, per day and per feature: keep it below the provider's free limit.
AI_GLOBAL_DAILY_CAP = int(os.getenv("AI_GLOBAL_DAILY_CAP", "500"))

# Secret for admin-only endpoints (DELETE /jobs/clear, /match/debug/self-check),
# sent as the X-Admin-Key header. Empty = those endpoints are switched off.
ADMIN_KEY = os.getenv("ADMIN_KEY", "")

# The worker (app/worker.py) fetches JSearch every this many hours. 72 keeps
# 12 queries a run near 120 of RapidAPI's free 200 requests a month.
JSEARCH_EVERY_HOURS = float(os.getenv("JSEARCH_EVERY_HOURS", "72"))
# How often the worker wakes up to check what is due (seconds).
WORKER_TICK_SECONDS = int(os.getenv("WORKER_TICK_SECONDS", "3600"))

# Jobs without a deadline are hidden once no fetch has
# seen them for this many days. Jobs with a deadline close the day after it.
# 0 = never hide jobs that have no deadline.
JOB_MAX_AGE_DAYS = int(os.getenv("JOB_MAX_AGE_DAYS", "45"))
# Jobs without a deadline posted longer ago than this are hidden, even if a source still lists them. 0 = off.
JOB_MAX_POSTED_DAYS = int(os.getenv("JOB_MAX_POSTED_DAYS", "90"))

# "Sign in with Google": the OAuth 2.0 Web client ID from Google Cloud Console
# (APIs & Services → Credentials). The frontend needs the same value as
# VITE_GOOGLE_CLIENT_ID. Empty = Google sign-in is switched off.
GOOGLE_CLIENT_ID = os.getenv("GOOGLE_CLIENT_ID", "").strip()

# Largest CV PDF accepted (MB). CVs are stored in the database (Render's disk
# is wiped on every deploy), so this also caps how much space each one takes.
# A text CV is usually well under 1 MB.
MAX_CV_MB = float(os.getenv("MAX_CV_MB", "2"))

# All saved CVs together may use at most this much (MB). Anyone can make an
# anonymous profile, so without a total cap uploads could fill the database
# (Neon's free tier is 0.5 GB) and take the whole site down.
MAX_TOTAL_CV_MB = float(os.getenv("MAX_TOTAL_CV_MB", "300"))

# Public address of the site. Outgoing requests name it in an honest
# User-Agent, so a source can see who is calling and how to reach us.
SITE_URL = os.getenv("SITE_URL", "http://localhost:5173").rstrip("/")
# Shown on the privacy policy and terms for questions and deletion requests. Env only: never in the repo.
CONTACT_EMAIL = os.getenv("CONTACT_EMAIL", "")
USER_AGENT = f"JobMatchBD/1.0 (+{SITE_URL}/about)"

# Per-IP request caps (app/main.py). 0 disables (tests). Expensive routes
# (auth, AI import/tailor, job fetch) get the tighter cap.
RATE_LIMIT_PER_MINUTE = int(os.getenv("RATE_LIMIT_PER_MINUTE", "600"))
EXPENSIVE_RATE_LIMIT_PER_MINUTE = int(os.getenv("EXPENSIVE_RATE_LIMIT_PER_MINUTE", "60"))

# Refresh-token phase 2 (docs/operations/token-phase2.md). Off by default:
# the table, rotation and endpoints exist, but sign-in answers and the
# frontend are unchanged until the httpOnly-cookie work is done and
# verified live. Do not enable in production before that.
REFRESH_TOKEN_ENABLED = os.getenv("REFRESH_TOKEN_ENABLED", "false").lower() in ("1", "true", "yes")
REFRESH_TOKEN_DAYS = int(os.getenv("REFRESH_TOKEN_DAYS", "90"))
