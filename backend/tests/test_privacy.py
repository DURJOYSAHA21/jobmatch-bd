"""
A profile (name, email, CV skills) belongs to the browser that created it.

Profile ids are 1, 2, 3..., so without a secret anyone could read every
profile by counting. Creating a profile returns an `access_token`; every
profile-scoped request must send it back in the `X-Profile-Token` header.
"""
import pytest

from conftest import make_profile


def auth(profile):
    return {"X-Profile-Token": profile["access_token"]}


@pytest.fixture()
def alice(seeded_client):
    return make_profile(seeded_client, name="Alice", email="alice@example.com")


@pytest.fixture()
def bob(seeded_client):
    return make_profile(seeded_client, name="Bob")


def test_create_returns_a_long_random_token(seeded_client, alice, bob):
    assert len(alice["access_token"]) >= 40
    assert alice["access_token"] != bob["access_token"]


def test_owner_can_use_their_profile(seeded_client, alice):
    pid = alice["id"]
    assert seeded_client.get(f"/profile/{pid}", headers=auth(alice)).json()["email"] == "alice@example.com"
    assert seeded_client.get(f"/match/{pid}", headers=auth(alice)).status_code == 200
    assert seeded_client.get(f"/shortlist/{pid}", headers=auth(alice)).status_code == 200
    body = {"profile_id": pid, "job_id": 1, "status": "saved"}
    assert seeded_client.post("/shortlist", json=body, headers=auth(alice)).status_code == 200


def test_token_is_not_shown_again_after_creation(seeded_client, alice):
    data = seeded_client.get(f"/profile/{alice['id']}", headers=auth(alice)).json()
    assert "access_token" not in data


@pytest.mark.parametrize("headers", [{}, {"X-Profile-Token": ""}, {"X-Profile-Token": "guess"}])
def test_others_cannot_read_a_profile(seeded_client, alice, headers):
    res = seeded_client.get(f"/profile/{alice['id']}", headers=headers)
    assert res.status_code == 403
    assert "alice@example.com" not in res.text


def test_one_users_token_does_not_open_another_profile(seeded_client, alice, bob):
    assert seeded_client.get(f"/profile/{alice['id']}", headers=auth(bob)).status_code == 403


def test_others_cannot_edit_a_profile(seeded_client, alice, bob):
    res = seeded_client.put(f"/profile/{alice['id']}", json={"name": "hacked"}, headers=auth(bob))
    assert res.status_code == 403
    assert seeded_client.get(f"/profile/{alice['id']}", headers=auth(alice)).json()["name"] == "Alice"


def test_others_cannot_see_matches_or_shortlist(seeded_client, alice, bob):
    assert seeded_client.get(f"/match/{alice['id']}", headers=auth(bob)).status_code == 403
    assert seeded_client.get(f"/shortlist/{alice['id']}", headers=auth(bob)).status_code == 403


def test_others_cannot_change_a_shortlist(seeded_client, alice, bob):
    body = {"profile_id": alice["id"], "job_id": 1, "status": "not_interested"}
    assert seeded_client.post("/shortlist", json=body, headers=auth(bob)).status_code == 403
    assert seeded_client.get(f"/shortlist/{alice['id']}", headers=auth(alice)).json() == []


def test_others_cannot_upload_a_cv_to_a_profile(seeded_client, alice, bob):
    files = {"file": ("cv.pdf", b"%PDF-1.4", "application/pdf")}
    assert seeded_client.post(f"/profile/{alice['id']}/cv", files=files, headers=auth(bob)).status_code == 403


def test_unknown_profile_is_404(seeded_client, alice):
    assert seeded_client.get("/profile/99999", headers=auth(alice)).status_code == 404


def test_profile_created_before_tokens_existed_is_locked(seeded_client, db):
    """Old profiles have no token, so nobody can open them by id any more."""
    from app import models
    old = models.Profile(name="Old user", email="old@example.com")
    db.add(old)
    db.commit()
    for headers in ({}, {"X-Profile-Token": ""}, {"X-Profile-Token": "None"}):
        assert seeded_client.get(f"/profile/{old.id}", headers=headers).status_code == 403


def test_non_ascii_token_is_refused_not_a_crash(seeded_client, alice):
    res = seeded_client.get(f"/profile/{alice['id']}", headers={"X-Profile-Token": bytes([0xE9])})
    assert res.status_code == 403
