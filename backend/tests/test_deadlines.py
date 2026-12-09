"""Jobs whose deadline has passed (or that no fetch has seen for weeks) are hidden."""
import asyncio
from datetime import date, timedelta

import pytest

from app import deadlines
from app.deadlines import find_deadline_in_text, is_expired, parse_date, today_bd, utcnow
from app.fetchers import manager
from conftest import make_profile, models


def auth(profile):
    return {"X-Profile-Token": profile["access_token"]}


def add_job(db, title, **fields):
    job = models.Job(title=title, company="Test Co", description=f"{title} Python Django", location="Dhaka", **fields)
    db.add(job)
    db.commit()
    return job.id


# ── Parsing ──

@pytest.mark.parametrize(
    "text, expected",
    [
        ("2026-11-30", date(2026, 11, 30)),
        ("2026-11-30T23:59:59.000Z", date(2026, 11, 30)),
        ("30 Nov 2026", date(2026, 11, 30)),
        ("30-Nov-2026", date(2026, 11, 30)),
        ("30th November, 2026", date(2026, 11, 30)),
        ("Nov 30, 2026", date(2026, 11, 30)),
        ("Sept. 5, 2026", date(2026, 9, 5)),
        ("30/11/2026", date(2026, 11, 30)),
        ("31 Feb 2026", None),       # not a real day
        ("30 Foo 2026", None),       # not a month
        ("", None),
        (None, None),
        ("ASAP", None),
    ],
)
def test_parse_date(text, expected):
    assert parse_date(text) == expected


@pytest.mark.parametrize(
    "text, expected",
    [
        ("Backend Dev Acme Ltd Dhaka Deadline: 6 Dec 2026", date(2026, 12, 6)),
        ("Apply by Dec 6, 2026 · Dhaka", date(2026, 12, 6)),
        ("Last date to apply - 06/12/2026", date(2026, 12, 6)),
        ("Posted 2026-11-01 · no deadline given", None),  # a date, but not a deadline
    ],
)
def test_find_deadline_in_text(text, expected):
    assert find_deadline_in_text(text) == expected


def test_deadline_day_itself_is_still_open():
    day = date(2026, 11, 25)
    assert not is_expired(day, today=day)
    assert is_expired(day, today=day + timedelta(days=1))
    assert not is_expired(None, today=day)


def test_timestamps_use_bangladesh_date():
    # 2026-11-24 20:00 UTC is already the 25th in Dhaka (UTC+6).
    assert deadlines.date_from_timestamp(1795550400) == date(2026, 11, 25)
    assert deadlines.date_from_timestamp("not a number") is None


# ── Filtering in the API ──

@pytest.fixture()
def mixed_jobs(seeded_client, db):
    today = today_bd()
    ids = {
        "closed": add_job(db, "Closed Job", deadline=today - timedelta(days=1)),
        "last_day": add_job(db, "Last Day Job", deadline=today),
        "open": add_job(db, "Open Job", deadline=today + timedelta(days=7)),
        "stale": add_job(db, "Stale Job", created_at=utcnow() - timedelta(days=200)),
        "seen_again": add_job(
            db, "Seen Again Job",
            created_at=utcnow() - timedelta(days=200), last_seen_at=utcnow(),
        ),
        "old_but_deadline": add_job(
            db, "Old Job With Deadline",
            created_at=utcnow() - timedelta(days=200), deadline=today + timedelta(days=3),
        ),
    }
    return ids


def test_list_hides_closed_jobs(seeded_client, mixed_jobs):
    titles = {j["title"] for j in seeded_client.get("/jobs").json()}
    assert {"Last Day Job", "Open Job", "Seen Again Job", "Old Job With Deadline"} <= titles
    assert "Closed Job" not in titles
    assert "Stale Job" not in titles


def test_list_can_include_closed_jobs(seeded_client, mixed_jobs):
    titles = {j["title"] for j in seeded_client.get("/jobs?include_closed=true").json()}
    assert {"Closed Job", "Stale Job"} <= titles


def test_jobs_carry_their_deadline(seeded_client, mixed_jobs):
    job = seeded_client.get(f"/jobs/{mixed_jobs['open']}").json()
    assert job["deadline"] == (today_bd() + timedelta(days=7)).isoformat()


def test_count_reports_open_and_total(seeded_client, mixed_jobs):
    assert seeded_client.get("/jobs/count").json() == {"count": 16 + 4, "total": 16 + 6}


def test_matches_skip_closed_jobs(seeded_client, mixed_jobs):
    profile = make_profile(seeded_client)
    res = seeded_client.get(f"/match/{profile['id']}?limit=100", headers=auth(profile))
    ids = {m["job"]["id"] for m in res.json()}
    assert mixed_jobs["open"] in ids
    assert mixed_jobs["closed"] not in ids
    assert mixed_jobs["stale"] not in ids


def test_matches_explain_when_every_job_has_closed(client, db):
    add_job(db, "Closed Job", deadline=today_bd() - timedelta(days=1))
    profile = make_profile(client)
    res = client.get(f"/match/{profile['id']}", headers=auth(profile))
    assert res.status_code == 404
    assert res.json()["detail"].startswith("No open jobs")


