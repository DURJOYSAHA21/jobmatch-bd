import logging
import traceback

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session, undefer

from app import models, schemas
from app.config import DEFAULT_MATCH_LIMIT
from app.database import get_db
from app.deadlines import open_jobs_filter
from app.job_filters import JobFilters, filter_params, job_passes
from app.nlp import embeddings
from app.nlp.matcher import compute_match, profile_full_text
from app.security import require_admin, require_profile_owner

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/match", tags=["match"])


# NOTE: this route is declared before /{profile_id} on purpose. FastAPI
# matches routes in declaration order, and "debug" would otherwise be parsed
# as a profile_id (and rejected as an invalid integer).
@router.get("/debug/self-check", dependencies=[Depends(require_admin)])
def self_check(db: Session = Depends(get_db)):
    """
    Admin only (X-Admin-Key header): it shows server tracebacks.

    Diagnostics for "the Matches page is broken".

    Reports counts, embedding-cache state, and — most importantly — the actual
    traceback if the embedding model can't be loaded. A model load failure
    normally only shows up as a 500 with no detail in the browser, so this
    endpoint exists so the reason is reachable with a plain URL:

        /match/debug/self-check
    """
    info: dict = {
        "jobs": db.query(models.Job).count(),
        "profiles": db.query(models.Profile).count(),
        "cache": embeddings.cache_stats(),
    }

    try:
        vector = embeddings.embed("self check")
        info["model"] = "ok"
        info["vector_size"] = int(len(vector))
        info["model_error"] = None
    except Exception:
        info["model"] = "FAILED"
        info["model_error"] = traceback.format_exc()

    return info


@router.get("/{profile_id}", response_model=list[schemas.MatchOut])
def get_matches(
    filters: JobFilters = Depends(filter_params),
    limit: int = Query(DEFAULT_MATCH_LIMIT, ge=1, le=100),
    profile: models.Profile = Depends(require_profile_owner),
    db: Session = Depends(get_db),
):
    # Closed jobs (deadline passed, or not seen for JOB_MAX_AGE_DAYS) are
    # never worth ranking: nobody can apply any more.
    jobs = (
        db.query(models.Job)
        .options(undefer(models.Job.embedding))
        .filter(open_jobs_filter())
        .order_by(models.Job.created_at.desc())
        .limit(1000)  # scoring cap: newest 1000 open jobs
        .all()
    )
    if not jobs:
        if db.query(models.Job).count():
            detail = "No open jobs in the database right now: every job's deadline has passed. Fetch more jobs."
        else:
            detail = "No jobs in the database yet."
        raise HTTPException(status_code=404, detail=detail)

    # Filter before scoring: scoring is the slow part.
    jobs = [job for job in jobs if job_passes(job, filters)]
    if not jobs:
        return []

    # Vectors saved by the last fetch: only the profile (and any job fetched
    # before vectors were saved) still needs the model below.
    for job in jobs:
        embeddings.seed_cache(job.description, job.embedding, job.embedding_key)

    # Encode every job description in ONE batched call before scoring.
    # Without this, scoring N jobs costs N separate model encodes, which is
    # both very slow and memory-hungry. If it fails, keep going — scoring
    # falls back to a neutral semantic score (see matcher.score_semantic)
    # rather than failing the whole page.
    try:
        embeddings.warm_cache(
            [profile_full_text(profile)] + [job.description or "" for job in jobs]
        )
    except Exception:
        logger.warning("Embedding warm-up failed; continuing without it", exc_info=True)

    results = []
    failures = 0
    first_error = ""

    for job in jobs:
        try:
            result = compute_match(profile, job)
        except Exception:
            # One malformed posting must not take down the whole page.
            failures += 1
            if not first_error:
                first_error = traceback.format_exc()
            logger.warning("Scoring failed for job %s", job.id, exc_info=True)
            continue

        results.append(
            schemas.MatchOut(
                job=schemas.JobOut.model_validate(job),
                overall_score=result.overall_score,
                breakdown=schemas.MatchBreakdown(**result.breakdown),
                matched_skills=result.matched_skills,
                missing_skills=result.missing_skills,
                explanation=result.explanation,
            )
        )

    if not results:
        # Every single job failed — something systemic. Say so plainly instead
        # of returning an empty list the UI would render as "No matches found".
        # The traceback goes to the log, not to the browser: it shows code paths and data.
        logger.error("Could not score any of %s jobs. First error:\n%s", len(jobs), first_error[-2000:])
        raise HTTPException(
            status_code=500,
            detail=f"Could not score any of the {len(jobs)} jobs right now. Try again in a minute.",
        )

    if failures:
        logger.warning("Scored %s jobs, skipped %s", len(results), failures)

    if filters.min_score is not None:
        results = [r for r in results if r.overall_score >= filters.min_score]
    results.sort(key=lambda r: r.overall_score, reverse=True)
    return results[:limit]
