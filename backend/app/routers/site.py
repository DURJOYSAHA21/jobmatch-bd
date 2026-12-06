"""
Public site information: live numbers for the landing page (design doc §7.4) and the operator details the
privacy policy and terms show (§13). The contact email comes only from the CONTACT_EMAIL env var.
"""
import time
from datetime import timedelta

from fastapi import APIRouter, Depends
from sqlalchemy import func
from sqlalchemy.orm import Session

from app import models
from app.config import CONTACT_EMAIL
from app.database import get_db
from app.deadlines import open_jobs_filter, utcnow

router = APIRouter(tags=["site"])

STATS_TTL = 600  # seconds
_stats: dict = {}
_now = time.monotonic


def clear_stats_cache() -> None:
    _stats.clear()


@router.get("/stats")
def stats(db: Session = Depends(get_db)):
    """Real counts of open jobs, cached for 10 minutes (one copy per API process)."""
    if _stats and _now() - _stats["at"] < STATS_TTL:
        return _stats["value"]
    open_jobs = db.query(models.Job).filter(open_jobs_filter())
    sources = {
        (s or "").split(":")[0]
        for (s,) in open_jobs.with_entities(models.Job.source).distinct()
    } - {"", "seed", "legacy"}
    value = {
        "open_jobs": open_jobs.count(),
        "added_last_7_days": open_jobs.filter(models.Job.created_at >= utcnow() - timedelta(days=7)).count(),
        "companies": open_jobs.with_entities(func.count(func.distinct(func.lower(models.Job.company)))).scalar() or 0,
        "sources": sorted(sources),
    }
    _stats.update(at=_now(), value=value)
    return value


@router.get("/about")
def about():
    """Who runs the site (design doc §13). The email is the owner's choice, set in CONTACT_EMAIL."""
    return {"operator": "Durjoy", "contact_email": CONTACT_EMAIL, "governing_law": "Bangladesh", "minimum_age": 18}
