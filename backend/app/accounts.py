"""
Account helpers: email normalising, emailed link tokens, login limits.

Links ("verify" 24 h, "reset" 1 h) carry a random token; only its SHA-256
is stored, and a token is deleted when used, so it works once.
"""
import re
from datetime import datetime, timedelta

from sqlalchemy.orm import Session

from app import models
from app.passwords import verify_password
from app.security import hash_token, new_profile_token

TOKEN_LIFETIME = {"verify": timedelta(hours=24), "reset": timedelta(hours=1)}
LOGIN_WINDOW = timedelta(minutes=15)
MAX_FAILS_PER_EMAIL = 5
MAX_FAILS_PER_IP = 20

_EMAIL = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


def normalize_email(email: str) -> str:
    return (email or "").strip().lower()


def valid_email(email: str) -> bool:
    return len(email) <= 254 and bool(_EMAIL.match(email))


def confirmed_alert_email(profile) -> str:
    """
    The profile's alert address, but only if the account has proved it owns it:
    the confirmed sign-in email, or the Google account's (Google checks it).
    Anyone can type any address into the profile, and digests carry text the
    profile chose (its name, application notes), so an unconfirmed address
    would let one account send mail from us to a stranger.
    """
    wanted = normalize_email(profile.email or "")
    if not wanted:
        return ""
    confirmed = {normalize_email(profile.google_email or "")}
    if profile.email_verified_at is not None:
        confirmed.add(normalize_email(profile.account_email or ""))
    confirmed.discard("")
    return wanted if wanted in confirmed else ""


def new_email_token(db: Session, profile: models.Profile, purpose: str) -> str:
    """Create a link token (replacing older ones of the same purpose); caller commits."""
    db.query(models.EmailToken).filter_by(profile_id=profile.id, purpose=purpose).delete()
    token, token_hash = new_profile_token()
    db.add(
        models.EmailToken(
            profile_id=profile.id,
            purpose=purpose,
            token_hash=token_hash,
            expires_at=datetime.utcnow() + TOKEN_LIFETIME[purpose],
        )
    )
    return token


def consume_email_token(
    db: Session, token: str, purpose: str, password: str | None = None
) -> models.Profile | None:
    """
    The token's profile if it is valid for `purpose`, deleting the token.
    With `password`, it must also match the profile's password; a wrong one
    leaves the token unused.
    """
    row = db.query(models.EmailToken).filter_by(token_hash=hash_token(token or "")).first()
    if row is None or row.purpose != purpose:
        return None
    if password is not None and not verify_password(password, row.profile.password_hash):
        return None
    profile = row.profile
    db.delete(row)
    if row.expires_at < datetime.utcnow():
        db.commit()
        return None
    return profile


def release_unverified_claim(db: Session, email: str) -> None:
    """
    An unconfirmed sign-up only claims an address; anyone can make one. When
    someone else proves the address (a new sign-up, Google), the claim goes:
    its password, links and account email. A profile that existed before the
    sign-up (anonymous) stays with its own browser; a new empty one is deleted.
    """
    profile = (
        db.query(models.Profile)
        .filter_by(account_email=email)
        .filter(models.Profile.email_verified_at.is_(None))
        .first()
    )
    if profile is None:
        return
    db.query(models.EmailToken).filter_by(profile_id=profile.id).delete()
    if profile.access_token_hash:
        profile.account_email = None
        profile.password_hash = None
    else:
        db.delete(profile)
    db.flush()


def ip_blocked(db: Session, ip: str) -> bool:
    """Account emails (sign-up, forgot, resend) share the per-IP limit with failed logins."""
    since = datetime.utcnow() - LOGIN_WINDOW
    return (
        db.query(models.LoginAttempt)
        .filter(models.LoginAttempt.created_at >= since, models.LoginAttempt.ip == ip)
        .count()
        >= MAX_FAILS_PER_IP
    )


def login_blocked(db: Session, email: str, ip: str) -> bool:
    since = datetime.utcnow() - LOGIN_WINDOW
    recent = db.query(models.LoginAttempt).filter(models.LoginAttempt.created_at >= since)
    return (
        recent.filter_by(email=email).count() >= MAX_FAILS_PER_EMAIL
        or recent.filter_by(ip=ip).count() >= MAX_FAILS_PER_IP
    )


def record_failed_login(db: Session, email: str, ip: str) -> None:
    db.add(models.LoginAttempt(email=email[:255], ip=ip[:64]))
    db.commit()


def cleanup(db: Session) -> dict:
    """
    Daily clean-up. Link tokens are kept 7 days (an expired one is refused
    anyway), which also dates each sign-up: an account still unverified
    with no verify link from the last 7 days is dropped. A profile that
    existed before sign-up (anonymous) keeps its data and loses only the
    unfinished account.
    """
    now = datetime.utcnow()
    week_ago = now - timedelta(days=7)
    tokens = db.query(models.EmailToken).filter(models.EmailToken.created_at < week_ago).delete()
    db.query(models.LoginToken).filter(
        models.LoginToken.created_at < now - timedelta(days=30)
    ).delete()
    # Expired refresh tokens only: revoked-but-unexpired rows stay, so
    # presenting one again is still recognised as reuse (app/security.py).
    refresh = (
        db.query(models.RefreshToken)
        .filter(models.RefreshToken.expires_at < now)
        .delete()
    )
    attempts = (
        db.query(models.LoginAttempt)
        .filter(models.LoginAttempt.created_at < now - timedelta(days=1))
        .delete()
    )
    pending_signups = db.query(models.EmailToken.profile_id).filter_by(purpose="verify")
    stale = (
        db.query(models.Profile)
        .filter(
            models.Profile.password_hash.isnot(None),
            models.Profile.email_verified_at.is_(None),
            models.Profile.google_sub.is_(None),
            models.Profile.id.notin_(pending_signups),
        )
        .all()
    )
    for profile in stale:
        if profile.access_token_hash:
            profile.account_email = None
            profile.password_hash = None
        else:
            db.delete(profile)
    db.commit()
    return {"old_tokens": tokens, "old_login_attempts": attempts,
            "unverified_accounts": len(stale), "expired_refresh_tokens": refresh}
