# Token phase 2: short access token + rotating refresh token

Status: **cookie transport built and enabled in render.yaml** (this PR).
Access token stays 30 days for this rollout step; shorten only after
watching refresh 401s live (step 7 below).

## Today (phase 1)

- Sign-in (Google, email verify/login/reset) returns a `LoginToken`:
  a random token, SHA-256 stored, accepted for 30 days from creation,
  sent as `X-Profile-Token`, kept in `localStorage`.
- An anonymous profile's own token (`Profile.access_token_hash`) has no
  expiry at all.
- Risk: a token copied out of localStorage (XSS, shared computer) works
  until it expires or that device signs out. The CSP (step 31) is the
  main XSS defence today.

## Built in this change (behind the flag, default off)

- `refresh_tokens` table + migration `0011`: hashed token, `family_id`
  (one family per sign-in/device), `expires_at` (`REFRESH_TOKEN_DAYS`,
  default 90), `revoked_at`.
- `app/security.py`: `new_refresh_token`, `rotate_refresh_token`
  (old token revoked, new one issued in the same family; presenting an
  already-rotated token revokes the whole family, the standard reuse
  signal), `revoke_refresh_token`.
- `POST /auth/refresh` and `POST /auth/refresh/logout`: 404 while the
  flag is off; with it on, refresh returns a fresh access token plus
  the rotated refresh token. Both sit under the expensive rate limit.
- Sign-in responses gain `refresh_token` (null while the flag is off).
- Daily cleanup deletes expired refresh tokens; revoked ones are kept
  until expiry so reuse stays detectable.
- Tests: rotation, reuse revokes family, expiry, logout, flag off,
  issuance only when enabled (`backend/tests/test_health_and_refresh.py`).

## Deferred (why, and what finishing takes)

The remaining work changes how the browser holds credentials, and the
site and API are on different sites (Pages/Workers -> onrender.com).
That needs live browser verification, which this change did not have:

1. **httpOnly cookie transport.** Refresh token only in a
   `Secure; HttpOnly; SameSite=None; Path=/auth` cookie (cross-site
   requires SameSite=None), never in JSON/localStorage. Frontend fetch
   needs `credentials: "include"` on auth calls; CORS already allows
   credentials for the listed origins. Decide the cookie domain story
   if a custom domain replaces onrender.com/pages.dev (then
   SameSite=Lax on one registrable domain is preferable).
2. **CSRF defence** for cookie-authenticated `/auth/refresh` and
   logout: check `Origin` against CORS origins and/or require a custom
   header. The access token stays a header, so normal API calls are
   not cookie-authenticated and keep today's CSRF posture.
3. **Shorten the access token** (e.g. 15-60 minutes) once refresh
   works, with the frontend refreshing once on a 401 and retrying.
   Until then a refresh token adds convenience, not much security.
4. **Anonymous profiles:** expire or rotate `access_token_hash`, or
   convert anonymous profiles to the same token pair. Otherwise the
   longest-lived credential stays the anonymous one.
5. **Concurrent-refresh grace:** two tabs refreshing at once must not
   look like reuse and revoke the family. Add a short grace window or
   row locking, with a test.
6. **Privacy policy:** a cookie is new stored data; name it in
   `LegalPage.jsx` before enabling (see monitoring.md for the same
   rule with Sentry).
7. **Rollout:** enable on staging, sign in on phone + laptop, sign out
   one device, let an access token expire, reuse an old refresh token
   and watch the family die. Then enable in production and watch
   Sentry/logs for refresh 401 spikes before shortening access tokens.
