"""Email/password accounts: sign-up, verification, login, limits, reset."""
import re
from datetime import datetime, timedelta

import pytest

from app import accounts, models
from app.notifications import outbox
from conftest import make_anonymous_profile

PASSWORD = "a long enough password"


@pytest.fixture()
def inbox(monkeypatch):
    sent = []
    monkeypatch.setattr(outbox, "send_email", lambda to, subject, body: sent.append((to, body)) or True)
    return sent


def link_token(inbox, kind):
    to, body = inbox[-1]
    return re.search(rf"\?{kind}=([\w-]+)", body).group(1)


def signup(client, email="Asha@Example.com ", password=PASSWORD, headers=None, **extra):
    body = {"email": email, "password": password, "adult": True, **extra}
    return client.post("/auth/signup", json=body, headers=headers or {})


def verified_account(client, inbox, email="asha@example.com"):
    assert signup(client, email=email).status_code == 201
    res = client.post("/auth/verify", json={"token": link_token(inbox, "verify"), "password": PASSWORD})
    assert res.status_code == 200, res.text
    return res.json()


def login(client, email="asha@example.com", password=PASSWORD):
    return client.post("/auth/login", json={"email": email, "password": password})


def test_signup_verify_login(client, inbox):
    assert signup(client).status_code == 201
    assert inbox[-1][0] == "asha@example.com"
    assert login(client).status_code == 403  # not verified yet
    verified = client.post("/auth/verify", json={"token": link_token(inbox, "verify"), "password": PASSWORD}).json()
    assert verified["account_email"] == "asha@example.com"
    assert verified["is_new"] is True and verified["is_anonymous"] is False
    res = login(client, email="  ASHA@example.COM")
    assert res.status_code == 200
    data = res.json()
    assert client.get(f"/profile/{data['id']}", headers={"X-Profile-Token": data["access_token"]}).status_code == 200


def test_signup_rejects_bad_input_and_taken_emails(client, inbox):
    assert signup(client, password="short").status_code == 422
    assert signup(client, email="not-an-email").status_code == 422
    assert signup(client).status_code == 201
    assert signup(client, email="asha@example.com").status_code == 201  # unconfirmed: a new sign-up replaces it
    verified_account(client, inbox, email="taken@example.com")
    assert signup(client, email="taken@example.com").status_code == 409


def test_wrong_password_and_unknown_email_look_the_same(client, inbox):
    verified_account(client, inbox)
    wrong = login(client, password="wrong password!!")
    unknown = login(client, email="nobody@example.com")
    assert wrong.status_code == unknown.status_code == 401
    assert wrong.json() == unknown.json()


def test_sixth_failure_for_an_email_is_blocked_even_with_the_right_password(client, inbox):
    verified_account(client, inbox)
    for _ in range(5):
        assert login(client, password="wrong password!!").status_code == 401
    assert login(client).status_code == 429


def test_ip_limit_counts_across_emails(client, inbox):
    verified_account(client, inbox)  # the sign-up is 1 of this IP's 20
    for i in range(19):
        assert login(client, email=f"guess{i}@example.com").status_code == 401
    assert login(client).status_code == 429


def test_old_failures_stop_counting(client, inbox, db):
    verified_account(client, inbox)
    for _ in range(5):
        login(client, password="wrong password!!")
    db.query(models.LoginAttempt).update({"created_at": datetime.utcnow() - timedelta(minutes=16)})
    db.commit()
    assert login(client).status_code == 200


def test_verify_token_works_once_and_expires(client, inbox, db):
    signup(client)
    token = link_token(inbox, "verify")
    assert client.post("/auth/verify", json={"token": token, "password": PASSWORD}).status_code == 200
    assert client.post("/auth/verify", json={"token": token, "password": PASSWORD}).status_code == 400
    signup(client, email="late@example.com")
    late = link_token(inbox, "verify")
    db.query(models.EmailToken).update({"expires_at": datetime.utcnow() - timedelta(seconds=1)})
    db.commit()
    assert client.post("/auth/verify", json={"token": late, "password": PASSWORD}).status_code == 400


