"""
Checks a "Sign in with Google" ID token.

The frontend gets the token from Google Identity Services and sends it to
POST /auth/google. google-auth checks Google's signature, the expiry, the
issuer, and that the token was made for *our* client ID (the audience), so a
token another site obtained can't be replayed here.
"""
from google.auth.transport import requests as google_requests
from google.oauth2 import id_token

from app.config import GOOGLE_CLIENT_ID

# Reused between calls: keeps the HTTPS connection to Google's key endpoint.
_transport = google_requests.Request()


class GoogleAuthError(Exception):
    pass


def verify_google_credential(credential: str) -> dict:
    """Return the token's claims (sub, email, name, …) or raise GoogleAuthError."""
    if not GOOGLE_CLIENT_ID:
        raise GoogleAuthError("Google sign-in is not configured on this server")
    try:
        claims = id_token.verify_oauth2_token(
            credential, _transport, GOOGLE_CLIENT_ID, clock_skew_in_seconds=10
        )
    except Exception as exc:  # malformed, expired, wrong audience, bad signature…
        raise GoogleAuthError("Invalid Google sign-in. Please try again.") from exc
    if not claims.get("sub"):
        raise GoogleAuthError("Google did not return an account id")
    if not claims.get("email_verified"):
        raise GoogleAuthError("Your Google email address is not verified")
    return claims
