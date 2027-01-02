"""httpOnly refresh-cookie transport + CSRF guard (token phase 2).

Site (pages.dev/workers.dev) and API (onrender.com) are cross-site, so
the cookie needs SameSite=None; Secure. It is Path=/auth only, never
readable from JS, and the refresh token is never returned in JSON.
Cookie-authenticated endpoints also require a custom header (a simple
cross-site form cannot set one) and, when Origin is present, an origin
already allowed by CORS.
"""
import re

from fastapi import HTTPException, Request, Response

from app.config import CORS_ORIGINS, CORS_ORIGIN_REGEX, REFRESH_TOKEN_DAYS

COOKIE_NAME = "jobmatch_refresh"
CSRF_HEADER = "x-refresh-request"


def set_refresh_cookie(response: Response, plain: str) -> None:
    response.set_cookie(
        COOKIE_NAME, plain, max_age=REFRESH_TOKEN_DAYS * 86400,
        path="/auth", httponly=True, secure=True, samesite="none",
    )


def clear_refresh_cookie(response: Response) -> None:
    response.delete_cookie(COOKIE_NAME, path="/auth", httponly=True,
                           secure=True, samesite="none")


def require_refresh_csrf(request: Request) -> None:
    if request.headers.get(CSRF_HEADER) != "1":
        raise HTTPException(status_code=403, detail="Missing refresh header")
    origin = request.headers.get("origin")
    if origin and origin not in CORS_ORIGINS and not (
        CORS_ORIGIN_REGEX and re.match(CORS_ORIGIN_REGEX, origin)
    ):
        raise HTTPException(status_code=403, detail="Origin not allowed")