def test_verify_needs_the_password_chosen_at_signup(client, inbox):
    """The link proves the mailbox, the password proves who signed up: both must be one person."""
    signup(client)
    token = link_token(inbox, "verify")
    res = client.post("/auth/verify", json={"token": token, "password": "someone else's guess"})
    assert res.status_code == 400
    assert client.post("/auth/verify", json={"token": token, "password": PASSWORD}).status_code == 200  # not burned


def test_a_new_signup_replaces_an_unconfirmed_one(client, inbox):
    signup(client, email="victim@example.com", password="attacker password")
    squat_link = link_token(inbox, "verify")
    assert signup(client, email="victim@example.com", password="victim's own password").status_code == 201
    assert client.post("/auth/verify", json={"token": squat_link, "password": "attacker password"}).status_code == 400
    res = client.post("/auth/verify", json={"token": link_token(inbox, "verify"), "password": "victim's own password"})
    assert res.status_code == 200
    assert login(client, email="victim@example.com", password="attacker password").status_code == 401


def test_a_new_signup_releases_a_squatted_anonymous_profile(seeded_client, inbox, db):
    attacker = make_anonymous_profile(name="Attacker")
    signup(seeded_client, email="victim@example.com", profile_id=attacker["id"], headers={"X-Profile-Token": attacker["access_token"]})
    signup(seeded_client, email="victim@example.com", password="victim's own password")
    victim = seeded_client.post("/auth/verify", json={"token": link_token(inbox, "verify"), "password": "victim's own password"}).json()
    assert victim["id"] != attacker["id"]
    db.expire_all()
    assert db.get(models.Profile, attacker["id"]).account_email is None  # the attacker keeps only their own profile


def test_forgot_password_only_for_confirmed_accounts(client, inbox):
    signup(client)
    sent = len(inbox)
    client.post("/auth/forgot-password", json={"email": "asha@example.com"})
    assert len(inbox) == sent  # unconfirmed: signing up again is the way


def test_forgot_password_once_a_minute_per_address(client, inbox, db):
    verified_account(client, inbox)
    sent = len(inbox)
    for _ in range(5):
        assert client.post("/auth/forgot-password", json={"email": "asha@example.com"}).status_code == 200
    assert len(inbox) == sent + 1


def test_account_emails_are_limited_per_ip(client, inbox):
    for i in range(20):
        assert client.post("/auth/forgot-password", json={"email": f"x{i}@example.com"}).status_code == 200
    assert client.post("/auth/forgot-password", json={"email": "y@example.com"}).status_code == 429
    assert signup(client, email="z@example.com").status_code == 429
    assert client.post("/auth/resend-verification", json={"email": "z@example.com"}).status_code == 429


def test_account_emails_have_a_hard_ceiling(client, db, monkeypatch):
    sent = []
    monkeypatch.setattr(outbox, "send_email", lambda to, subject, body: sent.append(to) or True)
    monkeypatch.setattr(outbox, "EMAIL_DAILY_CAP", 1)
    for _ in range(outbox.ACCOUNT_EMAIL_HEADROOM + 1):
        assert outbox.send_counted(db, "a@example.com", "s", "b", kind="account")
    assert not outbox.send_counted(db, "a@example.com", "s", "b", kind="account")


def test_reset_token_cannot_verify(client, inbox):
    verified_account(client, inbox)
    client.post("/auth/forgot-password", json={"email": "asha@example.com"})
    assert client.post("/auth/verify", json={"token": link_token(inbox, "reset"), "password": PASSWORD}).status_code == 400


