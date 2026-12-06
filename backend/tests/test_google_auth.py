"""
Sign in with Google: a profile follows the Google account to any device.

Google itself is never called: `verify_google_credential` is replaced by a
fake that accepts "good:<sub>:<email>" and rejects everything else.
"""
import pytest

from app import google_auth
from app.routers import auth as auth_router
from conftest import make_anonymous_profile, make_profile, models


def fake_verify(credential: str) -> dict:
    if not credential.startswith("good:"):
        raise google_auth.GoogleAuthError("Invalid Google sign-in. Please try again.")
    _, sub, email = credential.split(":", 2)
    return {"sub": sub, "email": email, "email_verified": True, "name": "Gina Google"}


@pytest.fixture(autouse=True)
def google_enabled(monkeypatch):
    monkeypatch.setattr(auth_router, "GOOGLE_CLIENT_ID", "test-client.apps.googleusercontent.com")
    monkeypatch.setattr(auth_router, "verify_google_credential", fake_verify)


def sign_in(client, sub="111", email="gina@gmail.com", headers=None, **body):
    return client.post(
        "/auth/google", json={"credential": f"good:{sub}:{email}", **body}, headers=headers or {}
    )


def token(data):
    return {"X-Profile-Token": data["access_token"]}


def test_first_sign_in_creates_an_empty_profile(client):
    res = sign_in(client)
    assert res.status_code == 200
    data = res.json()
    assert data["is_new"] is True
    assert data["name"] == "Gina Google"
    assert data["google_email"] == "gina@gmail.com"
    # Signing in must not subscribe anyone to alert emails.
    assert data["email"] == ""
    assert "google_sub" not in data
    assert client.get(f"/profile/{data['id']}", headers=token(data)).status_code == 200


def test_second_device_gets_the_same_profile(client):
    laptop = sign_in(client).json()
    client.put(f"/profile/{laptop['id']}", json={"name": "Gina", "skills": "Python"}, headers=token(laptop))

    phone = sign_in(client).json()
    assert phone["id"] == laptop["id"]
    assert phone["is_new"] is False
    assert phone["skills"] == "Python"
    assert phone["access_token"] != laptop["access_token"]
    # Both devices stay signed in.
    for device in (laptop, phone):
        assert client.get(f"/profile/{device['id']}", headers=token(device)).status_code == 200


def test_sign_out_only_signs_out_that_device(client):
    laptop = sign_in(client).json()
    phone = sign_in(client).json()
    assert client.post("/auth/logout", headers=token(laptop)).status_code == 200
    assert client.get(f"/profile/{laptop['id']}", headers=token(laptop)).status_code == 403
    assert client.get(f"/profile/{phone['id']}", headers=token(phone)).status_code == 200


def test_sign_in_keeps_this_browsers_existing_profile(seeded_client):
    anon = make_anonymous_profile(name="Anon", skills="Python, SQL")
    data = sign_in(seeded_client, headers=token(anon), profile_id=anon["id"]).json()
    assert data["id"] == anon["id"]
    assert data["is_new"] is False
    assert data["skills"] == "Python, SQL"
    assert data["name"] == "Anon"  # Google's name doesn't overwrite theirs
    # The browser-only token is retired: Google sign-in is the way in now.
    assert seeded_client.get(f"/profile/{anon['id']}", headers=token(anon)).status_code == 403
    assert seeded_client.get(f"/profile/{anon['id']}", headers=token(data)).status_code == 200


def test_cannot_link_someone_elses_profile(seeded_client):
    victim = make_profile(seeded_client, name="Victim")
    attacker = make_profile(seeded_client, name="Attacker")
    data = sign_in(seeded_client, headers=token(attacker), profile_id=victim["id"]).json()
    assert data["id"] != victim["id"]
    assert data["is_new"] is True
    assert seeded_client.get(f"/profile/{victim['id']}", headers=token(data)).status_code == 403
    # The victim's own browser still works.
    assert seeded_client.get(f"/profile/{victim['id']}", headers=token(victim)).status_code == 200


def test_stale_profile_id_just_creates_a_new_profile(client):
    res = sign_in(client, profile_id=9999, headers={"X-Profile-Token": "whatever"})
    assert res.status_code == 200
    assert res.json()["is_new"] is True


def test_cannot_link_a_profile_owned_by_another_google_account(client):
    gina = sign_in(client, sub="111").json()
    res = sign_in(client, sub="222", email="other@gmail.com", headers=token(gina), profile_id=gina["id"])
    assert res.status_code == 409
    # The other account must not have been attached to Gina's profile.
    assert sign_in(client, sub="111").json()["id"] == gina["id"]


