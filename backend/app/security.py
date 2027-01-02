"""
Access checks.

- Admin: endpoints that change everyone's data (or show server internals)
  need the `X-Admin-Key` header to equal the ADMIN_KEY env var. With no
  ADMIN_KEY configured, they are switched off entirely.
- Profile owner: creating a profile returns a random token once. Requests
  about that profile must send it as the `X-Profile-Token` header. Only a
  SHA-256 hash of the token is stored, so a database leak doesn't reveal it.
- Google sign-in (routers/auth.py) gives each signed-in browser its own
  token, stored as a LoginToken row; it opens the profile the same way.
"""
import hashlib
import secrets
import uuid
from datetime import datetime, timedelta

from fastapi import Depends, Header, HTTPException
from sqlalchemy.orm import Session

from app import models
from app.config import ADMIN_KEY, REFRESH_TOKEN_DAYS
from app.database import get_db


def is_admin(x_admin_key: str) -> bool:
    # compare_digest takes the same time whether the first or last character
    # is wrong, so the key can't be guessed one character at a time. Compare
    # bytes: with str it raises on non-ASCII input (a 500 instead of a 403).
    return bool(ADMIN_KEY) and secrets.compare_digest(
        (x_admin_key or "").encode(), ADMIN_KEY.encode()
    )


def require_admin(x_admin_key: str = Header(default="")) -> None:
    if not is_admin(x_admin_key):
        raise HTTPException(status_code=403, detail="Admin key required")


def new_profile_token() -> tuple[str, str]:
    """Return (token for the client, hash to store)."""
    token = secrets.token_urlsafe(32)
    return token, hash_token(token)


def hash_token(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def get_owned_profile(
    profile_id: int, x_profile_token: str, db: Session
) -> models.Profile:
    """The profile, if the token belongs to it: 404 if unknown, 403 if not yours."""
    profile = db.get(models.Profile, profile_id)
    if not profile:
        raise HTTPException(status_code=404, detail="Profile not found")
    if not token_opens_profile(profile, x_profile_token, db):
        raise HTTPException(status_code=403, detail="This profile belongs to another browser")
    return profile


def token_opens_profile(profile: models.Profile, token: str, db: Session) -> bool:
    """True for the creating browser's token or any Google sign-in token of this profile."""
    if not token:
        return False
    token_hash = hash_token(token)
    if profile.access_token_hash and secrets.compare_digest(
        token_hash.encode(), profile.access_token_hash.encode()
    ):
        return True
    # Looked up by the hash of a 256-bit random token, so the lookup's timing
    # can't help anyone guess a token.
    # Sign-in tokens expire 30 days after creation, so a leaked token
    # (e.g. from localStorage via XSS) does not work forever.
    return (
        db.query(models.LoginToken.id)
        .filter_by(profile_id=profile.id, token_hash=token_hash)
        .filter(models.LoginToken.created_at >= datetime.utcnow() - timedelta(days=30))
        .first()
        is not None
    )


def new_login_token(profile: models.Profile, db: Session) -> str:
    """Create a sign-in token for one browser; returns the plain token (caller commits)."""
    token, token_hash = new_profile_token()
    db.add(models.LoginToken(profile_id=profile.id, token_hash=token_hash))
    return token


def require_profile_owner(
    profile_id: int,
    x_profile_token: str = Header(default=""),
    db: Session = Depends(get_db),
) -> models.Profile:
    """Dependency for routes with {profile_id} in the path."""
    return get_owned_profile(profile_id, x_profile_token, db)


# ---------- Refresh tokens (phase 2, behind REFRESH_TOKEN_ENABLED) ----------
# See docs/operations/token-phase2.md. These helpers are only reached
# when the flag is on; with it off, sign-in is exactly as before.

def new_refresh_token(
    profile: models.Profile, db: Session, family_id: str | None = None
) -> str:
    """Create a refresh token (a new family unless rotating); caller commits."""
    token, token_hash = new_profile_token()
    db.add(
        models.RefreshToken(
            profile_id=profile.id,
            token_hash=token_hash,
            family_id=family_id or uuid.uuid4().hex,
            expires_at=datetime.utcnow() + timedelta(days=REFRESH_TOKEN_DAYS),
        )
    )
    return token


def _revoke_refresh_family(db: Session, family_id: str, now: datetime) -> None:
    (
        db.query(models.RefreshToken)
        .filter_by(family_id=family_id)
        .filter(models.RefreshToken.revoked_at.is_(None))
        .update({"revoked_at": now}, synchronize_session=False)
    )


def rotate_refresh_token(
    db: Session, token: str
) -> tuple[models.Profile, str] | None:
    """
    Exchange a refresh token for (profile, new refresh token); caller
    commits. None for an unknown or expired token. Presenting an
    already-rotated (revoked) token revokes the whole family first:
    the token was copied, so every device in that family must sign in
    again. That commit happens here, so the revocation survives the
    401 the caller is about to return.
    """
    if not token:
        return None
    row = (
        db.query(models.RefreshToken)
        .filter_by(token_hash=hash_token(token))
        .first()
    )
    if row is None:
        return None
    now = datetime.utcnow()
    if row.revoked_at is not None:
        _revoke_refresh_family(db, row.family_id, now)
        db.commit()
        return None
    if row.expires_at < now:
        return None
    row.revoked_at = now
    db.flush()
    return row.profile, new_refresh_token(row.profile, db, family_id=row.family_id)


def revoke_refresh_token(db: Session, token: str) -> None:
    """Sign out one device: revoke its whole refresh family. Commits."""
    if not token:
        return
    row = (
        db.query(models.RefreshToken)
        .filter_by(token_hash=hash_token(token))
        .first()
    )
    if row is not None:
        _revoke_refresh_family(db, row.family_id, datetime.utcnow())
        db.commit()
