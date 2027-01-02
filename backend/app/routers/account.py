"""
Email/password accounts (design doc §7.1).

Sign-up sends a verification link; the account works once it is clicked.
Login returns a token for this browser (models.LoginToken, the same as a
Google sign-in), sent back as X-Profile-Token. Messages never reveal whether
an email has an account, except sign-up, which has to say "taken".
"""
from datetime import datetime, timedelta

from fastapi import APIRouter, BackgroundTasks, Depends, Header, HTTPException, Request, Response
from sqlalchemy.orm import Session

from app import models, schemas
from app.accounts import (
    consume_email_token,
    ip_blocked,
    login_blocked,
    new_email_token,
    normalize_email,
    record_failed_login,
    release_unverified_claim,
    valid_email,
)
from app.config import REFRESH_TOKEN_ENABLED, SITE_URL
from app.database import SessionLocal, get_db
from app.notifications.outbox import send_counted
from app.passwords import hash_password, verify_password
from app.refresh_cookie import set_refresh_cookie
from app.security import new_login_token, new_refresh_token, token_opens_profile

router = APIRouter(prefix="/auth", tags=["account"])

WRONG_LOGIN = "Wrong email or password"


def _limit_ip(db: Session, request: Request) -> None:
    """Every request that can send an email counts against the IP's limit."""
    ip = request.client.host if request.client else ""
    if ip_blocked(db, ip):
        raise HTTPException(status_code=429, detail="Too many requests. Try again in 15 minutes.")
    record_failed_login(db, "", ip)


def _email_or_422(raw: str) -> str:
    email = normalize_email(raw)
    if not valid_email(email):
        raise HTTPException(status_code=422, detail="Please enter a valid email address")
    return email


def _logged_in(db: Session, profile: models.Profile, response: Response, is_new: bool = False) -> schemas.GoogleLoginOut:
    token = new_login_token(profile, db)
    # Phase 2 only (docs/operations/token-phase2.md): null while off.
    refresh_plain = new_refresh_token(profile, db) if REFRESH_TOKEN_ENABLED else None
    db.commit()
    db.refresh(profile)
    if refresh_plain:
        set_refresh_cookie(response, refresh_plain)
    return schemas.GoogleLoginOut(
        **schemas.ProfileOut.model_validate(profile).model_dump(),
        access_token=token,
        is_new=is_new,
        refresh_token=None,  # cookie-only
    )


def _send_account_email(to: str, subject: str, body: str) -> None:
    """Runs after the answer is sent, in its own session (the request's is closed by then)."""
    with SessionLocal() as db:
        send_counted(db, to, subject, body, kind="account")


def _send_verify_link(db: Session, profile: models.Profile, background: BackgroundTasks) -> None:
    token = new_email_token(db, profile, "verify")
    db.commit()
    # Sent in the background: if the answer waited for the mail server, the
    # time it takes would show which addresses have an account (resend, forgot).
    background.add_task(
        _send_account_email,
        profile.account_email,
        "Confirm your JobMatch BD account",
        "Welcome to JobMatch BD!\n\nConfirm your email address to start using your account:\n"
        f"{SITE_URL}/?verify={token}\n\nThe link works for 24 hours. "
        "If you didn't sign up, ignore this email.\n\n— JobMatch BD",
    )


@router.post("/signup", status_code=201)
def signup(
    payload: schemas.SignupIn,
    request: Request,
    background: BackgroundTasks,
    x_profile_token: str = Header(default=""),
    db: Session = Depends(get_db),
):
    _limit_ip(db, request)
    email = _email_or_422(payload.email)
    existing = db.query(models.Profile).filter_by(account_email=email).first()
    if existing is not None and existing.email_verified_at is not None:
        raise HTTPException(
            status_code=409,
            detail="An account with this email already exists. Sign in, or reset your password.",
        )
    # An unconfirmed sign-up proves nothing: this one replaces it.
    release_unverified_claim(db, email)
    profile = None
    if payload.profile_id is not None:
        current = db.get(models.Profile, payload.profile_id)
        # Keep this browser's anonymous profile, but only with its own token.
        if current is not None and current.is_anonymous and token_opens_profile(current, x_profile_token, db):
            profile = current
    if profile is None:
        profile = models.Profile()
        db.add(profile)
    profile.account_email = email
    profile.password_hash = hash_password(payload.password)
    db.flush()
    _send_verify_link(db, profile, background)
    return {"status": "verification_sent"}