def test_google_fields_cannot_be_changed_with_put(client, db):
    gina = sign_in(client).json()
    client.put(
        f"/profile/{gina['id']}",
        json={"google_email": "evil@x.com", "google_sub": "999"},
        headers=token(gina),
    )
    profile = db.get(models.Profile, gina["id"])
    assert profile.google_sub == "111"
    assert profile.google_email == "gina@gmail.com"


@pytest.mark.parametrize("credential", ["", "garbage", "bad:111:x@y.com"])
def test_invalid_credentials_are_refused(client, credential):
    res = client.post("/auth/google", json={"credential": credential})
    assert res.status_code == 401
    assert client.get("/jobs/count").status_code == 200


def test_missing_credential_is_a_validation_error(client):
    assert client.post("/auth/google", json={}).status_code == 422


def test_sign_in_is_off_without_a_client_id(client, monkeypatch):
    monkeypatch.setattr(auth_router, "GOOGLE_CLIENT_ID", "")
    assert sign_in(client).status_code == 503


def test_logout_with_unknown_or_missing_token_is_harmless(client):
    assert client.post("/auth/logout").status_code == 200
    assert client.post("/auth/logout", headers={"X-Profile-Token": "nope"}).status_code == 200


# ── The real verifier, with Google's library faked ──

def test_verifier_checks_our_client_id_and_verified_email(monkeypatch):
    seen = {}

    def fake_verify_oauth2_token(credential, transport, audience, **kwargs):
        seen["audience"] = audience
        return {"sub": "1", "email": "a@b.c", "email_verified": credential == "verified"}

    monkeypatch.setattr(google_auth, "GOOGLE_CLIENT_ID", "ours.apps.googleusercontent.com")
    monkeypatch.setattr(google_auth.id_token, "verify_oauth2_token", fake_verify_oauth2_token)

    assert google_auth.verify_google_credential("verified")["sub"] == "1"
    assert seen["audience"] == "ours.apps.googleusercontent.com"
    with pytest.raises(google_auth.GoogleAuthError, match="not verified"):
        google_auth.verify_google_credential("unverified")


def test_verifier_turns_library_errors_into_auth_errors(monkeypatch):
    def boom(*args, **kwargs):
        raise ValueError("Token expired")

    monkeypatch.setattr(google_auth, "GOOGLE_CLIENT_ID", "ours.apps.googleusercontent.com")
    monkeypatch.setattr(google_auth.id_token, "verify_oauth2_token", boom)
    with pytest.raises(google_auth.GoogleAuthError, match="Invalid Google sign-in"):
        google_auth.verify_google_credential("x")


def test_verifier_refuses_when_not_configured(monkeypatch):
    monkeypatch.setattr(google_auth, "GOOGLE_CLIENT_ID", "")
    with pytest.raises(google_auth.GoogleAuthError):
        google_auth.verify_google_credential("x")


# ---------- Google and email/password accounts ----------

from test_accounts import PASSWORD, inbox, link_token, login, signup, verified_account  # noqa: E402,F401


def test_google_with_a_verified_accounts_email_opens_that_account(client, inbox):
    account = verified_account(client, inbox, email="gina@gmail.com")
    data = sign_in(client, email="Gina@Gmail.com").json()
    assert data["id"] == account["id"] and data["is_new"] is False
    assert login(client, email="gina@gmail.com").status_code == 200  # password still works


def test_google_releases_an_unconfirmed_signup_of_its_email(client, inbox):
    # Someone signed up with Gina's address but could never confirm it.
    assert signup(client, email="gina@gmail.com").status_code == 201
    data = sign_in(client, email="gina@gmail.com").json()
    assert data["account_email"] == "gina@gmail.com" and data["is_new"] is True
    assert login(client, email="gina@gmail.com").status_code == 401  # their password opens nothing


def test_google_never_adopts_a_squatted_anonymous_profile(seeded_client, inbox, db):
    attacker = make_anonymous_profile(name="Attacker", skills="Rust")
    signup(seeded_client, email="gina@gmail.com", profile_id=attacker["id"], headers=token(attacker))
    victim = sign_in(seeded_client, email="gina@gmail.com").json()
    assert victim["id"] != attacker["id"] and victim["skills"] == ""
    # The attacker's browser token still opens only their own profile, not Gina's.
    assert seeded_client.get(f"/profile/{victim['id']}", headers=token(attacker)).status_code == 403
    db.expire_all()
    assert db.get(models.Profile, attacker["id"]).account_email is None


def test_new_google_profile_gets_the_account_email(client, inbox):
    data = sign_in(client, email="New@Gmail.com").json()
    assert data["account_email"] == "new@gmail.com" and data["is_anonymous"] is False
    # Sign-up with the same email now says it's taken.
    assert signup(client, email="new@gmail.com").status_code == 409
