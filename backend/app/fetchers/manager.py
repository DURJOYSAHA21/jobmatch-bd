"""
Orchestrates job fetching from all configured sources and inserts
new, unique jobs into the database.

Sources (only ones whose terms allow this use, see the design doc §6):
  - jsearch  : JSearch API via RapidAPI (needs RAPIDAPI_KEY)

Usage from the API:
    POST /jobs/fetch              — fetches from all sources
    POST /jobs/fetch?source=jsearch   — JSearch only
"""

import asyncio

import numpy as np
from sqlalchemy.orm import Session, load_only

from app import models
from app.deadlines import is_expired, open_jobs_filter, utcnow
from app.accounts import cleanup as account_cleanup
from app.fetchers.jsearch import fetch_jsearch_jobs
from app.notifications.alerts import notify_profiles_of_new_jobs
from app.notifications.reminders import send_application_reminders

VALID_SOURCES = {"jsearch"}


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

    # ── JSearch API (needs RAPIDAPI_KEY) ──
    if source in (None, "jsearch"):
        try:
            jsearch_jobs = await fetch_jsearch_jobs()
            results["jsearch"] = {"fetched": len(jsearch_jobs), "new": 0, "skipped": 0}
            raw_jobs.extend(jsearch_jobs)
        except Exception as e:
            print(f"[manager] JSearch error: {e}")
            results["jsearch"] = {"fetched": 0, "new": 0, "skipped": 0, "error": str(e)}

    if not raw_jobs:
        return {"status": "no_results", "sources": results, **await daily_maintenance(db)}

    # ── Deduplicate against existing DB jobs ──
    existing: dict[str, models.Job] = {}
    columns = (models.Job.title, models.Job.company, models.Job.deadline, models.Job.last_seen_at)
    # Legacy rows (app/compliance.py) are hidden; a fresh licensed copy of the same job must be inserted.
    for db_job in db.query(models.Job).options(load_only(*columns)).filter(models.Job.source != "legacy"):
        existing[_dedup_key(db_job.title, db_job.company)] = db_job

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
            source=source_name,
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


async def daily_maintenance(db: Session) -> dict:
    """Reminders, account clean-up, and embeddings for jobs that lack one. Runs daily, fetch or not."""
    return {
        "reminders": _send_reminders(db),
        "accounts": account_cleanup(db),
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


def _dedup_key(title: str, company: str) -> str:
    return f"{title.strip().lower()}|{company.strip().lower()}"
