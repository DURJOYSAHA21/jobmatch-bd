"""
Clean-up of jobs collected by the old LinkedIn and BDjobs scrapers.

Those sources' terms forbid automated collection, so their jobs leave the
database. A job someone tracks (a shortlist row points to it) is kept as a
bare record: title, company and link stay so the user's application history
survives, but the scraped description and its embedding are removed and the
job is marked "legacy", which open_jobs_filter() hides from every list.
"""
from sqlalchemy import or_
from sqlalchemy.orm import Session

from app import models

SCRAPED_DOMAINS = ("linkedin.com", "bdjobs.com")


def purge_scraped_jobs(db: Session) -> dict:
    """Delete or strip scraped jobs. Safe to run on every start: a second run changes nothing."""
    scraped = (
        db.query(models.Job)
        .filter(or_(*[models.Job.source_url.contains(domain) for domain in SCRAPED_DOMAINS]))
        # Only rows from before jobs.source existed (migration 0002). JSearch
        # jobs often have linkedin.com apply links and are licensed: keep them.
        .filter(models.Job.source == "")
        .all()
    )
    if not scraped:
        return {"deleted": 0, "stripped": 0}

    tracked = {
        job_id
        for (job_id,) in db.query(models.Shortlist.job_id)
        .filter(models.Shortlist.job_id.in_([job.id for job in scraped]))
        .distinct()
    }
    deleted = stripped = 0
    for job in scraped:
        if job.id in tracked:
            job.description = ""
            job.embedding = None
            job.embedding_key = None
            job.source = "legacy"
            stripped += 1
        else:
            db.delete(job)
            deleted += 1
    db.commit()
    return {"deleted": deleted, "stripped": stripped}
