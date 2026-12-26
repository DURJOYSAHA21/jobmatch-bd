"""
Orchestrates job fetching from all configured sources and inserts
new, unique jobs into the database.

Sources (only ones whose terms allow this use, see the design doc §6):
  - jsearch   : JSearch API via RapidAPI (needs RAPIDAPI_KEY)
  - himalayas, remoteok, boards (company Greenhouse/Lever/Ashby boards): app/fetchers/feeds.py
  - feeds     : the three above in one run (one alert email a day for them)

Usage from the API:
    POST /jobs/fetch              — fetches from all sources
    POST /jobs/fetch?source=jsearch   — JSearch only
"""

import asyncio

import numpy as np
from sqlalchemy.orm import Session, load_only

from app import jobclean, models
from app.deadlines import is_expired, open_jobs_filter, posted_too_long_ago, utcnow
from app.accounts import cleanup as account_cleanup
from app.fetchers.feeds import fetch_board_jobs, fetch_himalayas_jobs, fetch_remoteok_jobs
from app.fetchers.jsearch import fetch_jsearch_jobs
from app.notifications.alerts import notify_profiles_of_new_jobs
from app.notifications.reminders import send_application_reminders

FEEDS = ("himalayas", "remoteok", "boards")
VALID_SOURCES = {"jsearch", *FEEDS, "feeds"}


async def _fetch(db: Session, name: str) -> list[dict]:
    # Looked up at call time, so tests can replace each fetcher.
    if name == "jsearch":
        return await fetch_jsearch_jobs()
    if name == "himalayas":
        return await fetch_himalayas_jobs()
    if name == "remoteok":
        return await fetch_remoteok_jobs()
    return await fetch_board_jobs(db.query(models.CompanyBoard).order_by(models.CompanyBoard.id).all())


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
    names = ["jsearch", *FEEDS] if source is None else list(FEEDS) if source == "feeds" else [source]

    for name in names:
        try:
            fetched = await _fetch(db, name)
            results[name] = {"fetched": len(fetched), "new": 0, "skipped": 0}
            for job in fetched:
                job["_group"] = name
            raw_jobs.extend(fetched)
        except Exception as e:  # one broken source must not stop the others
            print(f"[manager] {name} error: {e}")
            results[name] = {"fetched": 0, "new": 0, "skipped": 0, "error": str(e)}

    if not raw_jobs:
        return {"status": "no_results", "sources": results, **await daily_maintenance(db)}

    # ── Deduplicate against existing DB jobs ──
    existing: dict[str, models.Job] = {}
    columns = (models.Job.title, models.Job.company, models.Job.source, models.Job.deadline, models.Job.last_seen_at)
    # Legacy rows (app/compliance.py) are hidden; a fresh licensed copy of the same job must be inserted.
    for db_job in db.query(models.Job).options(load_only(*columns)).filter(
        models.Job.source != "legacy", models.Job.duplicate_of.is_(None)
    ):
        existing[_dedup_key(db_job.title, db_job.company)] = db_job

    # ── Insert new jobs ──
    now = utcnow()
    inserted_jobs: list[models.Job] = []
    for job in raw_jobs:
        key = _dedup_key(job["title"], job["company"])
        group = job.pop("_group", None)
        source_name = job.pop("source", "unknown")
        deadline = job.get("deadline")
        posted_on = job.get("posted_on")

        if key in existing:
            # Still listed at the source, so still open: refresh it, and take
            # a later deadline if the posting was extended or re-posted.
            known = existing[key]
            known.last_seen_at = now
            if known.source == "old":  # a row from the old database, now with a source and a date
                known.source, known.posted_on = source_name, posted_on
            if deadline and (known.deadline is None or deadline > known.deadline):
                known.deadline = deadline
            if group in results:
                results[group]["skipped"] += 1
            continue

        if posted_too_long_ago(posted_on) and not deadline:
            if group in results:
                results[group]["too_old"] = results[group].get("too_old", 0) + 1
            continue

        if is_expired(deadline):
            # Sources sometimes still list jobs whose deadline has passed.
            if group in results:
                results[group]["expired"] = results[group].get("expired", 0) + 1
            continue

        db_job = models.Job(
            title=jobclean.clean_title(job["title"])[:200],
            company=jobclean.clean_company(job["title"], job["company"])[:200],
            description=job.get("description", "")[:5000],
            location=jobclean.clean_text(job.get("location", "Bangladesh")),
            source_url=job.get("source_url", ""),
            apply_url=job.get("apply_url", ""),
            source_attribution_url=job.get("source_attribution_url", ""),
            source=source_name,
            deadline=deadline,
            posted_on=posted_on,
            last_seen_at=now,
        )
        db.add(db_job)
        existing[key] = db_job
        inserted_jobs.append(db_job)

        if group in results:
            results[group]["new"] += 1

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
        "tidied": tidy_jobs(db),
        "embedded": await _save_job_embeddings(db),
    }


async def daily_maintenance(db: Session) -> dict:
    """Reminders, account clean-up, and embeddings for jobs that lack one. Runs daily, fetch or not."""
    return {
        "tidied": tidy_jobs(db),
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


def tidy_jobs(db: Session) -> dict:
    """
    Open jobs stored before app/jobclean.py get clean titles and employers, and a job listed twice
    (two sources, two spellings of the company) keeps one visible row. The copy is marked, not deleted,
    so trackers that point at it keep working. The row kept is the employer's own over a job board's,
    then the one seen most recently.
    """
    jobs = db.query(models.Job).options(load_only(
        models.Job.title, models.Job.company, models.Job.location, models.Job.source, models.Job.source_url,
        models.Job.last_seen_at, models.Job.created_at, models.Job.duplicate_of,
    )).filter(open_jobs_filter()).all()
    cleaned = 0
    groups: dict[str, list[models.Job]] = {}
    for job in jobs:
        title = jobclean.clean_title(job.title)[:200]
        company = jobclean.clean_company(job.title, job.company)[:200]
        location = jobclean.clean_text(job.location)[:200]
        if (title, company, location) != (job.title, job.company, job.location):
            job.title, job.company, job.location = title, company, location
            cleaned += 1
        groups.setdefault(_dedup_key(title, company), []).append(job)
    hidden = 0
    for group in groups.values():
        if len(group) < 2:
            continue
        group.sort(key=lambda j: ("bdjobs" in (j.source_url or "").lower(),
                                  -(j.last_seen_at or j.created_at or utcnow()).timestamp(), j.id))
        for copy in group[1:]:
            copy.duplicate_of = group[0].id
            hidden += 1
    db.commit()
    return {"cleaned": cleaned, "duplicates_hidden": hidden}


def _dedup_key(title: str, company: str) -> str:
    # "Sefbee Tech Limited" and "SefBee Tech" with the same title are one job (app/jobclean.py).
    return f"{jobclean.title_key(title)}|{jobclean.company_key(jobclean.clean_company(title, company))}"
