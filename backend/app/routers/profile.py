from fastapi import APIRouter, Depends, HTTPException, UploadFile
from sqlalchemy.orm import Session

from app import models, schemas
from app.database import get_db
from app.nlp.cv_parser import parse_cv
from app.security import new_profile_token, require_profile_owner

router = APIRouter(prefix="/profile", tags=["profile"])


@router.post("", response_model=schemas.ProfileCreatedOut)
def create_profile(payload: schemas.ProfileCreate, db: Session = Depends(get_db)):
    token, token_hash = new_profile_token()
    profile = models.Profile(**payload.model_dump(), access_token_hash=token_hash)
    db.add(profile)
    db.commit()
    db.refresh(profile)
    # The only time the token is sent: the database keeps just its hash.
    return schemas.ProfileCreatedOut(
        **schemas.ProfileOut.model_validate(profile).model_dump(), access_token=token
    )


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


@router.post("/{profile_id}/cv", response_model=schemas.CVParseOut)
async def upload_cv(
    file: UploadFile,
    profile: models.Profile = Depends(require_profile_owner),
    db: Session = Depends(get_db),
):
    """
    Parse an uploaded PDF CV and merge extracted skills/education into
    the profile. Returns what was found so the frontend can show the
    user what got auto-filled (and let them correct it).
    """
    if file.content_type != "application/pdf":
        raise HTTPException(status_code=400, detail="Please upload a PDF file")

    file_bytes = await file.read()
    parsed = parse_cv(file_bytes)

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
