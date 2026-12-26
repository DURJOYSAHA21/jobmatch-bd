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


def test_alerts_only_go_to_an_address_the_account_confirmed(seeded_client, db, monkeypatch):
    # The alert email is free text: someone could put a stranger's address (and a
    # link in the profile name) there. Only a confirmed sign-in or Google address gets mail.
    from conftest import make_profile

    from app.notifications.alerts import notify_profiles_of_new_jobs

    sent = _fake_sender(monkeypatch)
    make_profile(seeded_client, name="Click http://evil.example", email="victim@other.example",
                 account_email="me@example.com", skills="Python, Django, SQL")
    google = make_profile(seeded_client, email="Me@Gmail.com", account_email="x@example.com", skills="Python, Django, SQL")
    row = db.get(models.Profile, google["id"])
    row.google_email = "me@gmail.com"
    db.commit()
    assert notify_profiles_of_new_jobs(db, db.query(models.Job).all())["emails_sent"] == 1
    assert sent == ["me@gmail.com"]


def test_confirmed_alert_email_needs_a_confirmed_sign_in():
    from types import SimpleNamespace

    from app.accounts import confirmed_alert_email

    unconfirmed = SimpleNamespace(email="a@example.com", account_email="a@example.com",
                                  email_verified_at=None, google_email="")
    assert confirmed_alert_email(unconfirmed) == ""
    unconfirmed.email_verified_at = "2026-12-26"
    assert confirmed_alert_email(unconfirmed) == "a@example.com"
    assert confirmed_alert_email(SimpleNamespace(email="", account_email="a@example.com",
                                                 email_verified_at="x", google_email="")) == ""
