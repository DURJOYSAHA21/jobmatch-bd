"""
Sign in with Google, so a profile isn't tied to one browser's localStorage.

Anonymous profiles still work exactly as before. Signing in either:
- opens the profile already linked to that Google account (any device),
- links the profile this browser already has (so nothing is lost), or
- creates a new, empty profile for the account.
Each sign-in returns a fresh token for that browser (see models.LoginToken).
"""
from datetime import datetime

from fastapi import APIRouter, Depends, Header, HTTPException, Request, Response
from sqlalchemy.orm import Session

from app import models, schemas
from app.accounts import normalize_email, release_unverified_claim
from app.config import GOOGLE_CLIENT_ID, REFRESH_TOKEN_ENABLED
from app.database import get_db
from app.google_auth import GoogleAuthError, verify_google_credential
from app.refresh_cookie import COOKIE_NAME, clear_refresh_cookie, require_refresh_csrf, set_refresh_cookie
from app.security import (
    hash_token,
    new_login_token,
    new_refresh_token,
    revoke_refresh_token,
    rotate_refresh_token,
    token_opens_profile,
)

router = APIRouter(prefix="/auth", tags=["auth"])


@router.post("/google", response_model=schemas.GoogleLoginOut)
def google_login(
    payload: schemas.GoogleLoginIn,
    response: Response,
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
        # Google has verified this address: it opens the confirmed account
        # that uses it. An unconfirmed sign-up with it is someone's claim,
        # maybe not the owner's: release it, never adopt it.
        release_unverified_claim(db, account_email)
        profile = db.query(models.Profile).filter_by(account_email=account_email).first()
        if profile is not None:
            profile.google_sub = sub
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
    refresh_plain = new_refresh_token(profile, db) if REFRESH_TOKEN_ENABLED else None
    db.commit()
    db.refresh(profile)

    if refresh_plain:
        set_refresh_cookie(response, refresh_plain)
    return schemas.GoogleLoginOut(
        **schemas.ProfileOut.model_validate(profile).model_dump(),
        access_token=token,
        is_new=is_new,
        refresh_token=None,
    )


@router.post("/logout")
def logout(request: Request, response: Response,
           x_profile_token: str = Header(default=""), db: Session = Depends(get_db)):
    """Revoke this browser's sign-in + refresh family. Other devices stay."""
    if x_profile_token:
        db.query(models.LoginToken).filter_by(token_hash=hash_token(x_profile_token)).delete()
        db.commit()
    revoke_refresh_token(db, request.cookies.get(COOKIE_NAME, ""))
    clear_refresh_cookie(response)
    return {"status": "signed_out"}


@router.post("/refresh", response_model=schemas.RefreshOut)
def refresh(request: Request, response: Response,
            payload: schemas.RefreshIn | None = None, db: Session = Depends(get_db)):
    """
    Phase-2 foundation (docs/operations/token-phase2.md): rotate a
    refresh token and return a fresh access token. 404 while
    REFRESH_TOKEN_ENABLED is off, so today's sign-in is unchanged.
    """
    if not REFRESH_TOKEN_ENABLED:
        raise HTTPException(status_code=404, detail="Not found")
    require_refresh_csrf(request)
    plain = request.cookies.get(COOKIE_NAME) or (payload.refresh_token if payload else "")
    rotated = rotate_refresh_token(db, plain)
    if rotated is None:
        raise HTTPException(status_code=401, detail="Invalid or expired refresh token")
    profile, refresh_plain = rotated
    access_plain = new_login_token(profile, db)
    db.commit()
    set_refresh_cookie(response, refresh_plain)
    return schemas.RefreshOut(
        profile_id=profile.id, access_token=access_plain, refresh_token=None
    )


@router.post("/refresh/logout")
def refresh_logout(request: Request, response: Response,
                   payload: schemas.RefreshIn | None = None, db: Session = Depends(get_db)):
    """Revoke this device's refresh family. 404 while the flag is off."""
    if not REFRESH_TOKEN_ENABLED:
        raise HTTPException(status_code=404, detail="Not found")
    require_refresh_csrf(request)
    revoke_refresh_token(db, request.cookies.get(COOKIE_NAME) or (payload.refresh_token if payload else ""))
    clear_refresh_cookie(response)
    return {"status": "signed_out"}
