from fastapi import APIRouter, Depends, Header, HTTPException
from sqlalchemy.orm import Session, joinedload

from app import models, schemas
from app.database import get_db
from app.deadlines import utcnow
from app.security import get_owned_profile, require_profile_owner

router = APIRouter(prefix="/shortlist", tags=["shortlist"])

_VALID_STATUSES = {
    "saved", "shortlisted", "not_interested",
    "applied", "interview", "offer", "rejected",
}
# Statuses that mean "I've applied": the first one sets applied_at.
_APPLIED_STATUSES = {"applied", "interview", "offer", "rejected"}


def _set_status(entry: models.Shortlist, status: str) -> None:
    if status not in _VALID_STATUSES:
        raise HTTPException(status_code=400, detail=f"status must be one of {sorted(_VALID_STATUSES)}")
    entry.status = status
    if status in _APPLIED_STATUSES and entry.applied_at is None:
        entry.applied_at = utcnow()


@router.post("", response_model=schemas.ShortlistOut)
def upsert_shortlist_entry(
    payload: schemas.ShortlistCreate,
    x_profile_token: str = Header(default=""),
    db: Session = Depends(get_db),
):
    if payload.status not in _VALID_STATUSES:
        raise HTTPException(status_code=400, detail=f"status must be one of {sorted(_VALID_STATUSES)}")

    get_owned_profile(payload.profile_id, x_profile_token, db)
    if not db.get(models.Job, payload.job_id):
        raise HTTPException(status_code=404, detail="Job not found")

    entry = (
        db.query(models.Shortlist)
        .filter_by(profile_id=payload.profile_id, job_id=payload.job_id)
        .first()
    )
    if not entry:
        entry = models.Shortlist(profile_id=payload.profile_id, job_id=payload.job_id)
        db.add(entry)
    _set_status(entry, payload.status)

    db.commit()
    db.refresh(entry)
    return entry


@router.patch("/entry/{entry_id}", response_model=schemas.ShortlistOut)
def update_entry(
    entry_id: int,
    payload: schemas.ShortlistUpdate,
    x_profile_token: str = Header(default=""),
    db: Session = Depends(get_db),
):
    """Change an application's stage, notes or next step."""
    entry = db.get(models.Shortlist, entry_id)
    if not entry:
        raise HTTPException(status_code=404, detail="Not in your list")
    get_owned_profile(entry.profile_id, x_profile_token, db)

    changes = payload.model_dump(exclude_unset=True)
    if changes.get("status") is not None:
        _set_status(entry, changes["status"])
    if changes.get("notes") is not None:
        entry.notes = changes["notes"]
    if changes.get("next_step") is not None:
        entry.next_step = changes["next_step"].strip()
    if "next_step_date" in changes:
        if changes["next_step_date"] != entry.next_step_date:
            entry.reminded_on = None  # a new date deserves its own reminder
        entry.next_step_date = changes["next_step_date"]

    db.commit()
    db.refresh(entry)
    return entry


@router.get("/{profile_id}", response_model=list[schemas.ShortlistOut])
def list_shortlist(
    profile: models.Profile = Depends(require_profile_owner),
    db: Session = Depends(get_db),
):
    return (
        db.query(models.Shortlist)
        .options(joinedload(models.Shortlist.job))  # one query, not one per entry
        .filter_by(profile_id=profile.id)
        .order_by(models.Shortlist.created_at.desc())
        .all()
    )
