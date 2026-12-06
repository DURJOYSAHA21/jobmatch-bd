"""Endpoints that change everyone's data must not be open to every visitor."""
import pytest

from app.routers import jobs as jobs_router
from conftest import ADMIN_HEADERS


@pytest.fixture(autouse=True)
def no_real_fetching(monkeypatch):
    """Never call RapidAPI from tests; count fetches instead."""
    calls = []

    async def fake_fetch_and_store(db, source=None):
        calls.append(source)
        return {"status": "no_results", "sources": {}}

    monkeypatch.setattr(jobs_router, "fetch_and_store", fake_fetch_and_store)
    return calls


# ── DELETE /jobs/clear ──

def test_clear_without_admin_key_is_refused(seeded_client):
    res = seeded_client.delete("/jobs/clear")
    assert res.status_code == 403
    assert seeded_client.get("/jobs/count").json()["count"] == 16


def test_clear_with_wrong_admin_key_is_refused(seeded_client):
    res = seeded_client.delete("/jobs/clear", headers={"X-Admin-Key": "guess"})
    assert res.status_code == 403
    assert seeded_client.get("/jobs/count").json()["count"] == 16


def test_non_ascii_admin_key_is_refused_not_a_crash(seeded_client):
    res = seeded_client.delete("/jobs/clear", headers={"X-Admin-Key": bytes([0xE9])})
    assert res.status_code == 403


def test_clear_with_admin_key_works(seeded_client):
    res = seeded_client.delete("/jobs/clear", headers=ADMIN_HEADERS)
    assert res.status_code == 200
    assert seeded_client.get("/jobs/count").json()["count"] == 0


def test_admin_endpoints_are_off_when_no_admin_key_is_configured(seeded_client, monkeypatch):
    monkeypatch.setattr("app.security.ADMIN_KEY", "")
    assert seeded_client.delete("/jobs/clear", headers={"X-Admin-Key": ""}).status_code == 403


# ── GET /match/debug/self-check (shows server tracebacks) ──

def test_self_check_needs_admin_key(client):
    assert client.get("/match/debug/self-check").status_code == 403
    assert client.get("/match/debug/self-check", headers=ADMIN_HEADERS).status_code == 200


# ── POST /jobs/fetch (uses the RapidAPI quota, so admin only) ──

def test_visitors_cannot_fetch(client, no_real_fetching):
    assert client.post("/jobs/fetch").status_code == 403
    assert no_real_fetching == []


def test_admin_can_fetch(client, no_real_fetching):
    assert client.post("/jobs/fetch", headers=ADMIN_HEADERS).status_code == 200
    assert client.post("/jobs/fetch", headers=ADMIN_HEADERS).status_code == 200
    assert len(no_real_fetching) == 2


def test_fetch_rejects_unknown_source(client, no_real_fetching):
    assert client.post("/jobs/fetch?source=facebook", headers=ADMIN_HEADERS).status_code == 400
    assert no_real_fetching == []
