"""Public site info: live numbers for the landing page, operator details for the legal pages, 18+ sign-up."""
from datetime import timedelta

from app import models
from app.deadlines import utcnow
from app.routers import site


def test_stats_counts_only_open_jobs(seeded_client, db):
    site.clear_stats_cache()
    db.add(models.Job(title="Old", company="Gone Ltd", description="x", source="himalayas",
                      created_at=utcnow() - timedelta(days=400), last_seen_at=utcnow() - timedelta(days=400)))
    db.add(models.Job(title="New", company="Fresh Ltd", description="x", source="remoteok", created_at=utcnow()))
    db.commit()
    stats = seeded_client.get("/stats").json()
    open_jobs = seeded_client.get("/jobs/count").json()["count"]
    assert stats["open_jobs"] == open_jobs
    assert stats["added_last_7_days"] >= 1
    assert "remoteok" in stats["sources"] and "himalayas" not in stats["sources"]
    assert "seed" not in stats["sources"]  # sample jobs aren't a source
    assert stats["companies"] >= 2


def test_stats_are_cached_for_ten_minutes(seeded_client, db, monkeypatch):
    site.clear_stats_cache()
    first = seeded_client.get("/stats").json()["open_jobs"]
    db.add(models.Job(title="Later", company="Later Ltd", description="x", source="remoteok", created_at=utcnow()))
    db.commit()
    assert seeded_client.get("/stats").json()["open_jobs"] == first
    monkeypatch.setattr(site, "_now", lambda: site.time.monotonic() + 601)
    assert seeded_client.get("/stats").json()["open_jobs"] == first + 1


def test_about_gives_the_operator_details_from_config(client, monkeypatch):
    monkeypatch.setattr(site, "CONTACT_EMAIL", "owner@example.com")
    about = client.get("/about").json()
    assert about == {"operator": "Durjoy", "contact_email": "owner@example.com",
                     "governing_law": "Bangladesh", "minimum_age": 18}


def test_signup_needs_the_18_or_older_confirmation(client):
    body = {"email": "young@example.com", "password": "a-long-password-1"}
    assert client.post("/auth/signup", json=body).status_code == 422
    assert client.post("/auth/signup", json={**body, "adult": False}).status_code == 422
    assert client.post("/auth/signup", json={**body, "adult": True}).status_code == 201
