"""Health probes (/healthz, /readyz) and the refresh-token foundation.

Refresh tokens are phase 2 (docs/operations/token-phase2.md): the table,
rotation and endpoints exist, but REFRESH_TOKEN_ENABLED is off by default
and the frontend does not use them yet, so current sign-in is unchanged.
"""
from datetime import datetime, timedelta

import pytest

from app import main as main_module
from app import models, security
from app.passwords import hash_password
from app.routers import account as account_router
from app.routers import auth as auth_router
from conftest import make_profile


# ---------- health ----------

def test_healthz_is_cheap_and_leaks_no_config(client):
    res = client.get("/healthz")
    assert res.status_code == 200
    assert res.json() == {"status": "ok"}
    # The old root check keeps working for anything still pointing at it.
    assert client.get("/").status_code == 200


def test_readyz_checks_the_database_and_old_path_still_works(client):
    for path in ("/readyz", "/health/ready"):
        res = client.get(path)
        assert res.status_code == 200, path
        assert res.json() == {"status": "ok", "database": "ok"}


def test_readyz_is_503_when_the_database_is_down_but_healthz_stays_up(client, monkeypatch):
    def boom():
        raise RuntimeError("database unreachable")

    monkeypatch.setattr(main_module, "SessionLocal", boom)
    res = client.get("/readyz")
    assert res.status_code == 503
    assert res.json()["database"] == "unreachable"
    # Liveness must not flap with the database: Render restarts on /healthz.
    assert client.get("/healthz").status_code == 200


# ---------- refresh-token foundation ----------

@pytest.fixture()
def refresh_on(monkeypatch):
    monkeypatch.setattr(auth_router, "REFRESH_TOKEN_ENABLED", True)
    monkeypatch.setattr(account_router, "REFRESH_TOKEN_ENABLED", True)


def profile_with_refresh(client, db):
    data = make_profile(client)
    profile = db.get(models.Profile, data["id"])
    plain = security.new_refresh_token(profile, db)
    db.commit()
    return data, plain


def test_refresh_endpoints_are_off_by_default(client):
    assert client.post("/auth/refresh", headers={"X-Refresh-Request":"1"}, json={"refresh_token": "x"}).status_code == 404
    assert client.post("/auth/refresh/logout", headers={"X-Refresh-Request":"1"}, json={"refresh_token": "x"}).status_code == 404


def test_refresh_rotates_and_the_new_access_token_opens_the_profile(client, db, refresh_on):
    data, plain = profile_with_refresh(client, db)
    res = client.post("/auth/refresh", headers={"X-Refresh-Request":"1"}, json={"refresh_token": plain})
    assert res.status_code == 200, res.text
    out = res.json()
    assert out["profile_id"] == data["id"]
    assert out["refresh_token"] is None  # cookie-only, never in JSON
    cookie = res.headers["set-cookie"]
    assert "jobmatch_refresh=" in cookie and plain not in cookie  # rotated
    for attr in ("HttpOnly", "Secure", "SameSite=none", "Path=/auth"):
        assert attr in cookie, cookie
    opened = client.get(
        f"/profile/{data['id']}", headers={"X-Profile-Token": out["access_token"]}
    )
    assert opened.status_code == 200


def test_reusing_a_rotated_refresh_token_revokes_the_whole_family(client, db, refresh_on):
    _, plain = profile_with_refresh(client, db)
    res = client.post("/auth/refresh", headers={"X-Refresh-Request":"1"}, json={"refresh_token": plain})
    assert res.status_code == 200
    rotated_cookie = res.headers["set-cookie"].split(";")[0].split("=",1)[1]
    assert rotated_cookie and rotated_cookie != plain
    # The old token showing up again means it was copied: kill the family.
    client.cookies.clear()
    assert client.post("/auth/refresh", headers={"X-Refresh-Request":"1"}, json={"refresh_token": plain}).status_code == 401
    assert (
        client.post("/auth/refresh", headers={"X-Refresh-Request":"1"}, json={"refresh_token": rotated_cookie}).status_code
        == 401
    )


def test_expired_and_unknown_refresh_tokens_are_refused(client, db, refresh_on):
    _, plain = profile_with_refresh(client, db)
    db.query(models.RefreshToken).update(
        {"expires_at": datetime.utcnow() - timedelta(seconds=1)}
    )
    db.commit()
    assert client.post("/auth/refresh", headers={"X-Refresh-Request":"1"}, json={"refresh_token": plain}).status_code == 401
    assert client.post("/auth/refresh", headers={"X-Refresh-Request":"1"}, json={"refresh_token": "nope"}).status_code == 401
    assert client.post("/auth/refresh", headers={"X-Refresh-Request":"1"}, json={"refresh_token": ""}).status_code == 401


def test_refresh_logout_revokes_the_family(client, db, refresh_on):
    _, plain = profile_with_refresh(client, db)
    assert client.post("/auth/refresh/logout", headers={"X-Refresh-Request":"1"}, json={"refresh_token": plain}).status_code == 200
    assert client.post("/auth/refresh", headers={"X-Refresh-Request":"1"}, json={"refresh_token": plain}).status_code == 401
    # Logging out twice (or with a made-up token) is not an error.
    assert client.post("/auth/refresh/logout", headers={"X-Refresh-Request":"1"}, json={"refresh_token": plain}).status_code == 200


def test_login_issues_a_refresh_token_only_when_enabled(client, db, monkeypatch):
    data = make_profile(client)
    profile = db.get(models.Profile, data["id"])
    profile.password_hash = hash_password("a-long-password-1")
    db.commit()
    body = {"email": data["account_email"], "password": "a-long-password-1"}

    off = client.post("/auth/login", json=body)
    assert off.status_code == 200, off.text
    assert off.json()["refresh_token"] is None  # today's behaviour, unchanged

    monkeypatch.setattr(account_router, "REFRESH_TOKEN_ENABLED", True)
    monkeypatch.setattr(auth_router, "REFRESH_TOKEN_ENABLED", True)
    on = client.post("/auth/login", json=body)
    assert on.status_code == 200, on.text
    assert on.json()["refresh_token"] is None  # cookie-only
    cookie = on.headers["set-cookie"].split(";")[0]
    assert cookie.startswith("jobmatch_refresh=")
    # Browser flow: cookie + CSRF header, empty body. Send the Cookie
    # header manually: the test client will not resend a Secure cookie
    # over http://testserver.
    assert client.post("/auth/refresh", headers={"X-Refresh-Request":"1", "Cookie": cookie}, json={}).status_code == 200


def test_refresh_cookie_csrf_guard(client, db, refresh_on):
    _, plain = profile_with_refresh(client, db)
    cookie = f"jobmatch_refresh={plain}"
    # No custom header (cross-site form) and bad origin are refused.
    assert client.post("/auth/refresh", headers={"Cookie": cookie}, json={}).status_code == 403
    assert client.post("/auth/refresh", headers={
        "X-Refresh-Request": "1", "Cookie": cookie,
        "Origin": "https://evil.example"}, json={}).status_code == 403
    assert client.post("/auth/refresh", headers={
        "X-Refresh-Request": "1", "Cookie": cookie,
        "Origin": "https://jobmatch-bd.pages.dev"}, json={}).status_code == 200
