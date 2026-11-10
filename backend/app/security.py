"""
Access checks.

- Admin: endpoints that change everyone's data (or show server internals)
  need the `X-Admin-Key` header to equal the ADMIN_KEY env var. With no
  ADMIN_KEY configured, they are switched off entirely.
- Profile owner: creating a profile returns a random token once. Requests
  about that profile must send it as the `X-Profile-Token` header. Only a
  SHA-256 hash of the token is stored, so a database leak doesn't reveal it.
"""
import hashlib
import secrets

from fastapi import Depends, Header, HTTPException
from sqlalchemy.orm import Session

from app import models
from app.config import ADMIN_KEY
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
    if not profile.access_token_hash or not secrets.compare_digest(
        hash_token(x_profile_token or ""), profile.access_token_hash
    ):
        raise HTTPException(status_code=403, detail="This profile belongs to another browser")
    return profile


def require_profile_owner(
    profile_id: int,
    x_profile_token: str = Header(default=""),
    db: Session = Depends(get_db),
) -> models.Profile:
    """Dependency for routes with {profile_id} in the path."""
    return get_owned_profile(profile_id, x_profile_token, db)
