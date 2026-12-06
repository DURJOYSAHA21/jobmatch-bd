"""Filters on Matches and All Jobs, and the one saved set that also drives alert emails."""
from datetime import timedelta

import pytest

from app.notifications import outbox
from app.deadlines import utcnow
from app.job_filters import JobFilters, job_passes
from app.notifications import alerts
from conftest import make_profile, models


def auth(profile):
    return {"X-Profile-Token": profile["access_token"]}


def add_job(db, title, description="Python Django", location="Dhaka", **fields):
    job = models.Job(title=title, company="Test Co", description=description, location=location, **fields)
    db.add(job)
    db.commit()
    return job


@pytest.fixture()
def jobs(client, db):
    old = utcnow() - timedelta(days=10)
    return {
        "remote": add_job(db, "Remote Django Developer", "Fully remote. 2 years of experience in Python Django."),
        "intern": add_job(db, "Python Intern", "Internship for students. Python and SQL.", location="Chattogram"),
        "senior": add_job(db, "Senior Backend Engineer", "Full-time, on-site. 6+ years of experience with Python Django.", created_at=old, last_seen_at=utcnow()),
        "plain": add_job(db, "Developer", "Python Django work."),
    }


# ── The rule itself ──

def test_empty_filters_keep_everything(jobs):
    assert all(job_passes(job, JobFilters()) for job in jobs.values())


def test_search_text_looks_at_title_company_location_and_description(jobs):
    f = JobFilters(q="students")
    assert [t for t, j in jobs.items() if job_passes(j, f)] == ["intern"]


def test_location_is_a_partial_match(jobs):
    f = JobFilters(location="chatto")
    assert [t for t, j in jobs.items() if job_passes(j, f)] == ["intern"]


def test_work_mode_and_job_type_need_the_posting_to_say_so(jobs):
    assert [t for t, j in jobs.items() if job_passes(j, JobFilters(work_mode="remote"))] == ["remote"]
    assert [t for t, j in jobs.items() if job_passes(j, JobFilters(job_type="internship"))] == ["intern"]


def test_experience_limit_keeps_jobs_that_dont_say(jobs):
    kept = [t for t, j in jobs.items() if job_passes(j, JobFilters(max_years=2))]
    assert kept == ["remote", "intern", "plain"]


def test_posted_within_days(jobs):
    kept = [t for t, j in jobs.items() if job_passes(j, JobFilters(posted_within_days=7))]
    assert "senior" not in kept and len(kept) == 3


def test_unknown_choices_are_rejected():
    with pytest.raises(ValueError):
        JobFilters(work_mode="moon")
    with pytest.raises(ValueError):
        JobFilters(job_type="forever")


def test_blank_choices_mean_any():
    f = JobFilters(work_mode="", job_type="")
    assert f.work_mode is None and f.job_type is None


# ── API ──

def test_all_jobs_can_be_filtered(client, jobs):
    titles = [j["title"] for j in client.get("/jobs", params={"work_mode": "remote"}).json()]
    assert titles == ["Remote Django Developer"]
    assert client.get("/jobs", params={"work_mode": "moon"}).status_code == 422


def test_jobs_carry_their_facts(client, jobs):
    by_title = {j["title"]: j for j in client.get("/jobs").json()}
    senior = by_title["Senior Backend Engineer"]
    assert (senior["job_type"], senior["work_mode"], senior["min_years"]) == ("full_time", "onsite", 6)
    assert by_title["Developer"]["job_type"] is None


def test_matches_can_be_filtered_and_given_a_minimum_score(client, jobs):
    profile = make_profile(client)
    only_interns = client.get(f"/match/{profile['id']}", params={"job_type": "internship"}, headers=auth(profile)).json()
    assert [m["job"]["title"] for m in only_interns] == ["Python Intern"]

    everything = client.get(f"/match/{profile['id']}", headers=auth(profile)).json()
    floor = sorted(m["overall_score"] for m in everything)[1]
    above = client.get(f"/match/{profile['id']}", params={"min_score": floor}, headers=auth(profile)).json()
    assert len(above) == len(everything) - 1


def test_no_matching_jobs_is_an_empty_list_not_an_error(client, jobs):
    profile = make_profile(client)
    res = client.get(f"/match/{profile['id']}", params={"q": "astronaut"}, headers=auth(profile))
    assert res.status_code == 200 and res.json() == []


def test_saved_filters_round_trip(client):
    profile = make_profile(client)
    assert profile["job_filters"] == JobFilters().model_dump()
    saved = {"work_mode": "remote", "max_years": 2, "min_score": 60}
    res = client.put(f"/profile/{profile['id']}/filters", json=saved, headers=auth(profile))
    assert res.status_code == 200
    stored = client.get(f"/profile/{profile['id']}", headers=auth(profile)).json()["job_filters"]
    assert {k: stored[k] for k in saved} == saved


def test_only_the_owner_can_save_filters(client):
    owner = make_profile(client)
    other = make_profile(client)
    res = client.put(f"/profile/{owner['id']}/filters", json={"work_mode": "remote"}, headers=auth(other))
    assert res.status_code == 403


def test_editing_the_profile_keeps_saved_filters(client):
    profile = make_profile(client)
    client.put(f"/profile/{profile['id']}/filters", json={"work_mode": "remote"}, headers=auth(profile))
    client.put(f"/profile/{profile['id']}", json={"name": "New Name"}, headers=auth(profile))
    stored = client.get(f"/profile/{profile['id']}", headers=auth(profile)).json()
    assert stored["job_filters"]["work_mode"] == "remote"


# ── Alert emails follow the saved filters ──

def test_alert_emails_only_include_jobs_that_pass_saved_filters(client, db, jobs, monkeypatch):
    sent = []
    monkeypatch.setattr(outbox, "send_email", lambda to, subject, body: sent.append(body) or True)
    monkeypatch.setattr(alerts, "MATCH_EMAIL_THRESHOLD", 0)
    profile = make_profile(client, email="me@example.com")
    client.put(f"/profile/{profile['id']}/filters", json={"work_mode": "remote"}, headers=auth(profile))

    alerts.notify_profiles_of_new_jobs(db, list(jobs.values()))

    assert len(sent) == 1
    assert "Remote Django Developer" in sent[0]
    assert "Python Intern" not in sent[0]


def test_saved_minimum_score_raises_the_alert_bar(client, db, jobs, monkeypatch):
    sent = []
    monkeypatch.setattr(outbox, "send_email", lambda to, subject, body: sent.append(body) or True)
    monkeypatch.setattr(alerts, "MATCH_EMAIL_THRESHOLD", 0)
    profile = make_profile(client, email="me@example.com")
    client.put(f"/profile/{profile['id']}/filters", json={"min_score": 100}, headers=auth(profile))

    alerts.notify_profiles_of_new_jobs(db, list(jobs.values()))
    assert sent == []
