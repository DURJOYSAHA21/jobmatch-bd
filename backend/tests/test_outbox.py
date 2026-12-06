from app import models
from app.notifications import outbox


def _fake_sender(monkeypatch):
    sent = []
    monkeypatch.setattr(outbox, "send_email", lambda to, subject, body: sent.append(to) or True)
    return sent


def test_digest_stops_at_cap_but_account_email_still_sends(client, db, monkeypatch):
    sent = _fake_sender(monkeypatch)
    monkeypatch.setattr(outbox, "EMAIL_DAILY_CAP", 2)
    assert outbox.send_counted(db, "a@example.com", "s", "b", kind="digest")
    assert outbox.send_counted(db, "b@example.com", "s", "b", kind="digest")
    assert not outbox.send_counted(db, "c@example.com", "s", "b", kind="digest")
    assert outbox.send_counted(db, "d@example.com", "s", "b", kind="account")
    assert sent == ["a@example.com", "b@example.com", "d@example.com"]
    assert db.query(models.SentEmail).count() == 3


def test_failed_send_is_not_counted(client, db, monkeypatch):
    monkeypatch.setattr(outbox, "send_email", lambda to, subject, body: False)
    assert not outbox.send_counted(db, "a@example.com", "s", "b", kind="account")
    assert db.query(models.SentEmail).count() == 0


def test_alerts_respect_the_cap(seeded_client, db, monkeypatch):
    from conftest import make_profile

    from app.notifications.alerts import notify_profiles_of_new_jobs

    sent = _fake_sender(monkeypatch)
    make_profile(seeded_client, email="alerts@example.com", skills="Python, Django, SQL")
    jobs = db.query(models.Job).all()
    monkeypatch.setattr(outbox, "EMAIL_DAILY_CAP", 0)
    assert notify_profiles_of_new_jobs(db, jobs)["emails_sent"] == 0
    monkeypatch.setattr(outbox, "EMAIL_DAILY_CAP", 400)
    assert notify_profiles_of_new_jobs(db, jobs)["emails_sent"] == 1
    assert sent == ["alerts@example.com"]
