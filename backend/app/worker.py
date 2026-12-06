"""
Background worker: runs scheduled jobs in its own process
(`python -m app.worker`, the `worker` service in docker-compose.yml).

It replaces the GitHub Actions refresh that used to wake the Render API.
What is due is decided from the fetch_runs table, not from memory, so a
restart (deploy, crash) never fetches early and spends the RapidAPI quota.

Schedule:
  jsearch      every JSEARCH_EVERY_HOURS (skipped without RAPIDAPI_KEY)
  feeds        every 24 hours: Himalayas, Remote OK and the company boards
  maintenance  every 24 hours: application reminders and job embeddings
"""
import asyncio
import json
import time
from datetime import datetime, timedelta

from sqlalchemy.orm import Session

from app import models
from app.config import JSEARCH_EVERY_HOURS, RAPIDAPI_KEY, WORKER_TICK_SECONDS
from app.database import SessionLocal
from app.deadlines import utcnow
from app.fetchers.manager import daily_maintenance, fetch_and_store


def is_due(last_started: datetime | None, every_hours: float, now: datetime) -> bool:
    return last_started is None or now - last_started >= timedelta(hours=every_hours)


def _last_started(db: Session, source: str) -> datetime | None:
    run = (
        db.query(models.FetchRun)
        .filter_by(source=source)
        .order_by(models.FetchRun.started_at.desc())
        .first()
    )
    return run.started_at if run else None


def _schedule() -> dict:
    """Fetches first, so maintenance embeds the jobs they just added."""
    jobs = {}
    if RAPIDAPI_KEY:
        jobs["jsearch"] = (JSEARCH_EVERY_HOURS, lambda db: fetch_and_store(db, source="jsearch"))
    jobs["feeds"] = (24, lambda db: fetch_and_store(db, source="feeds"))
    jobs["maintenance"] = (24, daily_maintenance)
    return jobs


def run_once(db: Session, now: datetime) -> list[str]:
    """Run every job that is due. Returns the names it ran; never raises for a failed job."""
    ran = []
    for name, (every_hours, work) in _schedule().items():
        if not is_due(_last_started(db, name), every_hours, now):
            continue
        run = models.FetchRun(source=name, started_at=now)
        db.add(run)
        db.commit()
        try:
            run.result = json.dumps(asyncio.run(work(db)), default=str)
        except Exception as e:  # one broken source must not stop the others
            db.rollback()
            run.error = f"{type(e).__name__}: {e}"
        run.finished_at = utcnow()
        db.add(run)
        db.commit()
        ran.append(name)
    return ran


def main() -> None:
    print("[worker] started")
    while True:
        db = SessionLocal()
        try:
            ran = run_once(db, utcnow())
            if ran:
                print(f"[worker] ran: {', '.join(ran)}")
        except Exception as e:  # database down: try again next tick
            print(f"[worker] tick failed: {e}")
        finally:
            db.close()
        time.sleep(WORKER_TICK_SECONDS)


if __name__ == "__main__":
    main()
