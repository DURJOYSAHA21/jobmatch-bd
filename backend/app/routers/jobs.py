import csv
import logging
import math
import time
from pathlib import Path

from fastapi import APIRouter, Depends, Header, HTTPException, Query
from sqlalchemy.orm import Session

from app import models, schemas
from app.config import FETCH_COOLDOWN_MINUTES
from app.database import get_db
from app.deadlines import is_expired, open_jobs_filter, parse_date
from app.fetchers.manager import fetch_and_store
from app.job_filters import JobFilters, filter_params, job_passes
from app.security import is_admin, require_admin

router = APIRouter(prefix="/jobs", tags=["jobs"])
logger = logging.getLogger("jobmatch")

SEED_CSV_PATH = Path(__file__).resolve().parent.parent / "seed_data" / "jobs_seed.csv"

# When a visitor last triggered POST /jobs/fetch (time.monotonic()). Kept in
# memory: fine for one server process, resets on restart.
_last_fetch_at: float | None = None


@router.get("", response_model=list[schemas.JobOut])
def list_jobs(
    filters: JobFilters = Depends(filter_params),
    skip: int = 0,
    limit: int = 500,
    include_closed: bool = Query(False, description="Also list jobs whose deadline has passed."),
    db: Session = Depends(get_db),
):
    query = db.query(models.Job)
    if not include_closed:
        query = query.filter(open_jobs_filter())
    jobs = query.order_by(models.Job.created_at.desc()).all()
    # shortcut: filters run in Python over every open job (hundreds today);
    # move them into SQL if the table grows into the tens of thousands.
    jobs = [job for job in jobs if job_passes(job, filters)]
    return jobs[skip : skip + min(limit, 1000)]


@router.get("/count")
def job_count(db: Session = Depends(get_db)):
    """How many open jobs there are (`count`), and how many in total incl. closed."""
    return {
        "count": db.query(models.Job).filter(open_jobs_filter()).count(),
        "total": db.query(models.Job).count(),
    }


@router.get("/{job_id}", response_model=schemas.JobOut)
def get_job(job_id: int, db: Session = Depends(get_db)):
    job = db.get(models.Job, job_id)
    if not job:
        raise HTTPException(status_code=404, detail="Job not found")
    return job


@router.post("/seed")
def seed_jobs(db: Session = Depends(get_db)):
    """
    Dev/demo utility: loads the sample postings in seed_data/jobs_seed.csv
    into the database. These are hand-written sample postings for
    development — NOT scraped data. Swap this out for a real, permitted
    source before treating this as production data (see README "Data
    sources" section).
    """
    if db.query(models.Job).count() > 0:
        return {"status": "skipped", "reason": "jobs table already has data"}

    if not SEED_CSV_PATH.exists():
        raise HTTPException(status_code=500, detail=f"Seed file not found: {SEED_CSV_PATH}")

    count = 0
    seeded: list[models.Job] = []
    with open(SEED_CSV_PATH, newline="", encoding="utf-8") as f:
        reader = csv.DictReader(f)
        for row in reader:
            deadline = parse_date(row.get("deadline"))
            if is_expired(deadline):
                continue
            job = models.Job(
                title=row["title"],
                company=row["company"],
                description=row["description"],
                location=row["location"],
                source_url=row.get("source_url", ""),
                deadline=deadline,
            )
            db.add(job)
            seeded.append(job)
            count += 1
    db.commit()
    for job in seeded:
        db.refresh(job)

    notifications = {"emails_sent": 0, "profiles_checked": 0}
    try:
        from app.notifications.alerts import notify_profiles_of_new_jobs
        notifications = notify_profiles_of_new_jobs(db, seeded)
    except Exception as e:
        print(f"[seed] Notification error: {e}")

    return {
        "status": "seeded",
        "jobs_added": count,
        "notifications": notifications,
    }


@router.post("/fetch")
async def fetch_jobs(
    source: str | None = Query(
        None,
        description="Which source to fetch from: 'jsearch', 'bdjobs', or omit for all.",
    ),
    db: Session = Depends(get_db),
    x_admin_key: str = Header(default=""),
):
    """
    Fetch real job listings from the internet.

    Visitors can call this once per FETCH_COOLDOWN_MINUTES (HTTP 429 otherwise);
    the X-Admin-Key header skips the wait.

    Sources:
    - **jsearch** — JSearch API (RapidAPI) aggregating Google Jobs,
      LinkedIn, Indeed. Requires RAPIDAPI_KEY env var.
    - **bdjobs** — Scrapes BDjobs.com (best-effort, may need updating
      if they change their HTML layout).
    - **omit** — Fetch from all sources.

    Deduplicates against existing jobs in the database by title + company.
    """
    if source and source not in ("linkedin", "jsearch", "bdjobs"):
        raise HTTPException(
            status_code=400,
            detail="source must be 'linkedin', 'jsearch', 'bdjobs', or omitted for all.",
        )

    global _last_fetch_at
    if not is_admin(x_admin_key):
        now = time.monotonic()
        if _last_fetch_at is not None:
            wait = FETCH_COOLDOWN_MINUTES * 60 - (now - _last_fetch_at)
            if wait > 0:
                raise HTTPException(
                    status_code=429,
                    detail=f"Jobs were fetched recently. Try again in {math.ceil(wait / 60)} minute(s).",
                )
        _last_fetch_at = now

    try:
        result = await fetch_and_store(db, source=source)
    except Exception:
        # An unhandled error becomes a 500 without CORS headers, which the
        # browser only reports as "Failed to fetch". Send a readable one.
        logger.exception("Job fetch failed")
        db.rollback()
        _last_fetch_at = None  # let the visitor retry instead of waiting out the cooldown
        raise HTTPException(
            status_code=502,
            detail="Fetching new jobs failed. Please try again in a minute.",
        )
    return result


@router.delete("/clear", dependencies=[Depends(require_admin)])
def clear_jobs(db: Session = Depends(get_db)):
    """
    Admin only (X-Admin-Key header): removes all jobs from the database.
    Useful for re-fetching fresh data.
    """
    count = db.query(models.Job).count()
    db.query(models.Shortlist).delete()
    db.query(models.Job).delete()
    db.commit()
    return {"status": "cleared", "jobs_removed": count}