def test_password_reset(client, inbox, db):
    first = verified_account(client, inbox)
    old_device = login(client).json()
    assert client.post("/auth/forgot-password", json={"email": "ASHA@example.com"}).status_code == 200
    token = link_token(inbox, "reset")
    res = client.post("/auth/reset-password", json={"token": token, "password": "a brand new password"})
    assert res.status_code == 200
    assert res.json()["id"] == first["id"]
    for device in (first, old_device):  # every earlier sign-in is revoked
        assert client.get(f"/profile/{first['id']}", headers={"X-Profile-Token": device["access_token"]}).status_code == 403
    assert login(client).status_code == 401
    assert login(client, password="a brand new password").status_code == 200
    assert client.post("/auth/reset-password", json={"token": token, "password": "another password!"}).status_code == 400


def test_reset_link_expires_after_an_hour(client, inbox, db):
    verified_account(client, inbox)
    client.post("/auth/forgot-password", json={"email": "asha@example.com"})
    token = link_token(inbox, "reset")
    row = db.query(models.EmailToken).filter_by(purpose="reset").one()
    assert row.expires_at - datetime.utcnow() <= timedelta(hours=1)
    row.expires_at = datetime.utcnow() - timedelta(seconds=1)
    db.commit()
    assert client.post("/auth/reset-password", json={"token": token, "password": "a brand new password"}).status_code == 400


def test_reset_rejects_a_short_password(client, inbox):
    verified_account(client, inbox)
    client.post("/auth/forgot-password", json={"email": "asha@example.com"})
    assert client.post("/auth/reset-password", json={"token": link_token(inbox, "reset"), "password": "short"}).status_code == 422


def test_unknown_emails_get_200_and_no_email(client, inbox):
    assert client.post("/auth/forgot-password", json={"email": "nobody@example.com"}).status_code == 200
    assert client.post("/auth/resend-verification", json={"email": "nobody@example.com"}).status_code == 200
    assert inbox == []


def test_resend_verification_once_a_minute(client, inbox, db):
    signup(client)
    assert client.post("/auth/resend-verification", json={"email": "asha@example.com"}).status_code == 200
    assert len(inbox) == 1  # sent less than a minute ago: not again
    db.query(models.EmailToken).update({"created_at": datetime.utcnow() - timedelta(minutes=2)})
    db.commit()
    client.post("/auth/resend-verification", json={"email": "asha@example.com"})
    assert len(inbox) == 2
    assert client.post("/auth/verify", json={"token": link_token(inbox, "verify"), "password": PASSWORD}).status_code == 200


def test_signup_links_this_browsers_anonymous_profile(seeded_client, inbox):
    anon = make_anonymous_profile(name="Anon", skills="Python, SQL")
    res = signup(seeded_client, profile_id=anon["id"], headers={"X-Profile-Token": anon["access_token"]})
    assert res.status_code == 201
    verified = seeded_client.post("/auth/verify", json={"token": link_token(inbox, "verify"), "password": PASSWORD}).json()
    assert verified["id"] == anon["id"] and verified["skills"] == "Python, SQL"
    assert verified["is_new"] is False


def test_signup_cannot_take_someone_elses_anonymous_profile(seeded_client, inbox):
    victim = make_anonymous_profile(name="Victim")
    signup(seeded_client, profile_id=victim["id"], headers={"X-Profile-Token": "wrong"})
    verified = seeded_client.post("/auth/verify", json={"token": link_token(inbox, "verify"), "password": PASSWORD}).json()
    assert verified["id"] != victim["id"]


def test_anonymous_profiles_are_marked(client):
    anon = make_anonymous_profile(name="Anon")
    res = client.get(f"/profile/{anon['id']}", headers={"X-Profile-Token": anon["access_token"]})
    assert res.json()["is_anonymous"] is True


def test_no_new_anonymous_profiles(client):
    assert client.post("/profile", json={"name": "x"}).status_code == 410


def test_responses_never_contain_secrets(client, inbox):
    verified = verified_account(client, inbox)
    body = str(verified) + login(client).text
    for secret in ("password_hash", "token_hash", "scrypt$", "access_token_hash"):
        assert secret not in body


# ---------- Deleting an account, clean-up ----------

