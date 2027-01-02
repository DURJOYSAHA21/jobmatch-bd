"""
Market insights over the open jobs: most wanted skills, where the jobs are,
remote vs on-site, job types and years of experience asked for.

Skill extraction runs spaCy over every description, so results are cached
until the set of open jobs (or any description) changes.
"""
from collections import Counter
from datetime import timedelta

from sqlalchemy.orm import Session

from app import models
from app.deadlines import open_jobs_filter, utcnow
from app.job_facts import JOB_TYPES, WORK_MODES
from app.nlp.extractor import extract_skills

TOP_SKILLS = 15
TOP_LOCATIONS = 8
_cache: dict = {}


def clear_cache() -> None:
    _cache.clear()


def market_insights(db: Session) -> dict:
    # Only the columns the aggregation reads (not embeddings/descriptions of
    # every row as full ORM objects).
    jobs = (
        db.query(
            models.Job.id, models.Job.title, models.Job.description, models.Job.location,
            models.Job.work_mode, models.Job.job_type, models.Job.min_years, models.Job.created_at,
        )
        .filter(open_jobs_filter())
        .all()
    )
    key = (len(jobs), tuple(sorted((j.id, len(j.description or "")) for j in jobs)), utcnow().date())
    if _cache.get("key") != key:
        _cache["key"] = key
        _cache["value"] = _build(jobs)
    return _cache["value"]


def _city(location: str | None) -> str:
    text = (location or "").strip()
    # "Remote (Albania, Algeria, …)" is one place, not "Remote (Albania".
    if text.lower().startswith("remote"):
        return "Remote (Worldwide)" if "worldwide" in text.lower() else "Remote"
    first = text.split(",")[0].strip()
    # "BD" and "Bangladesh" name the country, not a city.
    return first if first and first.lower() not in ("bangladesh", "bd") else "Anywhere in Bangladesh"


def _experience_bucket(years: int | None) -> str:
    if years is None:
        return "not_stated"
    if years == 0:
        return "0"
    if years <= 2:
        return "1-2"
    if years <= 5:
        return "3-5"
    return "6+"


def _build(jobs: list[models.Job]) -> dict:
    week_ago = utcnow() - timedelta(days=7)
    skills = Counter()
    for job in jobs:
        skills.update(extract_skills(f"{job.title}\n{job.description}"))  # a set: once per job

    work_modes = Counter(job.work_mode or "not_stated" for job in jobs)
    job_types = Counter(job.job_type or "not_stated" for job in jobs)
    experience = Counter(_experience_bucket(job.min_years) for job in jobs)

    return {
        "open_jobs": len(jobs),
        "new_this_week": sum(1 for job in jobs if job.created_at and job.created_at >= week_ago),
        "top_skills": [{"name": n, "count": c} for n, c in skills.most_common(TOP_SKILLS)],
        "top_locations": [
            {"name": n, "count": c}
            for n, c in Counter(_city(job.location) for job in jobs).most_common(TOP_LOCATIONS)
        ],
        "work_modes": {m: work_modes[m] for m in (*WORK_MODES, "not_stated")},
        "job_types": {t: job_types[t] for t in (*JOB_TYPES, "not_stated")},
        "experience": {b: experience[b] for b in ("0", "1-2", "3-5", "6+", "not_stated")},
    }
