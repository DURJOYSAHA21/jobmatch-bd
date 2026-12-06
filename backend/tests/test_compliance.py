"""
The product only uses job sources whose terms allow it (design doc §6):
no scrapers, no faked browser User-Agent.
"""
from pathlib import Path

from app import config
from app.fetchers import manager
from conftest import ADMIN_HEADERS

FETCHERS = Path(manager.__file__).parent


def test_scraper_modules_are_gone():
    assert not (FETCHERS / "linkedin.py").exists()
    assert not (FETCHERS / "bdjobs.py").exists()


def test_only_licensed_sources():
    assert manager.VALID_SOURCES == {"jsearch", "himalayas", "remoteok", "boards", "feeds"}


def test_fetch_rejects_scraper_sources(client):
    for source in ("linkedin", "bdjobs"):
        r = client.post(f"/jobs/fetch?source={source}", headers=ADMIN_HEADERS)
        assert r.status_code == 400


def test_user_agent_is_honest():
    assert config.USER_AGENT.startswith("JobMatchBD/1.0 (+")
    assert "Mozilla" not in config.USER_AGENT


# ── Jobs collected by the old scrapers ──

def _add_scraped_jobs(db, profile_id):
    from app import models

    free = models.Job(title="A", company="X", description="scraped text",
                      source_url="https://bd.linkedin.com/jobs/view/1")
    tracked = models.Job(title="Tracked Role", company="Y", description="scraped text",
                         source_url="https://jobs.bdjobs.com/details.asp?id=2")
    ok = models.Job(title="C", company="Z", description="api text", source="jsearch",
                    source_url="https://example.com/job")
    db.add_all([free, tracked, ok])
    db.flush()
    db.add(models.Shortlist(profile_id=profile_id, job_id=tracked.id, status="applied"))
    db.commit()
    return free.id, tracked.id, ok.id


def test_purge_deletes_unreferenced_and_strips_tracked(client, db):
    from app import models
    from app.compliance import purge_scraped_jobs
    from conftest import make_profile

    free_id, tracked_id, ok_id = _add_scraped_jobs(db, make_profile(client)["id"])

    assert purge_scraped_jobs(db) == {"deleted": 1, "stripped": 1}
    db.expire_all()
    assert db.get(models.Job, free_id) is None
    tracked = db.get(models.Job, tracked_id)
    assert (tracked.description, tracked.source, tracked.embedding) == ("", "legacy", None)
    assert tracked.source_url == "https://jobs.bdjobs.com/details.asp?id=2"
    assert db.get(models.Job, ok_id).description == "api text"
    assert purge_scraped_jobs(db) == {"deleted": 0, "stripped": 0}  # idempotent


def test_legacy_jobs_hidden_from_lists_but_kept_in_tracker(client, db):
    from app.compliance import purge_scraped_jobs
    from conftest import make_profile

    profile = make_profile(client)
    _, tracked_id, _ = _add_scraped_jobs(db, profile["id"])
    purge_scraped_jobs(db)
    auth = {"X-Profile-Token": profile["access_token"]}

    assert tracked_id not in [j["id"] for j in client.get("/jobs").json()]
    matches = client.get(f"/match/{profile['id']}", headers=auth).json()
    assert tracked_id not in [m["job"]["id"] for m in matches]
    tracker = client.get(f"/shortlist/{profile['id']}", headers=auth).json()
    assert [(e["job"]["title"], e["job"]["source_url"]) for e in tracker] == [
        ("Tracked Role", "https://jobs.bdjobs.com/details.asp?id=2")
    ]


def test_new_jobs_record_their_source(seeded_client, db):
    from app import models

    assert {job.source for job in db.query(models.Job).all()} == {"seed"}


def test_purge_keeps_jsearch_jobs_with_linkedin_apply_links(client, db):
    """JSearch aggregates LinkedIn: its apply links are often linkedin.com. Those jobs are licensed."""
    from app import models
    from app.compliance import purge_scraped_jobs

    job = models.Job(title="Dev", company="Acme", description="via JSearch", source="jsearch",
                     source_url="https://www.linkedin.com/jobs/view/123")
    db.add(job)
    db.commit()
    assert purge_scraped_jobs(db) == {"deleted": 0, "stripped": 0}
    db.expire_all()
    assert db.get(models.Job, job.id).description == "via JSearch"


def test_fetch_inserts_a_job_even_if_a_legacy_copy_exists(client, db, monkeypatch):
    """A hidden legacy row must not swallow a fresh, licensed copy of the same job."""
    import asyncio

    from app import models
    from app.fetchers import manager

    db.add(models.Job(title="Dev", company="Acme", description="", source="legacy",
                      source_url="https://bd.linkedin.com/jobs/view/1"))
    db.commit()

    async def fake_jsearch():
        return [{"title": "Dev", "company": "Acme", "description": "Python", "location": "Dhaka",
                 "source_url": "https://example.com/apply", "deadline": None, "source": "jsearch"}]

    monkeypatch.setattr(manager, "fetch_jsearch_jobs", fake_jsearch)
    monkeypatch.setattr(manager, "notify_profiles_of_new_jobs", lambda db, jobs: {"emails_sent": 0})
    result = asyncio.run(manager.fetch_and_store(db, source="jsearch"))
    assert result["new_jobs_added"] == 1
    assert db.query(models.Job).filter_by(source="jsearch").count() == 1
