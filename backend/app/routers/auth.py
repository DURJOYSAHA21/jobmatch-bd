"""
Sign in with Google, so a profile isn't tied to one browser's localStorage.

Anonymous profiles still work exactly as before. Signing in either:
- opens the profile already linked to that Google account (any device),
- links the profile this browser already has (so nothing is lost), or
- creates a new, empty profile for the account.
Each sign-in returns a fresh token for that browser (see models.LoginToken).
"""
from datetime import datetime

from fastapi import APIRouter, Depends, Header, HTTPException
from sqlalchemy.orm import Session

from app import models, schemas
from app.accounts import normalize_email
from app.config import GOOGLE_CLIENT_ID
from app.database import get_db
from app.google_auth import GoogleAuthError, verify_google_credential
from app.security import hash_token, new_login_token, token_opens_profile

router = APIRouter(prefix="/auth", tags=["auth"])


@router.post("/google", response_model=schemas.GoogleLoginOut)
def google_login(
    payload: schemas.GoogleLoginIn,
    x_profile_token: str = Header(default=""),
    db: Session = Depends(get_db),
):
    if not GOOGLE_CLIENT_ID:
        raise HTTPException(status_code=503, detail="Google sign-in is not configured")
    try:
        claims = verify_google_credential(payload.credential)
    except GoogleAuthError as exc:
        raise HTTPException(status_code=401, detail=str(exc)) from exc

    sub = str(claims["sub"])
    google_email = (claims.get("email") or "")[:255]
    account_email = normalize_email(google_email)
    is_new = False

    profile = db.query(models.Profile).filter_by(google_sub=sub).first()
    if profile is None and account_email:
        # Google has verified this address: it opens the account that uses it.
        profile = db.query(models.Profile).filter_by(account_email=account_email).first()
        if profile is not None:
            profile.google_sub = sub
            if profile.email_verified_at is None:
                # Whoever signed up with this address never proved it. Drop
                # their password so it can't open the owner's account.
                profile.password_hash = None
    if profile is None and payload.profile_id is not None:
        # Keep this browser's existing profile, but only if the token proves
        # it's theirs. A stale or foreign id just falls through to a new profile.
        current = db.get(models.Profile, payload.profile_id)
        if current is not None and token_opens_profile(current, x_profile_token, db):
            if current.google_sub and current.google_sub != sub:
                raise HTTPException(
                    status_code=409,
                    detail="This profile is already linked to a different Google account",
                )
            profile = current
            profile.google_sub = sub
            # From now on the Google sign-in is the way in: retire the
            # browser-only token so signing out really signs out.
            profile.access_token_hash = None
    if profile is None:
        profile = models.Profile(google_sub=sub, name=(claims.get("name") or "")[:200])
        db.add(profile)
        is_new = True

    profile.google_email = google_email
    if not profile.account_email and account_email:
        taken = db.query(models.Profile.id).filter_by(account_email=account_email).first()
        if not taken:
            profile.account_email = account_email
    if profile.account_email == account_email:
        profile.email_verified_at = profile.email_verified_at or datetime.utcnow()
    if not profile.name:
        profile.name = (claims.get("name") or "")[:200]
    db.flush()  # assigns profile.id for a new profile
    token = new_login_token(profile, db)
    db.commit()
    db.refresh(profile)

    return schemas.GoogleLoginOut(
        **schemas.ProfileOut.model_validate(profile).model_dump(),
        access_token=token,
        is_new=is_new,
    )


@router.post("/logout")
def logout(x_profile_token: str = Header(default=""), db: Session = Depends(get_db)):
    """Revoke this browser's Google sign-in token. Other devices stay signed in."""
    if x_profile_token:
        db.query(models.LoginToken).filter_by(token_hash=hash_token(x_profile_token)).delete()
        db.commit()
    return {"status": "signed_out"}
