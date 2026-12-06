"""
Structured CVs (design doc §7.2). Every route is owner-only through
require_profile_owner, and a document is looked up together with its
profile id, so another user's document id gives 404.
"""
from datetime import datetime
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app import models
from app.cvdoc import CVData, blank_cv, sync_profile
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
