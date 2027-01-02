"""
Structured CVs (design doc §7.2). Every route is owner-only through
require_profile_owner, and a document is looked up together with its
profile id, so another user's document id gives 404.
"""
import json
import logging
import re
from datetime import datetime
from types import SimpleNamespace
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Response, UploadFile
from pydantic import BaseModel, Field, ValidationError, model_validator
from sqlalchemy.orm import Session

from app import cvimport, cvparse, jobtext, llm, models, rank, tailor, textdiff
from app.config import AI_GLOBAL_DAILY_CAP, AI_IMPORTS_PER_DAY, AI_TAILORS_PER_DAY, MAX_CV_MB
from app.cvdoc import CVData, blank_cv, from_raw_text, sync_profile
from app.nlp.matcher import compute_match
from app.render import docx as docx_render, pdf
from app.database import get_db
from app.security import require_profile_owner

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/cv", tags=["cv"])

MAX_TAILORED = 20
Template = Literal["classic", "modern", "compact"]  # app/render/pdf.py TEMPLATES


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


class ReviewChange(BaseModel):
    """One AI wording change of a tailored CV, with a word diff for the editor."""

    id: str
    kind: Literal["bullet", "summary"]
    where: str
    original: str
    proposed: str
    status: Literal["pending", "accepted", "rejected"]
    diff: list[dict]


class DocumentOut(DocumentSummary):
    data: CVData
    created_at: datetime
    review: list[ReviewChange] = []


class ReviewDecision(BaseModel):
    decision: Literal["accepted", "rejected"]


MAX_CV_CHARS = 200_000  # a real CV is a few thousand; each field has its own limit too


def _dump(data: CVData) -> str:
    try:  # a tailored copy is built in code: check it, or every later read of it fails
        CVData.model_validate(data.model_dump())
    except ValidationError as exc:
        raise HTTPException(status_code=422, detail="This CV doesn't fit the CV limits. Shorten some sections.") from exc
    text = data.model_dump_json()
    if len(text) > MAX_CV_CHARS:
        raise HTTPException(status_code=422, detail="This CV is too long. Shorten some sections.")
    return text


