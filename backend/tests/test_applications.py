"""
Application tracker: the shortlist grows stages (applied, interview, offer,
rejected), notes and a next step with a date, plus reminder emails.
"""
from datetime import date, datetime, timedelta

import pytest

from app.notifications import outbox
from app.notifications import reminders
from conftest import make_profile, models

TODAY = date(2026, 11, 26)


def auth(profile):
    return {"X-Profile-Token": profile["access_token"]}


@pytest.fixture()
def job_id(client, db):
    job = models.Job(title="Backend Developer", company="Acme", description="Python", location="Dhaka")
    db.add(job)
    db.commit()
    return job.id


def track(client, profile, job_id, status):
    res = client.post("/shortlist", json={"profile_id": profile["id"], "job_id": job_id, "status": status},
                      headers=auth(profile))
    assert res.status_code == 200, res.text
    return res.json()


# ── Stages ──

@pytest.mark.parametrize("status", ["applied", "interview", "offer", "rejected"])
def test_new_stages_are_accepted(client, job_id, status):
    assert track(client, make_profile(client), job_id, status)["status"] == status


def test_marking_applied_records_the_date_once(client, job_id):
    profile = make_profile(client)
    first = track(client, profile, job_id, "applied")["applied_at"]
    assert first is not None
    assert track(client, profile, job_id, "interview")["applied_at"] == first


def test_saving_a_job_has_no_applied_date(client, job_id):
    assert track(client, make_profile(client), job_id, "shortlisted")["applied_at"] is None


def test_unknown_stage_is_refused(client, job_id):
    profile = make_profile(client)
    res = client.post("/shortlist", json={"profile_id": profile["id"], "job_id": job_id, "status": "ghosted"},
                      headers=auth(profile))
    assert res.status_code == 400


# ── Notes and next step ──

def test_notes_and_next_step_can_be_updated(client, job_id):
    profile = make_profile(client)
    entry = track(client, profile, job_id, "applied")
    body = {"notes": "Spoke to HR", "next_step": "Interview", "next_step_date": "2026-12-01", "status": "interview"}
    res = client.patch(f"/shortlist/entry/{entry['id']}", json=body, headers=auth(profile))
    assert res.status_code == 200, res.text
    data = res.json()
    assert (data["notes"], data["next_step"], data["next_step_date"], data["status"]) == (
        "Spoke to HR", "Interview", "2026-12-01", "interview")


def test_leaving_fields_out_keeps_them_and_null_clears_the_date(client, job_id):
    profile = make_profile(client)
    entry = track(client, profile, job_id, "applied")
    url = f"/shortlist/entry/{entry['id']}"
    client.patch(url, json={"notes": "keep me", "next_step_date": "2026-12-01"}, headers=auth(profile))
    data = client.patch(url, json={"next_step_date": None}, headers=auth(profile)).json()
    assert data["notes"] == "keep me"
    assert data["next_step_date"] is None


def test_someone_else_cannot_edit_your_application(client, job_id):
    owner = make_profile(client)
    other = make_profile(client)
    entry = track(client, owner, job_id, "applied")
    res = client.patch(f"/shortlist/entry/{entry['id']}", json={"notes": "hi"}, headers=auth(other))
    assert res.status_code == 403


def test_editing_a_missing_entry_is_404(client):
    profile = make_profile(client)
    assert client.patch("/shortlist/entry/999", json={"notes": "x"}, headers=auth(profile)).status_code == 404


def test_overlong_notes_are_refused(client, job_id):
    profile = make_profile(client)
    entry = track(client, profile, job_id, "applied")
    res = client.patch(f"/shortlist/entry/{entry['id']}", json={"notes": "x" * 5001}, headers=auth(profile))
    assert res.status_code == 422


# ── Reminders ──

def entry(status="applied", applied_days_ago=None, next_step_date=None, next_step="", reminded_on=None):
    applied_at = None
    if applied_days_ago is not None:
        applied_at = datetime(2026, 11, 26, 6, 0) - timedelta(days=applied_days_ago)
    return models.Shortlist(status=status, applied_at=applied_at, next_step=next_step,
                            next_step_date=next_step_date, reminded_on=reminded_on)


def test_reminds_on_the_day_before_and_the_day_of_a_next_step():
    assert reminders.reminder_reason(entry(next_step="Interview", next_step_date=TODAY + timedelta(days=1)), TODAY) == "Tomorrow: Interview"
    assert reminders.reminder_reason(entry(next_step_date=TODAY), TODAY) == "Today: next step"
    assert reminders.reminder_reason(entry(next_step_date=TODAY + timedelta(days=2)), TODAY) is None


