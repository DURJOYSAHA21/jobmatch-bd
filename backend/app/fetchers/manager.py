"""
Orchestrates job fetching from all configured sources and inserts
new, unique jobs into the database.

Sources:
  - linkedin : Scrapes LinkedIn public job listings (no API key needed)
  - jsearch  : JSearch API via RapidAPI (needs RAPIDAPI_KEY)
  - bdjobs   : BDjobs.com scraper (best-effort HTML parsing)

Usage from the API:
    POST /jobs/fetch              — fetches from all sources
    POST /jobs/fetch?source=linkedin  — LinkedIn only
    POST /jobs/fetch?source=jsearch   — JSearch only
"""

import asyncio

import numpy as np
from sqlalchemy.orm import Session, load_only

from app import models
from app.config import MAX_LINKEDIN_DETAILS
from app.deadlines import is_expired, open_jobs_filter, utcnow
from app.fetchers.linkedin import (
    CARD_ONLY_MARKER,
    fetch_linkedin_details,
    fetch_linkedin_jobs,
    linkedin_job_id,
)
from app.notifications.alerts import notify_profiles_of_new_jobs
from app.notifications.reminders import send_application_reminders

VALID_SOURCES = {"linkedin", "jsearch", "bdjobs"}


async def fetch_and_store(
    db: Session,
    source: str | None = None,
) -> dict:
    """
    Fetch jobs from the requested source(s), deduplicate against what's
    already in the database, and insert new listings.

    Returns a summary dict with per-source stats.
    """
    results: dict[str, dict] = {}
    raw_jobs: list[dict] = []

    # ── LinkedIn (primary — no API key needed) ──
    if source in (None, "linkedin"):
        try:
            linkedin_jobs = await fetch_linkedin_jobs()
            results["linkedin"] = {"fetched": len(linkedin_jobs), "new": 0, "skipped": 0}
            raw_jobs.extend(linkedin_jobs)
        except Exception as e:
            print(f"[manager] LinkedIn error: {e}")
            results["linkedin"] = {"fetched": 0, "new": 0, "skipped": 0, "error": str(e)}

    # ── JSearch API (needs RAPIDAPI_KEY) ──
    if source in (None, "jsearch"):
        try:
            from app.fetchers.jsearch import fetch_jsearch_jobs
            jsearch_jobs = await fetch_jsearch_jobs()
            results["jsearch"] = {"fetched": len(jsearch_jobs), "new": 0, "skipped": 0}
            raw_jobs.extend(jsearch_jobs)
        except Exception as e:
            print(f"[manager] JSearch error: {e}")
            results["jsearch"] = {"fetched": 0, "new": 0, "skipped": 0, "error": str(e)}

    # ── BDjobs scraper ──
    if source == "bdjobs":
        try:
            from app.fetchers.bdjobs import fetch_bdjobs
            bdjobs_jobs = await fetch_bdjobs()
            results["bdjobs"] = {"fetched": len(bdjobs_jobs), "new": 0, "skipped": 0}
            raw_jobs.extend(bdjobs_jobs)
        except Exception as e:
            print(f"[manager] BDjobs error: {e}")
            results["bdjobs"] = {"fetched": 0, "new": 0, "skipped": 0, "error": str(e)}

    if not raw_jobs:
        return {
            "status": "no_results",
            "sources": results,
            "reminders": _send_reminders(db),
            "embedded": await _save_job_embeddings(db),
        }

    # ── Deduplicate against existing DB jobs ──
    existing: dict[str, models.Job] = {}
    columns = (models.Job.title, models.Job.company, models.Job.deadline, models.Job.last_seen_at)
    for db_job in db.query(models.Job).options(load_only(*columns)).all():
        existing[_dedup_key(db_job.title, db_job.company)] = db_job

    await _add_linkedin_details(db, raw_jobs, existing)

    # ── Insert new jobs ──
    now = utcnow()
    inserted_jobs: list[models.Job] = []
    for job in raw_jobs:
        key = _dedup_key(job["title"], job["company"])
        source_name = job.pop("source", "unknown")
        deadline = job.get("deadline")

        if key in existing:
            # Still listed at the source, so still open: refresh it, and take
            # a later deadline if the posting was extended or re-posted.
            known = existing[key]
            known.last_seen_at = now
            if deadline and (known.deadline is None or deadline > known.deadline):
                known.deadline = deadline
            if source_name in results:
                results[source_name]["skipped"] += 1
            continue

        if is_expired(deadline):
            # Sources sometimes still list jobs whose deadline has passed.
            if source_name in results:
                results[source_name]["expired"] = results[source_name].get("expired", 0) + 1
            continue

        db_job = models.Job(
            title=job["title"],
            company=job["company"],
            description=job.get("description", "")[:5000],
            location=job.get("location", "Bangladesh"),
            source_url=job.get("source_url", ""),
            deadline=deadline,
            last_seen_at=now,
        )
        db.add(db_job)
        existing[key] = db_job
        inserted_jobs.append(db_job)

        if source_name in results:
            results[source_name]["new"] += 1

    db.commit()  # new jobs plus refreshed last_seen_at / deadlines
    notifications = {"emails_sent": 0, "profiles_checked": 0}
    if inserted_jobs:
        for job in inserted_jobs:
            db.refresh(job)
        try:
            notifications = notify_profiles_of_new_jobs(db, inserted_jobs)
        except Exception as e:
            print(f"[manager] Notification error: {e}")

    reminders = _send_reminders(db)
    total_in_db = db.query(models.Job).count()

    return {
        "status": "ok",
        "new_jobs_added": len(inserted_jobs),
        "total_jobs_in_db": total_in_db,
        "sources": results,
        "notifications": notifications,
        "reminders": reminders,
        "embedded": await _save_job_embeddings(db),
    }