@router.post("/verify", response_model=schemas.GoogleLoginOut)
def verify_email(payload: schemas.VerifyIn, response: Response, db: Session = Depends(get_db)):
    # The link proves the mailbox; the password proves it's the same person
    # who signed up, so nobody can sign up with your address and keep a way in.
    profile = consume_email_token(db, payload.token, "verify", password=payload.password)
    if profile is None:
        raise HTTPException(
            status_code=400,
            detail="This link is invalid or expired, or the password isn't the one you chose when signing up.",
        )
    is_new = profile.access_token_hash is None and not (profile.skills or profile.name)
    profile.email_verified_at = datetime.utcnow()
    # The account is the way in from now on: retire the browser-only token.
    profile.access_token_hash = None
    return _logged_in(db, profile, response, is_new=is_new)


def _sent_recently(db: Session, profile: models.Profile, purpose: str) -> bool:
    """At most one link a minute per address, so nobody can flood an inbox."""
    since = datetime.utcnow() - timedelta(minutes=1)
    return (
        db.query(models.EmailToken.id)
        .filter_by(profile_id=profile.id, purpose=purpose)
        .filter(models.EmailToken.created_at >= since)
        .first()
        is not None
    )


@router.post("/resend-verification")
def resend_verification(
    payload: schemas.EmailIn, request: Request, background: BackgroundTasks, db: Session = Depends(get_db)
):
    _limit_ip(db, request)
    profile = db.query(models.Profile).filter_by(account_email=normalize_email(payload.email)).first()
    if profile is not None and profile.email_verified_at is None:
        if not _sent_recently(db, profile, "verify"):
            _send_verify_link(db, profile, background)
    return {"status": "ok"}


@router.post("/login", response_model=schemas.GoogleLoginOut)
def login(payload: schemas.LoginIn, request: Request, response: Response, db: Session = Depends(get_db)):
    email = normalize_email(payload.email)
    ip = request.client.host if request.client else ""
    if login_blocked(db, email, ip):
        raise HTTPException(status_code=429, detail="Too many failed attempts. Try again in 15 minutes.")
    profile = db.query(models.Profile).filter_by(account_email=email).first()
    if not verify_password(payload.password, profile.password_hash if profile else None):
        record_failed_login(db, email, ip)
        raise HTTPException(status_code=401, detail=WRONG_LOGIN)
    if profile.email_verified_at is None:
        raise HTTPException(status_code=403, detail="Confirm your email first: we sent you a link.")
    return _logged_in(db, profile, response)


@router.post("/forgot-password")
def forgot_password(
    payload: schemas.EmailIn, request: Request, background: BackgroundTasks, db: Session = Depends(get_db)
):
    _limit_ip(db, request)
    profile = db.query(models.Profile).filter_by(account_email=normalize_email(payload.email)).first()
    # Only confirmed accounts: an unconfirmed one is replaced by signing up again.
    if profile is not None and profile.email_verified_at is not None and not _sent_recently(db, profile, "reset"):
        token = new_email_token(db, profile, "reset")
        db.commit()
        background.add_task(
            _send_account_email,
            profile.account_email,
            "Reset your JobMatch BD password",
            f"Someone asked to reset the password of this JobMatch BD account.\n\n"
            f"Choose a new password here:\n{SITE_URL}/?reset={token}\n\n"
            "The link works once, for 1 hour. If it wasn't you, ignore this email: "
            "your password stays the same.\n\n— JobMatch BD",
        )
    return {"status": "ok"}


@router.post("/reset-password", response_model=schemas.GoogleLoginOut)
def reset_password(payload: schemas.ResetPasswordIn, response: Response, db: Session = Depends(get_db)):
    profile = consume_email_token(db, payload.token, "reset")
    if profile is None:
        raise HTTPException(status_code=400, detail="This link is invalid or has expired. Request a new one.")
    profile.password_hash = hash_password(payload.password)
    profile.email_verified_at = profile.email_verified_at or datetime.utcnow()  # they read the email
    # Sign out everywhere: whoever knew the old password loses access.
    db.query(models.LoginToken).filter_by(profile_id=profile.id).delete()
    profile.access_token_hash = None
    return _logged_in(db, profile, response)