def _out(doc: models.CVDocument) -> DocumentOut:
    return DocumentOut(
        id=doc.id, title=doc.title, kind=doc.kind, template=doc.template, job_id=doc.job_id,
        updated_at=doc.updated_at, created_at=doc.created_at, data=CVData.model_validate_json(doc.data),
        review=[ReviewChange(**c, diff=textdiff.diff_words(c["original"], c["proposed"]))
                for c in json.loads(doc.review or "[]")],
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


DOCX_TYPE = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"


def _file(doc: models.CVDocument, content: bytes, media_type: str, ext: str) -> Response:
    # ASCII letters, digits, spaces, _ and - only: quotes, slashes or line breaks could break the header.
    name = " ".join(re.sub(r"[^A-Za-z0-9 _-]+", " ", doc.title).split())[:80] or "cv"
    return Response(content, media_type=media_type,
                    headers={"Content-Disposition": f'attachment; filename="{name}.{ext}"'})


def _rendered(render, *args) -> bytes:
    try:
        return render(*args)
    except pdf.RenderBusy as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    except pdf.RenderError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@router.get("/{profile_id}/documents/{doc_id}/pdf")
def download_pdf(doc_id: int, profile: models.Profile = Depends(require_profile_owner), db: Session = Depends(get_db)):
    """The CV as a PDF in its saved template (app/render/pdf.py)."""
    doc = _document(db, profile, doc_id)
    data = CVData.model_validate_json(doc.data)
    return _file(doc, _rendered(pdf.render_pdf, data, doc.template), "application/pdf", "pdf")


@router.get("/{profile_id}/documents/{doc_id}/docx")
def download_docx(doc_id: int, profile: models.Profile = Depends(require_profile_owner), db: Session = Depends(get_db)):
    """The CV as a plain Word file (app/render/docx.py)."""
    doc = _document(db, profile, doc_id)
    data = CVData.model_validate_json(doc.data)
    return _file(doc, _rendered(docx_render.render_docx, data), DOCX_TYPE, "docx")


@router.post("/{profile_id}/documents/{doc_id}/review/{change_id}", response_model=DocumentOut)
def decide_change(
    doc_id: int,
    change_id: str,
    payload: ReviewDecision,
    profile: models.Profile = Depends(require_profile_owner),
    db: Session = Depends(get_db),
):
    """
    Record the person's decision on one AI change. The CV itself is not touched here: the editor puts a
    rejected change's original back and saves it with the rest of the CV, so unsaved edits are never lost.
    """
    # Row lock (Postgres): two quick decisions read-modify-write the same JSON, and the last one must not
    # drop the first. SQLite ignores it; the editor also sends one decision at a time.
    doc = (db.query(models.CVDocument).filter_by(id=doc_id, profile_id=profile.id).with_for_update().first())
    if doc is None:
        raise HTTPException(status_code=404, detail="CV not found")
    review = json.loads(doc.review or "[]")
    change = next((c for c in review if c["id"] == change_id), None)
    if change is None:
        raise HTTPException(status_code=404, detail="No such change.")
    change["status"] = payload.decision
    doc.review = json.dumps(review)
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
    # With ai_failed, which failure (llm.Unavailable.kind): key | too_big | busy | timeout | bad_answer | provider.
    ai_error: str = ""


def _unique_title(db: Session, profile_id: int, title: str) -> str:
    """A second tailoring for the same job gets "(2)", so the CV list can tell the copies apart."""
    taken = {t for (t,) in db.query(models.CVDocument.title).filter(models.CVDocument.profile_id == profile_id)}
    n, unique = 1, title
    while unique in taken:
        n += 1
        unique = f"{title} ({n})"
    return unique


def _reserve_ai(db: Session, kind: str, profile_id: int, per_day: int):
    """Reserve one AI call before making it, or None if quota is full.

    Counting then calling races: parallel requests all pass the count.
    Reserving (insert + commit under a Postgres advisory lock) makes the
    count include in-flight calls; the caller deletes the row on failure.
    """
    from sqlalchemy import text

    if db.bind is not None and db.bind.dialect.name == "postgresql":
        db.execute(text("SELECT pg_advisory_xact_lock(hashtext(:k))"), {"k": f"ai:{kind}"})
    if _ai_calls_today(db, kind, profile_id) >= per_day or _ai_calls_today(db, kind) >= AI_GLOBAL_DAILY_CAP:
        db.rollback()
        return None
    row = models.AIUsage(profile_id=profile_id, kind=kind)
    db.add(row)
    db.commit()
    db.refresh(row)
    return row


def _release_ai(db: Session, row) -> None:
    if row is not None:
        db.query(models.AIUsage).filter_by(id=row.id).delete()
        db.commit()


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
    saved here. Rules sort a CV with headings (app/cvparse.py); AI is used only
    when they can't, the user agreed and has quota left; otherwise the text
    comes back in one section to split up by hand.
    """
    max_bytes = int(MAX_CV_MB * 1024 * 1024)
    data = file.file.read(max_bytes + 1)
    if len(data) > max_bytes:
        raise HTTPException(status_code=413, detail=f"File is too large (max {MAX_CV_MB:g} MB)")
    try:
        text = cvimport.extract_text(file.filename, data)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    parsed = cvparse.parse_cv(text, links=cvimport.pdf_links(data))
    if cvparse.found_sections(parsed) >= 2:
        return ImportOut(data=parsed, ai_used=False, reason="rules")
    ai_error = ""
    if not llm.available():
        reason = "no_ai"
    elif profile.ai_consent_at is None:
        reason = "no_consent"
    else:
        reservation = _reserve_ai(db, "import", profile.id, AI_IMPORTS_PER_DAY)
        if reservation is None:
            reason = "quota"
        else:
            try:
                structured = cvimport.structure(text)
            except llm.Unavailable as exc:
                _release_ai(db, reservation)
                logger.warning("AI import failed (%s): %s", exc.kind, exc)
                reason, ai_error = "ai_failed", exc.kind
            else:
                return ImportOut(data=structured, ai_used=True, reason="")
    return ImportOut(data=from_raw_text(text), ai_used=False, reason=reason, ai_error=ai_error)


@router.post("/{profile_id}/split", response_model=ImportOut)
def split_base(profile: models.Profile = Depends(require_profile_owner), db: Session = Depends(get_db)):
    """The saved base CV, when it is still one block of text, sorted into sections as a draft to
    review; nothing is saved here."""
    base_doc = db.query(models.CVDocument).filter_by(profile_id=profile.id, kind="base").first()
    if base_doc is None:
        raise HTTPException(status_code=404, detail="Make your CV in the My CV tab first.")
    data = cvparse.split_raw(CVData.model_validate_json(base_doc.data))
    if data is None:
        raise HTTPException(status_code=409, detail="We couldn't find sections in this CV's text.")
    return ImportOut(data=data, ai_used=False, reason="rules")


@router.post("/{profile_id}/ai-consent")
def give_ai_consent(profile: models.Profile = Depends(require_profile_owner), db: Session = Depends(get_db)):
    """The user agreed that AI features send their CV to the LLM provider (one time)."""
    profile.ai_consent_at = profile.ai_consent_at or datetime.utcnow()
    db.commit()
    return {"ai_consent_at": profile.ai_consent_at}


class TailorIn(BaseModel):
    """Exactly one of: a job in our database, pasted text, or a link."""

    job_id: int | None = None
    text: str | None = Field(default=None, max_length=tailor.MAX_JOB_CHARS)
    url: str | None = Field(default=None, max_length=2000)

    @model_validator(mode="after")
    def _one_source(self):
        given = [self.job_id is not None, bool((self.text or "").strip()), bool((self.url or "").strip())]
        if sum(given) != 1:
            raise ValueError("Give exactly one of job_id, text or url")
        return self


class TailorOut(BaseModel):
    document: DocumentOut | None  # the saved tailored CV (by AI, or by rank.py without it)
    ai_used: bool
    reason: str  # as ImportOut.reason
    ai_error: str = ""  # as ImportOut.ai_error
    missing_keywords: list[str]  # shown as "add only if true", never added by us
    changes: list[str]
    score_before: float
    score_after: float | None


def _scored_as(profile: models.Profile, data: CVData) -> SimpleNamespace:
    """The profile as the matcher would see it with this CV as the base CV."""
    copy = SimpleNamespace(name=profile.name, skills=profile.skills, education=profile.education,
                           experience=profile.experience, interests=profile.interests, location=profile.location)
    sync_profile(copy, data)
    return copy


# A plain def: the URL fetch and the LLM call block (see import_cv).
@router.post("/{profile_id}/tailor", response_model=TailorOut)
def tailor_cv(body: TailorIn, profile: models.Profile = Depends(require_profile_owner), db: Session = Depends(get_db)):
    """
    Tailor the base CV to one job and save it as a "tailored" document. With AI
    (consent, quota, a key) the model proposes wording that tailor.py checks;
    without AI, or when it fails, rank.py reorders what the person wrote.
    """
    base_doc = db.query(models.CVDocument).filter_by(profile_id=profile.id, kind="base").first()
    if base_doc is None:
        raise HTTPException(status_code=409, detail="Make your CV in the My CV tab first.")
    base = CVData.model_validate_json(base_doc.data)
    # A CV still in one block of text (an old import) has nothing to reorder or reword: sort it
    # into sections first. The saved base CV is left as it is; the tailored copy gets the sections.
    split = cvparse.split_raw(base)
    if split is not None:
        base = split
    # Checked before the job text is fetched, so a full list costs no fetch.
    if db.query(models.CVDocument).filter_by(profile_id=profile.id, kind="tailored").count() >= MAX_TAILORED:
        raise HTTPException(status_code=409, detail=f"You have {MAX_TAILORED} tailored CVs. Delete one first.")

    job = None
    if body.job_id is not None:
        job = db.get(models.Job, body.job_id)
        if job is None or not (job.description or "").strip():
            raise HTTPException(status_code=404, detail="Job not found")
        text = f"{job.title}\n{job.company}\n{job.description}"
    elif (body.url or "").strip():
        try:
            text = jobtext.fetch_job_text(body.url)
        except jobtext.JobTextError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
    else:
        text = body.text.strip()

    job_like = SimpleNamespace(title=job.title if job else "", description=text, location=job.location if job else "")
    before = compute_match(_scored_as(profile, base), job_like)

    result = None
    reason = ai_error = ""
    if not llm.available():
        reason = "no_ai"
    elif profile.ai_consent_at is None:
        reason = "no_consent"
    else:
        reservation = _reserve_ai(db, "tailor", profile.id, AI_TAILORS_PER_DAY)
        if reservation is None:
            reason = "quota"
        else:
            try:
                result = tailor.tailor(base, text)
            except llm.Unavailable as exc:
                _release_ai(db, reservation)
                logger.warning("AI tailoring failed (%s): %s", exc.kind, exc)
                reason, ai_error = "ai_failed", exc.kind
    if result is None:
        result = rank.deterministic(base, text)

    title = f"CV for {job.title} at {job.company}" if job else "CV for a pasted job"
    title = _unique_title(db, profile.id, title[:190])
    doc = models.CVDocument(
        profile_id=profile.id, kind="tailored", title=title[:200], template=base_doc.template,
        data=_dump(result.data), job_id=job.id if job else None, job_snapshot=text,
        review=json.dumps(result.review) if result.review else None,
    )
    db.add(doc)
    db.commit()
    after = compute_match(_scored_as(profile, result.data), job_like)
    missing = list(dict.fromkeys([*result.missing_keywords, *after.missing_skills]))
    return TailorOut(document=_out(doc), ai_used=not reason, reason=reason, ai_error=ai_error, missing_keywords=missing,
                     changes=result.changes, score_before=before.overall_score, score_after=after.overall_score)