async def _save_job_embeddings(db: Session) -> int:
    """
    Encode every open job whose saved embedding is missing or was made from an
    older description, and save it, so the Matches page only has to encode the
    profile. Returns how many jobs were encoded.

    On Render's free CPU this takes ~1-2 s per job: minutes for the first
    backfill, seconds for a day's new jobs. The model runs in a worker thread
    so the server keeps answering other requests, and without a database
    connection held open, since Neon drops idle ones.
    """
    from app.nlp import embeddings

    try:
        rows = (
            db.query(models.Job.id, models.Job.description, models.Job.embedding_key)
            .filter(open_jobs_filter())
            .all()
        )
        db.rollback()  # release the connection before the slow part
        todo = [(job_id, text or "") for job_id, text, key in rows if key != embeddings.text_key(text)]
        if not todo:
            return 0
        vectors = await asyncio.to_thread(embeddings.embed_batch, [text for _, text in todo])
        db.bulk_update_mappings(
            models.Job,
            [
                {
                    "id": job_id,
                    "embedding": np.asarray(vector, dtype=np.float32).tobytes(),
                    "embedding_key": embeddings.text_key(text),
                }
                for (job_id, text), vector in zip(todo, vectors)
            ],
        )
        db.commit()
        return len(todo)
    except Exception as e:
        db.rollback()
        print(f"[manager] Embedding error: {e}")
        return 0


def _send_reminders(db: Session) -> dict:
    """
    The daily refresh is the app's only clock, so application reminders ride
    along with every fetch, even one that finds nothing. Each entry is
    reminded at most once a day.
    """
    try:
        return send_application_reminders(db)
    except Exception as e:
        print(f"[manager] Reminder error: {e}")
        return {"reminder_emails": 0}


async def _add_linkedin_details(db: Session, raw_jobs: list[dict], existing: dict) -> None:
    """
    Swap LinkedIn's card-only text for the job page's full description: for
    new jobs first, then (with what's left of the budget) for older jobs that
    still only have card text. Jobs whose page fails keep the card text.
    """
    new_jobs = [
        job
        for job in raw_jobs
        if job.get("source") == "linkedin"
        and _dedup_key(job["title"], job["company"]) not in existing
        and linkedin_job_id(job.get("source_url"))
    ]
    budget = MAX_LINKEDIN_DETAILS - len(new_jobs)
    stale = (
        db.query(models.Job)
        .filter(models.Job.source_url.like("%linkedin.com/jobs/view/%"))
        .filter(models.Job.description.like(f"%{CARD_ONLY_MARKER}%"))
        .order_by(models.Job.created_at.desc())
        .limit(max(budget, 0))
        .all()
    )
    urls = [job["source_url"] for job in new_jobs] + [job.source_url for job in stale]
    if not urls:
        return
    # The page fetches can take minutes. Holding the database connection open
    # (idle in a transaction) that long lets Neon drop it, and the commit after
    # fails with HTTP 500. close() frees it but keeps the loaded objects;
    # add_all() re-attaches them so their changes are still saved.
    db.close()
    details = await fetch_linkedin_details(urls, max_fetches=MAX_LINKEDIN_DETAILS)
    db.add_all([*existing.values(), *stale])
    for job in new_jobs:
        job["description"] = details.get(job["source_url"], job["description"])
    for job in stale:
        if job.source_url in details:
            job.description = details[job.source_url]


def _dedup_key(title: str, company: str) -> str:
    return f"{title.strip().lower()}|{company.strip().lower()}"
