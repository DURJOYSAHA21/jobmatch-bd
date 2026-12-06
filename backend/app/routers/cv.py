"""
Structured CVs (design doc §7.2). Every route is owner-only through
require_profile_owner, and a document is looked up together with its
profile id, so another user's document id gives 404.
"""
from datetime import datetime
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, UploadFile
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app import cvimport, llm, models
from app.config import AI_GLOBAL_DAILY_CAP, AI_IMPORTS_PER_DAY, MAX_CV_MB
from app.cvdoc import CVData, blank_cv, from_raw_text, sync_profile
from app.database import get_db
from app.security import require_profile_owner

router = APIRouter(prefix="/cv", tags=["cv"])

MAX_TAILORED = 20
Template = Literal["classic", "modern"]


class DocumentIn(BaseModel):
    title: str = Field(default="My CV", max_length=200)
    data: CVData
    template: Template = "classic"
    kind: Literal["base", "tailored"] = "base"


class DocumentUpdate(BaseModel):
    title: str | None = Field(default=None, max_length=200)
    data: CVData
    template: Template | None = None


class DocumentSummary(BaseModel):
    id: int
    title: str
    kind: str
    template: str
    job_id: int | None
    updated_at: datetime


class DocumentOut(DocumentSummary):
    data: CVData
    created_at: datetime


MAX_CV_CHARS = 200_000  # a real CV is a few thousand; each field has its own limit too


def _dump(data: CVData) -> str:
    text = data.model_dump_json()
    if len(text) > MAX_CV_CHARS:
        raise HTTPException(status_code=422, detail="This CV is too long. Shorten some sections.")
    return text


def _out(doc: models.CVDocument) -> DocumentOut:
    return DocumentOut(
        id=doc.id, title=doc.title, kind=doc.kind, template=doc.template, job_id=doc.job_id,
        updated_at=doc.updated_at, created_at=doc.created_at, data=CVData.model_validate_json(doc.data),
    )


def _document(db: Session, profile: models.Profile, doc_id: int) -> models.CVDocument:
    doc = db.query(models.CVDocument).filter_by(id=doc_id, profile_id=profile.id).first()
    if doc is None:
        raise HTTPException(status_code=404, detail="CV not found")
    return doc


@router.get("/{profile_id}/documents", response_model=list[DocumentSummary])
def list_documents(profile: models.Profile = Depends(require_profile_owner), db: Session = Depends(get_db)):
    docs = (
        db.query(models.CVDocument)
        .filter_by(profile_id=profile.id)
        .order_by(models.CVDocument.kind, models.CVDocument.updated_at.desc())
        .all()
    )
    return [DocumentSummary.model_validate(d, from_attributes=True) for d in docs]


@router.post("/{profile_id}/documents", response_model=DocumentOut, status_code=201)
def create_document(
    payload: DocumentIn,
    profile: models.Profile = Depends(require_profile_owner),
    db: Session = Depends(get_db),
):
    count = db.query(models.CVDocument).filter_by(profile_id=profile.id, kind=payload.kind).count()
    if payload.kind == "base" and count:
        raise HTTPException(status_code=409, detail="You already have a CV. Edit it instead.")
    if payload.kind == "tailored" and count >= MAX_TAILORED:
        raise HTTPException(
            status_code=409, detail=f"You can keep up to {MAX_TAILORED} tailored CVs. Delete one first."
        )
    doc = models.CVDocument(
        profile_id=profile.id, title=payload.title, kind=payload.kind, template=payload.template,
        data=_dump(payload.data),
    )
    db.add(doc)
    if payload.kind == "base":
        sync_profile(profile, payload.data)
    db.commit()
    db.refresh(doc)
    return _out(doc)


@router.get("/{profile_id}/documents/{doc_id}", response_model=DocumentOut)
def get_document(doc_id: int, profile: models.Profile = Depends(require_profile_owner), db: Session = Depends(get_db)):
    return _out(_document(db, profile, doc_id))


@router.put("/{profile_id}/documents/{doc_id}", response_model=DocumentOut)
def update_document(
    doc_id: int,
    payload: DocumentUpdate,
    profile: models.Profile = Depends(require_profile_owner),
    db: Session = Depends(get_db),
):
    doc = _document(db, profile, doc_id)
    doc.data = _dump(payload.data)
    if payload.title is not None:
        doc.title = payload.title
    if payload.template is not None:
        doc.template = payload.template
    doc.updated_at = datetime.utcnow()
    if doc.kind == "base":
        sync_profile(profile, payload.data)
    db.commit()
    db.refresh(doc)
    return _out(doc)


@router.delete("/{profile_id}/documents/{doc_id}")
def delete_document(doc_id: int, profile: models.Profile = Depends(require_profile_owner), db: Session = Depends(get_db)):
    db.delete(_document(db, profile, doc_id))
    db.commit()
    return {"status": "deleted"}


@router.post("/{profile_id}/blank", response_model=CVData)
def blank_draft(profile: models.Profile = Depends(require_profile_owner)):
    """A starting CV filled from the profile; not saved until the user saves it."""
    return blank_cv(profile)


class ImportOut(BaseModel):
    data: CVData
    ai_used: bool
    # Why AI wasn't used: no_ai | no_consent | quota | ai_failed ("" when it was).
    reason: str


def _ai_calls_today(db: Session, kind: str, profile_id: int | None = None) -> int:
    midnight = datetime.utcnow().replace(hour=0, minute=0, second=0, microsecond=0)
    query = db.query(models.AIUsage).filter(models.AIUsage.kind == kind, models.AIUsage.created_at >= midnight)
    if profile_id is not None:
        query = query.filter(models.AIUsage.profile_id == profile_id)
    return query.count()


# A plain def, not async: reading the file and the LLM call (up to 30 s)
# block, so FastAPI runs this in its thread pool instead of the event loop.
@router.post("/{profile_id}/import", response_model=ImportOut)
def import_cv(
    file: UploadFile,
    profile: models.Profile = Depends(require_profile_owner),
    db: Session = Depends(get_db),
):
    """
    Turn a PDF or DOCX into a CV draft for the user to review; nothing is
    saved here. AI structures it when the user agreed and has quota left;
    otherwise the text comes back in one section to split up by hand.
    """
    max_bytes = int(MAX_CV_MB * 1024 * 1024)
    data = file.file.read(max_bytes + 1)
    if len(data) > max_bytes:
        raise HTTPException(status_code=413, detail=f"File is too large (max {MAX_CV_MB:g} MB)")
    try:
        text = cvimport.extract_text(file.filename, data)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    if not llm.available():
        reason = "no_ai"
    elif profile.ai_consent_at is None:
        reason = "no_consent"
    elif (
        _ai_calls_today(db, "import", profile.id) >= AI_IMPORTS_PER_DAY
        or _ai_calls_today(db, "import") >= AI_GLOBAL_DAILY_CAP
    ):
        reason = "quota"
    else:
        try:
            structured = cvimport.structure(text)
        except llm.Unavailable:
            reason = "ai_failed"
        else:
            db.add(models.AIUsage(profile_id=profile.id, kind="import"))
            db.commit()
            return ImportOut(data=structured, ai_used=True, reason="")
    return ImportOut(data=from_raw_text(text), ai_used=False, reason=reason)


@router.post("/{profile_id}/ai-consent")
def give_ai_consent(profile: models.Profile = Depends(require_profile_owner), db: Session = Depends(get_db)):
    """The user agreed that AI features send their CV to the LLM provider (one time)."""
    profile.ai_consent_at = profile.ai_consent_at or datetime.utcnow()
    db.commit()
    return {"ai_consent_at": profile.ai_consent_at}
