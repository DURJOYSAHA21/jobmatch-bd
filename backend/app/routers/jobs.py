import csv
import logging
from pathlib import Path

from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app import models, schemas
from app.database import get_db
from app.deadlines import is_expired, open_jobs_filter, parse_date, utcnow
from app.fetchers.manager import VALID_SOURCES, fetch_and_store
from app.job_filters import JobFilters, filter_params, job_passes
from app.security import require_admin
from app.worker import run_once

router = APIRouter(prefix="/jobs", tags=["jobs"])
logger = logging.getLogger("jobmatch")

SEED_CSV_PATH = Path(__file__).resolve().parent.parent / "seed_data" / "jobs_seed.csv"



@router.get("", response_model=list[schemas.JobOut])
def list_jobs(
    filters: JobFilters = Depends(filter_params),
    skip: int = Query(0, ge=0),
    limit: int = Query(50, ge=1, le=100),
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
    return jobs[skip : skip + limit]


class BoardIn(BaseModel):
    kind: Literal["greenhouse", "lever", "ashby"]
    slug: str = Field(pattern=r"^[A-Za-z0-9_-]{1,100}$")
    company: str = Field(min_length=1, max_length=200)


@router.get("/boards", dependencies=[Depends(require_admin)])
def list_boards(db: Session = Depends(get_db)):
    """Admin only: the company job boards the feeds run fetches."""
    return [
        {"id": b.id, "kind": b.kind, "slug": b.slug, "company": b.company}
        for b in db.query(models.CompanyBoard).order_by(models.CompanyBoard.id)
    ]


@router.post("/boards", status_code=201, dependencies=[Depends(require_admin)])
def add_board(board: BoardIn, db: Session = Depends(get_db)):
    """Admin only. Add a company only if its own job board is public (it embeds or links to it)."""
    if db.query(models.CompanyBoard).filter_by(kind=board.kind, slug=board.slug).first():
        raise HTTPException(status_code=409, detail="That board is already listed")
    row = models.CompanyBoard(**board.model_dump())
    db.add(row)
    db.commit()
    return {"id": row.id, **board.model_dump()}


@router.delete("/boards/{board_id}", dependencies=[Depends(require_admin)])
def delete_board(board_id: int, db: Session = Depends(get_db)):
    row = db.get(models.CompanyBoard, board_id)
    if row is None:
        raise HTTPException(status_code=404, detail="Board not found")
    db.delete(row)
    db.commit()
    return {"deleted": board_id}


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


@router.post("/seed", dependencies=[Depends(require_admin)])
def seed_jobs(db: Session = Depends(get_db)):
    """
    Admin only. Dev/demo utility: loads the sample postings in seed_data/jobs_seed.csv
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
                source="seed",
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


# A plain def: run_once calls asyncio.run, which can't run inside the event
# loop, so FastAPI runs this in its thread pool.
@router.post("/run-scheduled", dependencies=[Depends(require_admin)])
def run_scheduled(db: Session = Depends(get_db)):
    """
    Admin only: run whatever the worker schedule says is due (fetches,
    daily maintenance). Render's free plan has no background worker, so a
    GitHub Actions schedule calls this. Calling it early does nothing: what
    is due comes from the fetch_runs table, exactly as in app/worker.py.
    """
    return {"ran": run_once(db, utcnow())}


@router.post("/fetch", dependencies=[Depends(require_admin)])
async def fetch_jobs(
    source: str | None = Query(
        None,
        description="Which source to fetch from: 'jsearch', or omit for all.",
    ),
    db: Session = Depends(get_db),
):
    """
    Admin only (X-Admin-Key header): fetch job listings now.

    The worker (app/worker.py) fetches on a schedule; this is for a manual
    run. It spends the RapidAPI quota, so visitors can't call it.

    Sources:
    - **jsearch** — JSearch API (RapidAPI) aggregating Google Jobs,
      LinkedIn, Indeed. Requires RAPIDAPI_KEY env var.
    - **omit** — Fetch from all sources.

    Deduplicates against existing jobs in the database by title + company.
    """
    if source and source not in VALID_SOURCES:
        raise HTTPException(status_code=400, detail="source must be 'jsearch' or omitted.")

    try:
        result = await fetch_and_store(db, source=source)
    except Exception:
        # An unhandled error becomes a 500 without CORS headers, which the
        # browser only reports as "Failed to fetch". Send a readable one.
        logger.exception("Job fetch failed")
        db.rollback()
        raise HTTPException(
            status_code=502,
            detail="Fetching new jobs failed. See the server log.",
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
