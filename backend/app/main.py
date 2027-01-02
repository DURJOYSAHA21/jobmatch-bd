import logging
import re
import threading
import time
from collections import defaultdict, deque

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from sqlalchemy import text
from fastapi.middleware.cors import CORSMiddleware

from app.config import (
    ADMIN_KEY,
    CORS_ORIGIN_REGEX,
    CORS_ORIGINS,
    CORS_ORIGINS_RAW,
    EXPENSIVE_RATE_LIMIT_PER_MINUTE,
    RATE_LIMIT_PER_MINUTE,
)
from app.compliance import purge_scraped_jobs
from app.database import SessionLocal
from app.routers import account, auth, cv, insights, jobs, match, profile, shortlist, site

logger = logging.getLogger("jobmatch")

app = FastAPI(
    title="JobMatch BD API",
    description="NLP-powered job discovery & matching for Bangladeshi job seekers.",
    version="0.1.0",
)

_rate_hits: dict = defaultdict(deque)
_rate_lock = threading.Lock()
_EXPENSIVE = re.compile(r"^/(auth/|jobs/fetch$|cv/\d+/(import|tailor)$)")


@app.middleware("http")
async def rate_limit(request: Request, call_next):
    """Per-IP sliding-window cap; expensive routes tighter. In-memory, so
    with N workers the effective cap is N x the configured one."""
    expensive = bool(_EXPENSIVE.match(request.url.path))
    limit = EXPENSIVE_RATE_LIMIT_PER_MINUTE if expensive else RATE_LIMIT_PER_MINUTE
    if limit > 0:
        key = (request.client.host if request.client else "", expensive)
        now = time.monotonic()
        with _rate_lock:
            hits = _rate_hits[key]
            while hits and hits[0] <= now - 60:
                hits.popleft()
            if len(hits) >= limit:
                return JSONResponse(
                    status_code=429,
                    content={"detail": "Too many requests. Try again in a minute."},
                    headers={"Retry-After": "60"},
                )
            hits.append(now)
    return await call_next(request)


app.add_middleware(
    CORSMiddleware,
    allow_origins=CORS_ORIGINS,
    allow_origin_regex=CORS_ORIGIN_REGEX,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(auth.router)
app.include_router(account.router)
app.include_router(profile.router)
app.include_router(cv.router)
app.include_router(jobs.router)
app.include_router(match.router)
app.include_router(shortlist.router)
app.include_router(insights.router)
app.include_router(site.router)


def _preload_model():
    """
    Load the embedding model in the background once the server is up.

    Without this, the first person to open the Matches tab pays for importing
    the embedding runtime AND loading the (80MB) model. Running it here — in a
    thread, so it never delays opening the port — means that cost is usually
    already paid by the time somebody clicks.
    """
    try:
        from app.nlp import embeddings

        embeddings.preload()
        logger.info("Embedding model preloaded and ready")
    except Exception:
        logger.warning("Model preload failed; will retry on first request")


@app.on_event("startup")
def on_startup():
    # Log the effective config: a wrong allowed-origin list is the most common
    # cause of "the frontend can't save anything", and the browser only reports
    # it as an opaque "Failed to fetch".
    print(f"[cors] raw            : {CORS_ORIGINS_RAW}")
    print(f"[cors] allowed origins: {CORS_ORIGINS}")
    print(f"[cors] origin regex   : {CORS_ORIGIN_REGEX or '(none)'}")

    # The schema itself is Alembic's job: `alembic upgrade head` runs before
    # the server starts (backend/docker-entrypoint.sh).
    try:
        db = SessionLocal()
        try:
            print(f"[compliance] scraped jobs purged: {purge_scraped_jobs(db)}")
        finally:
            db.close()
    except Exception:
        # A database hiccup must not stop the service from booting.
        logger.warning("Scraped-job purge failed; continuing", exc_info=True)

    # Daemon thread: returns immediately, so the port binds right away.
    threading.Thread(target=_preload_model, daemon=True).start()


@app.get("/")
def health_check():
    return {
        "status": "ok",
        "service": "jobmatch-bd-api",
        "cors_origins": CORS_ORIGINS,
        "cors_origin_regex": CORS_ORIGIN_REGEX,
        # Never the key or its length: enough to see a missing or mis-pasted ADMIN_KEY from outside.
        "admin_key": {"set": bool(ADMIN_KEY), "spaces_around": ADMIN_KEY != ADMIN_KEY.strip()},
    }


@app.get("/healthz")
def healthz():
    """Liveness only: no database, no config details. Render and Docker
    restart on this, so it must stay cheap and not flap with Neon."""
    return {"status": "ok"}


@app.get("/health/ready")
@app.get("/readyz")
def readiness():
    """
    Health with the database: what the uptime workflow checks. "/healthz" stays
    the cheap check Render restarts on, so a slow database wake-up (Neon sleeps
    too) never restarts the API. "/health/ready" is the old name, kept working.
    """
    try:
        db = SessionLocal()
        try:
            db.execute(text("SELECT 1"))
        finally:
            db.close()
    except Exception:
        logger.warning("Readiness check: database unreachable", exc_info=True)
        return JSONResponse(status_code=503, content={"status": "unavailable", "database": "unreachable"})
    return {"status": "ok", "database": "ok"}
