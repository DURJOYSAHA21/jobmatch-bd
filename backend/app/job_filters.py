"""
Filters for Matches, All Jobs and alert emails.

A profile keeps one saved set (Profile.job_filters, JSON); the same set
decides which new jobs its alert email lists.
"""
import json
from datetime import timedelta

from fastapi import HTTPException
from pydantic import BaseModel, Field, ValidationError, field_validator

from app.deadlines import utcnow
from app.job_facts import JOB_TYPES, WORK_MODES


class JobFilters(BaseModel):
    q: str = Field("", max_length=100, description="Words in the title, company, location or description.")
    location: str = Field("", max_length=100, description="Part of the job's location, e.g. 'dhaka'.")
    work_mode: str | None = Field(None, description="remote, hybrid or onsite.")
    job_type: str | None = Field(None, description="full_time, part_time, contract or internship.")
    max_years: int | None = Field(None, ge=0, le=30, description="Hide jobs asking for more years than this.")
    posted_within_days: int | None = Field(None, ge=1, le=90)
    min_score: float | None = Field(None, ge=0, le=100, description="Matches and alerts only.")

    @field_validator("q", "location", mode="before")
    @classmethod
    def _strip(cls, value):
        return (value or "").strip()

    @field_validator("work_mode", "job_type", mode="before")
    @classmethod
    def _blank_is_any(cls, value):
        return value or None

    @field_validator("work_mode")
    @classmethod
    def _known_mode(cls, value):
        if value is not None and value not in WORK_MODES:
            raise ValueError(f"work_mode must be one of {WORK_MODES}")
        return value

    @field_validator("job_type")
    @classmethod
    def _known_type(cls, value):
        if value is not None and value not in JOB_TYPES:
            raise ValueError(f"job_type must be one of {JOB_TYPES}")
        return value

    @classmethod
    def from_stored(cls, raw: str | None) -> "JobFilters":
        """The saved JSON; anything unreadable counts as no filters."""
        try:
            return cls.model_validate(json.loads(raw)) if raw else cls()
        except (ValueError, TypeError):
            return cls()


def filter_params(
    q: str = "",
    location: str = "",
    work_mode: str | None = None,
    job_type: str | None = None,
    max_years: int | None = None,
    posted_within_days: int | None = None,
    min_score: float | None = None,
) -> JobFilters:
    """FastAPI dependency: the filters from the query string (422 if invalid)."""
    try:
        return JobFilters(
            q=q, location=location, work_mode=work_mode, job_type=job_type,
            max_years=max_years, posted_within_days=posted_within_days, min_score=min_score,
        )
    except ValidationError as e:
        raise HTTPException(status_code=422, detail=e.errors(include_url=False, include_context=False))


def job_passes(job, f: JobFilters, now=None) -> bool:
    """
    Whether a job fits the filters (min_score is checked after scoring).

    Work mode and job type need the posting to say so. The experience limit
    keeps jobs that don't say how many years they want: most don't, and
    hiding them all would hide most jobs.
    """
    if f.q:
        text = f"{job.title} {job.company} {job.location} {job.description}".lower()
        if f.q.lower() not in text:
            return False
    if f.location and f.location.lower() not in (job.location or "").lower():
        return False
    if f.work_mode and job.work_mode != f.work_mode:
        return False
    if f.job_type and job.job_type != f.job_type:
        return False
    if f.max_years is not None and job.min_years is not None and job.min_years > f.max_years:
        return False
    if f.posted_within_days and job.created_at:
        if job.created_at < (now or utcnow()) - timedelta(days=f.posted_within_days):
            return False
    return True