def test_suggests_a_follow_up_two_weeks_after_applying_with_no_news():
    assert "follow up" in reminders.reminder_reason(entry(applied_days_ago=14), TODAY)
    assert reminders.reminder_reason(entry(applied_days_ago=13), TODAY) is None
    assert reminders.reminder_reason(entry(applied_days_ago=15), TODAY) is None
    # Already moved on: no follow-up nudge.
    assert reminders.reminder_reason(entry(status="interview", applied_days_ago=14), TODAY) is None


def test_no_reminders_for_closed_out_applications_or_twice_a_day():
    assert reminders.reminder_reason(entry(status="rejected", next_step_date=TODAY), TODAY) is None
    assert reminders.reminder_reason(entry(status="not_interested", next_step_date=TODAY), TODAY) is None
    assert reminders.reminder_reason(entry(next_step_date=TODAY, reminded_on=TODAY), TODAY) is None


def test_reminder_email_goes_once_to_people_with_an_email(client, db, job_id, monkeypatch):
    sent = []
    monkeypatch.setattr(outbox, "send_email", lambda to, subject, body: sent.append((to, body)) or True)
    with_email = make_profile(client, email="me@example.com")
    without = make_profile(client)
    for profile in (with_email, without):
        e = track(client, profile, job_id, "interview")
        client.patch(f"/shortlist/entry/{e['id']}", json={"next_step": "Interview", "next_step_date": TODAY.isoformat()},
                     headers=auth(profile))

    assert reminders.send_application_reminders(db, today=TODAY) == {"reminder_emails": 1}
    assert sent[0][0] == "me@example.com"
    assert "Backend Developer" in sent[0][1] and "Today: Interview" in sent[0][1]

    # Same day again: nothing new.
    assert reminders.send_application_reminders(db, today=TODAY) == {"reminder_emails": 0}


def test_failed_email_is_retried_on_the_next_run(client, db, job_id, monkeypatch):
    profile = make_profile(client, email="me@example.com")
    e = track(client, profile, job_id, "applied")
    client.patch(f"/shortlist/entry/{e['id']}", json={"next_step_date": TODAY.isoformat()}, headers=auth(profile))
    monkeypatch.setattr(outbox, "send_email", lambda *a: False)
    assert reminders.send_application_reminders(db, today=TODAY) == {"reminder_emails": 0}
    monkeypatch.setattr(outbox, "send_email", lambda *a: True)
    assert reminders.send_application_reminders(db, today=TODAY) == {"reminder_emails": 1}


def test_changing_the_date_allows_a_new_reminder(client, db, job_id, monkeypatch):
    monkeypatch.setattr(outbox, "send_email", lambda *a: True)
    profile = make_profile(client, email="me@example.com")
    e = track(client, profile, job_id, "applied")
    url = f"/shortlist/entry/{e['id']}"
    client.patch(url, json={"next_step_date": TODAY.isoformat()}, headers=auth(profile))
    reminders.send_application_reminders(db, today=TODAY)
    client.patch(url, json={"next_step_date": (TODAY + timedelta(days=1)).isoformat()}, headers=auth(profile))
    db.expire_all()
    assert reminders.send_application_reminders(db, today=TODAY) == {"reminder_emails": 1}


def test_reminders_still_go_when_a_fetch_finds_no_jobs(client, db, monkeypatch):
    import asyncio

    from app.fetchers import manager

    async def nothing():
        return []

    calls = []
    monkeypatch.setattr(manager, "fetch_jsearch_jobs", nothing)
    monkeypatch.setattr(manager, "send_application_reminders", lambda db: calls.append(1) or {"reminder_emails": 0})
    result = asyncio.run(manager.fetch_and_store(db, source="jsearch"))
    assert calls == [1]
    assert result["reminders"] == {"reminder_emails": 0}



def test_reminders_skip_an_alert_email_the_account_never_confirmed(client, db, job_id, monkeypatch):
    # Anyone can type any address into the profile, and reminders carry the
    # profile's own text (name, notes): they must not reach a stranger's inbox.
    sent = []
    monkeypatch.setattr(outbox, "send_email", lambda to, subject, body: sent.append(to) or True)
    profile = make_profile(client, email="stranger@other.example", account_email="me@example.com")
    e = track(client, profile, job_id, "applied")
    client.patch(f"/shortlist/entry/{e['id']}", json={"next_step_date": TODAY.isoformat()}, headers=auth(profile))
    assert reminders.send_application_reminders(db, today=TODAY) == {"reminder_emails": 0}
    assert sent == []