def test_shortlist_keeps_closed_jobs(seeded_client, mixed_jobs):
    profile = make_profile(seeded_client)
    body = {"profile_id": profile["id"], "job_id": mixed_jobs["closed"], "status": "shortlisted"}
    assert seeded_client.post("/shortlist", json=body, headers=auth(profile)).status_code == 200
    entries = seeded_client.get(f"/shortlist/{profile['id']}", headers=auth(profile)).json()
    assert entries[0]["job"]["deadline"] == (today_bd() - timedelta(days=1)).isoformat()


def test_max_age_zero_keeps_jobs_without_deadline(seeded_client, mixed_jobs, monkeypatch):
    monkeypatch.setattr(deadlines, "JOB_MAX_AGE_DAYS", 0)
    titles = {j["title"] for j in seeded_client.get("/jobs").json()}
    assert "Stale Job" in titles
    assert "Closed Job" not in titles


# ── Fetching ──

def run_fetch(monkeypatch, db, scraped):
    async def fake_jsearch():
        return [dict(job) for job in scraped]

    monkeypatch.setattr(manager, "fetch_jsearch_jobs", fake_jsearch)
    monkeypatch.setattr(manager, "notify_profiles_of_new_jobs", lambda db, jobs: {"emails_sent": 0})
    return asyncio.run(manager.fetch_and_store(db, source="jsearch"))


def scraped_job(title, deadline=None, posted_on=None):
    return {"title": title, "company": "Acme", "description": "Python", "location": "Dhaka",
            "source_url": "", "deadline": deadline, "posted_on": posted_on, "source": "jsearch"}


def test_fetch_skips_jobs_already_closed(client, db, monkeypatch):
    today = today_bd()
    result = run_fetch(monkeypatch, db, [
        scraped_job("Expired Role", today - timedelta(days=2)),
        scraped_job("Open Role", today + timedelta(days=2)),
    ])
    assert result["new_jobs_added"] == 1
    assert result["sources"]["jsearch"]["expired"] == 1
    assert [j.title for j in db.query(models.Job).all()] == ["Open Role"]


def test_refetch_refreshes_last_seen_and_extends_deadline(client, db, monkeypatch):
    today = today_bd()
    job_id = add_job(db, "Role", created_at=utcnow() - timedelta(days=200), deadline=today - timedelta(days=1))
    db.query(models.Job).filter_by(id=job_id).update({"company": "Acme"})
    db.commit()

    run_fetch(monkeypatch, db, [scraped_job("Role", today + timedelta(days=10))])

    db.expire_all()
    job = db.get(models.Job, job_id)
    assert job.deadline == today + timedelta(days=10)
    assert job.last_seen_at is not None
    assert [j["id"] for j in client.get("/jobs").json()] == [job_id]
    assert db.query(models.Job).count() == 1


def test_refetch_never_shortens_a_deadline(client, db, monkeypatch):
    later = today_bd() + timedelta(days=10)
    job_id = add_job(db, "Role", deadline=later)
    db.query(models.Job).filter_by(id=job_id).update({"company": "Acme"})
    db.commit()
    run_fetch(monkeypatch, db, [scraped_job("Role", today_bd() + timedelta(days=1))])
    db.expire_all()
    assert db.get(models.Job, job_id).deadline == later


# ── Posting date (JOB_MAX_POSTED_DAYS, 90) ──

def test_jobs_posted_more_than_90_days_ago_are_hidden(client, db):
    today = today_bd()
    add_job(db, "Posted 91 Days Ago", source="jsearch", posted_on=today - timedelta(days=91), last_seen_at=utcnow())
    add_job(db, "Posted 89 Days Ago", source="jsearch", posted_on=today - timedelta(days=89), last_seen_at=utcnow())
    add_job(db, "Old Post, Deadline Ahead", source="jsearch", posted_on=today - timedelta(days=200),
            deadline=today + timedelta(days=5))
    # Company boards list only open roles and send no date: still shown.
    add_job(db, "Board Role", source="greenhouse:acme", last_seen_at=utcnow())
    titles = {j["title"] for j in client.get("/jobs").json()}
    assert titles == {"Posted 89 Days Ago", "Old Post, Deadline Ahead", "Board Role"}


def test_jobs_from_the_old_database_are_hidden(client, db):
    add_job(db, "Old Database Job", source="old", last_seen_at=utcnow())
    assert client.get("/jobs").json() == []
    assert client.get("/jobs/count").json() == {"count": 0, "total": 1}


def test_fetch_skips_jobs_posted_too_long_ago(client, db, monkeypatch):
    today = today_bd()
    result = run_fetch(monkeypatch, db, [
        scraped_job("Ancient Role", posted_on=today - timedelta(days=120)),
        scraped_job("Fresh Role", posted_on=today - timedelta(days=3)),
    ])
    assert result["sources"]["jsearch"]["too_old"] == 1
    job = db.query(models.Job).one()
    assert (job.title, job.posted_on) == ("Fresh Role", today - timedelta(days=3))


def test_refetch_brings_back_an_old_database_job_with_its_date(client, db, monkeypatch):
    job_id = add_job(db, "Role", source="old")
    db.query(models.Job).filter_by(id=job_id).update({"company": "Acme"})
    db.commit()
    run_fetch(monkeypatch, db, [scraped_job("Role", posted_on=today_bd() - timedelta(days=2))])
    db.expire_all()
    job = db.get(models.Job, job_id)
    assert (job.source, job.posted_on) == ("jsearch", today_bd() - timedelta(days=2))
    assert [j["id"] for j in client.get("/jobs").json()] == [job_id]
