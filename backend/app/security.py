"""
Access checks.

- Admin: endpoints that change everyone's data (or show server internals)
  need the `X-Admin-Key` header to equal the ADMIN_KEY env var. With no
  ADMIN_KEY configured, they are switched off entirely.
- Profile owner: see `require_profile_owner` (step 3 in CHANGES.md).
"""
import secrets

from fastapi import Header, HTTPException

from app.config import ADMIN_KEY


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