def test_delete_account_removes_everything(seeded_client, db):
    from conftest import make_profile

    me = make_profile(seeded_client)
    other = make_profile(seeded_client)
    headers = {"X-Profile-Token": me["access_token"]}
    job_id = seeded_client.get("/jobs").json()[0]["id"]
    assert seeded_client.post("/shortlist", json={"profile_id": me["id"], "job_id": job_id, "status": "saved"}, headers=headers).status_code == 200
    url = f"/profile/{me['id']}"
    assert seeded_client.request("DELETE", url, json={"confirm": "no"}, headers=headers).status_code == 400
    assert seeded_client.request("DELETE", url, json={"confirm": "DELETE"}, headers={"X-Profile-Token": other["access_token"]}).status_code == 403
    assert seeded_client.request("DELETE", url, json={"confirm": "DELETE"}, headers=headers).status_code == 200
    db.expire_all()
    assert db.get(models.Profile, me["id"]) is None
    assert db.query(models.Shortlist).filter_by(profile_id=me["id"]).count() == 0
    assert db.query(models.LoginToken).filter_by(profile_id=me["id"]).count() == 0
    assert db.get(models.Profile, other["id"]) is not None


def test_cleanup_drops_signups_never_verified_after_7_days(client, inbox, db):
    signup(client, email="old@example.com")
    signup(client, email="recent@example.com")
    verified_account(client, inbox, email="done@example.com")
    anon = make_anonymous_profile(name="Anon", skills="Python")
    signup(client, email="anon@example.com", profile_id=anon["id"], headers={"X-Profile-Token": anon["access_token"]})
    week_ago = datetime.utcnow() - timedelta(days=8)
    for email in ("old@example.com", "anon@example.com"):
        profile = db.query(models.Profile).filter_by(account_email=email).one()
        db.query(models.EmailToken).filter_by(profile_id=profile.id).update({"created_at": week_ago})
    db.commit()

    assert accounts.cleanup(db)["unverified_accounts"] == 2
    db.expire_all()
    emails = {p.account_email for p in db.query(models.Profile)}
    assert emails == {"recent@example.com", "done@example.com", None}
    kept = db.get(models.Profile, anon["id"])  # the anonymous profile keeps its data
    assert kept.skills == "Python" and kept.password_hash is None


def test_cleanup_forgets_old_login_failures(client, db):
    db.add(models.LoginAttempt(email="x@example.com", ip="1.2.3.4", created_at=datetime.utcnow() - timedelta(days=2)))
    db.add(models.LoginAttempt(email="y@example.com", ip="1.2.3.4"))
    db.commit()
    accounts.cleanup(db)
    assert [a.email for a in db.query(models.LoginAttempt)] == ["y@example.com"]


def test_daily_maintenance_runs_the_cleanup(client, monkeypatch):
    import asyncio

    from app.fetchers import manager

    called = []
    monkeypatch.setattr(manager, "account_cleanup", lambda db: called.append(1) or {})
    from app.database import SessionLocal

    with SessionLocal() as session:
        asyncio.run(manager.daily_maintenance(session))
    assert called == [1]



def test_reset_email_is_sent_after_the_answer(client, db, monkeypatch):
    # Waiting for the mail server before answering would make a real account
    # answer more slowly than an unknown address, which tells them apart.
    from fastapi import BackgroundTasks
    from starlette.requests import Request

    from app.notifications import outbox
    from app.routers import account
    from app.schemas import EmailIn
    from conftest import make_profile

    sent = []
    monkeypatch.setattr(outbox, "send_email", lambda to, subject, body: sent.append(to) or True)
    make_profile(client, account_email="known@example.com")
    request = Request({"type": "http", "client": ("203.0.113.9", 1), "headers": []})
    background = BackgroundTasks()
    assert account.forgot_password(EmailIn(email="known@example.com"), request, background, db) == {"status": "ok"}
    assert sent == [] and len(background.tasks) == 1  # nothing sent before the answer
    import asyncio

    asyncio.run(background())
    assert sent == ["known@example.com"]
