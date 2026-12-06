import re
from datetime import datetime

from fastapi import APIRouter, Depends, HTTPException, Response, UploadFile
from sqlalchemy import func
from sqlalchemy.orm import Session

from app import models, schemas
from app.config import MAX_CV_MB, MAX_TOTAL_CV_MB
from app.database import get_db
from app.job_filters import JobFilters
from app.nlp.cv_parser import parse_cv
from app.security import require_profile_owner

router = APIRouter(prefix="/profile", tags=["profile"])


@router.post("", status_code=410)
def create_profile():
    """Gone: profiles come with an account now (POST /auth/signup or Google)."""
    raise HTTPException(status_code=410, detail="Create an account to continue")


@router.get("/{profile_id}", response_model=schemas.ProfileOut)
def get_profile(profile: models.Profile = Depends(require_profile_owner)):
    return profile


@router.put("/{profile_id}", response_model=schemas.ProfileOut)
def update_profile(
    payload: schemas.ProfileCreate,
    profile: models.Profile = Depends(require_profile_owner),
    db: Session = Depends(get_db),
):
    for field, value in payload.model_dump().items():
        setattr(profile, field, value)
    db.commit()
    db.refresh(profile)
    return profile


@router.delete("/{profile_id}")
def delete_account(
    payload: schemas.DeleteAccountIn,
    profile: models.Profile = Depends(require_profile_owner),
    db: Session = Depends(get_db),
):
    """Delete the account and everything in it: CV, tracker, sign-ins (privacy policy)."""
    if payload.confirm != "DELETE":
        raise HTTPException(status_code=400, detail='Type DELETE to confirm')
    db.delete(profile)  # cascades: CV, tracker, login and email tokens
    db.commit()
    return {"status": "deleted"}


@router.put("/{profile_id}/filters", response_model=schemas.ProfileOut)
def save_filters(
    filters: JobFilters,
    profile: models.Profile = Depends(require_profile_owner),
    db: Session = Depends(get_db),
):
    """Save this profile's filters; the alert email uses them too."""
    profile.job_filters = filters.model_dump_json(exclude_defaults=True)
    db.commit()
    db.refresh(profile)
    return profile


@router.post("/{profile_id}/cv", response_model=schemas.CVParseOut)
async def upload_cv(
    file: UploadFile,
    profile: models.Profile = Depends(require_profile_owner),
    db: Session = Depends(get_db),
):
    """
    Parse an uploaded PDF CV, save it (replacing any earlier one) and merge
    extracted skills/education into the profile. Returns what was found so
    the frontend can show the user what got auto-filled (and let them
    correct it).
    """
    if file.content_type != "application/pdf":
        raise HTTPException(status_code=400, detail="Please upload a PDF file")

    max_bytes = int(MAX_CV_MB * 1024 * 1024)
    # Read one byte past the limit: enough to know it's too big without
    # pulling a huge upload into memory.
    file_bytes = await file.read(max_bytes + 1)
    if len(file_bytes) > max_bytes:
        raise HTTPException(status_code=413, detail=f"CV is too large (max {MAX_CV_MB:g} MB)")
    # The browser's content type is just a claim; real PDFs start with %PDF-.
    if not file_bytes.startswith(b"%PDF-"):
        raise HTTPException(status_code=400, detail="That file isn't a valid PDF")
    # Everyone's CVs share one database: refuse new uploads once it's near full.
    # This profile's current CV is about to be replaced, so it doesn't count.
    used = (
        db.query(func.coalesce(func.sum(models.CVFile.size_bytes), 0))
        .filter(models.CVFile.profile_id != profile.id)
        .scalar()
    )
    if used + len(file_bytes) > MAX_TOTAL_CV_MB * 1024 * 1024:
        raise HTTPException(
            status_code=507,
            detail="CV storage is full right now, so the CV wasn't saved. Please try again later.",
        )
    try:
        parsed = parse_cv(file_bytes)
    except Exception as exc:
        raise HTTPException(status_code=400, detail="Couldn't read this PDF. Is it damaged or password-protected?") from exc

    cv = profile.cv or models.CVFile(profile_id=profile.id)
    cv.filename = _safe_filename(file.filename)
    cv.content = file_bytes
    cv.size_bytes = len(file_bytes)
    cv.text = parsed["raw_text"][:100_000]
    cv.uploaded_at = datetime.utcnow()
    profile.cv = cv

    existing_skills = {s.strip() for s in profile.skills.split(",") if s.strip()}
    merged_skills = sorted(existing_skills | set(parsed["skills"]))
    profile.skills = ", ".join(merged_skills)

    if not profile.education and parsed["education_guess"]:
        profile.education = parsed["education_guess"]

    db.commit()

    return schemas.CVParseOut(
        raw_text_preview=parsed["raw_text"][:500],
        skills=parsed["skills"],
        education_guess=parsed["education_guess"],
    )


@router.get("/{profile_id}/cv")
def download_cv(
    profile: models.Profile = Depends(require_profile_owner),
):
    """The saved CV as a PDF download. Owner only: a CV is personal data."""
    if not profile.cv:
        raise HTTPException(status_code=404, detail="No CV saved for this profile")
    return Response(
        content=profile.cv.content,
        media_type="application/pdf",
        headers={
            "Content-Disposition": f'attachment; filename="{profile.cv.filename}"',
            # Personal data: don't let shared proxies or the browser cache keep it.
            "Cache-Control": "private, no-store",
        },
    )


@router.delete("/{profile_id}/cv")
def delete_cv(
    profile: models.Profile = Depends(require_profile_owner),
    db: Session = Depends(get_db),
):
    """Remove the saved CV. Skills already merged into the profile stay."""
    if profile.cv:
        db.delete(profile.cv)
        db.commit()
    return {"status": "deleted"}


def _safe_filename(name: str | None) -> str:
    """
    Keep a readable name but nothing that could break the download header
    (quotes, newlines) or point at a path.
    """
    name = (name or "").replace("\\", "/").rsplit("/", 1)[-1]
    name = re.sub(r"[^A-Za-z0-9._ -]", "_", name).strip(" .")[:120]
    if not name.lower().endswith(".pdf"):
        name = (name or "cv") + ".pdf"
    return name
