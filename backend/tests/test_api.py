"""The main user flow through the HTTP API: profile -> matches -> shortlist."""
from conftest import ADMIN_HEADERS, make_profile


def auth(p):
    return {"X-Profile-Token": p["access_token"]}


def test_health(client):
    assert client.get("/").json()["status"] == "ok"


def test_seed_loads_16_jobs_once(client):
    assert client.post("/jobs/seed").status_code == 403
    assert client.post("/jobs/seed", headers=ADMIN_HEADERS).json() == {
        "status": "seeded", "jobs_added": 16,
        "notifications": {"emails_sent": 0, "profiles_checked": 0},
    }
    assert client.get("/jobs/count").json() == {"count": 16, "total": 16}
    assert client.post("/jobs/seed", headers=ADMIN_HEADERS).json()["status"] == "skipped"


def test_matches_are_ranked_and_explained(seeded_client):
    p = make_profile(seeded_client)
    res = seeded_client.get(f"/match/{p['id']}", headers=auth(p))
    assert res.status_code == 200
    matches = res.json()
    scores = [m["overall_score"] for m in matches]
    assert scores == sorted(scores, reverse=True)
    assert all(m["explanation"] for m in matches)


def test_matches_without_jobs_explains_what_to_do(client):
    p = make_profile(client)
    res = client.get(f"/match/{p['id']}", headers=auth(p))
    assert res.status_code == 404
    assert "No jobs" in res.json()["detail"]


def test_update_profile(client):
    p = make_profile(client)
    res = client.put(f"/profile/{p['id']}", json={**p, "location": "Sylhet"}, headers=auth(p))
    assert res.status_code == 200
    assert res.json()["location"] == "Sylhet"


def test_shortlist_save_and_change_status(seeded_client):
    p = make_profile(seeded_client)
    body = {"profile_id": p["id"], "job_id": 1, "status": "shortlisted"}
    assert seeded_client.post("/shortlist", json=body, headers=auth(p)).status_code == 200
    body["status"] = "not_interested"
    assert seeded_client.post("/shortlist", json=body, headers=auth(p)).status_code == 200
    entries = seeded_client.get(f"/shortlist/{p['id']}", headers=auth(p)).json()
    assert [e["status"] for e in entries] == ["not_interested"]


def test_shortlist_rejects_unknown_status(seeded_client):
    p = make_profile(seeded_client)
    res = seeded_client.post("/shortlist", json={"profile_id": p["id"], "job_id": 1, "status": "x"}, headers=auth(p))
    assert res.status_code == 400


def test_cv_upload_rejects_non_pdf(client):
    p = make_profile(client)
    res = client.post(f"/profile/{p['id']}/cv", files={"file": ("cv.txt", b"hello", "text/plain")}, headers=auth(p))
    assert res.status_code == 400


def test_health_says_whether_an_admin_key_is_set_but_never_the_key(client, monkeypatch):
    from app import main

    monkeypatch.setattr(main, "ADMIN_KEY", " secret-value ")
    body = client.get("/").json()
    assert body["admin_key"] == {"set": True, "spaces_around": True}  # never the length
    assert "secret-value" not in str(body)


def test_profile_fields_have_length_limits(client):
    # Longer than the column: Postgres would refuse it with a 500, and a huge
    # text makes every match slower.
    p = make_profile(client)
    res = client.put(f"/profile/{p['id']}", json={"name": "x" * 201}, headers=auth(p))
    assert res.status_code == 422
    res = client.put(f"/profile/{p['id']}", json={"name": "Asha", "experience": "y" * 10_000}, headers=auth(p))
    assert res.status_code == 200


def test_list_and_match_limits_reject_nonsense(client):
    assert client.get("/jobs?skip=-1").status_code == 422
    assert client.get("/jobs?limit=0").status_code == 422
    assert client.get("/jobs?limit=5000").status_code == 422


def test_a_scoring_failure_keeps_the_traceback_out_of_the_answer(seeded_client, monkeypatch):
    from app.routers import match

    def broken(profile, job):
        raise RuntimeError("secret detail")

    monkeypatch.setattr(match, "compute_match", broken)
    p = make_profile(seeded_client)
    res = seeded_client.get(f"/match/{p['id']}", headers=auth(p))
    assert res.status_code == 500
    assert "Traceback" not in res.text and "secret detail" not in res.text
    assert seeded_client.get(f"/match/{p['id']}?limit=0", headers=auth(p)).status_code == 422


def test_readiness_checks_the_database(client, monkeypatch):
    assert client.get("/health/ready").json() == {"status": "ok", "database": "ok"}

    import app.main as main

    class Down:
        def execute(self, *_):
            raise RuntimeError("connection refused")

        def close(self):
            pass

    monkeypatch.setattr(main, "SessionLocal", Down)
    res = client.get("/health/ready")
    assert res.status_code == 503 and res.json()["database"] == "unreachable"


def test_job_urls_only_allow_http(client, db):
    from app import models, schemas

    job = models.Job(title="T", company="C", description="d", location="Dhaka",
                     source_url="javascript:alert(1)", apply_url="data:text/html,x",
                     source_attribution_url="https://example.com")
    db.add(job); db.commit(); db.refresh(job)
    out = schemas.JobOut.model_validate(job)
    assert out.source_url == "" and out.apply_url == ""
    assert out.source_attribution_url == "https://example.com"


def test_login_token_expires_after_30_days(client, db):
    from datetime import datetime, timedelta

    from app import models
    from app.security import token_opens_profile

    p = make_profile(client)
    profile = db.get(models.Profile, p["id"])
    assert token_opens_profile(profile, p["access_token"], db)
    row = db.query(models.LoginToken).filter_by(profile_id=p["id"]).first()
    row.created_at = datetime.utcnow() - timedelta(days=31)
    db.commit()
    assert not token_opens_profile(profile, p["access_token"], db)


def test_delete_account_needs_password_when_one_is_set(client, db):
    from app import models
    from app.passwords import hash_password

    p = make_profile(client)
    profile = db.get(models.Profile, p["id"])
    profile.password_hash = hash_password("correct horse battery")
    db.commit()
    res = client.request("DELETE", f"/profile/{p['id']}", json={"confirm": "DELETE"}, headers=auth(p))
    assert res.status_code == 403
    res = client.request("DELETE", f"/profile/{p['id']}",
                         json={"confirm": "DELETE", "password": "correct horse battery"}, headers=auth(p))
    assert res.status_code == 200


def test_pdf_page_cap(monkeypatch):
    import sys
    import types

    import pytest

    from app.nlp.cv_parser import extract_text_from_pdf

    class Page:
        def extract_text(self):
            return "x"

    class FakePDF:
        pages = [Page()] * 11
        def __enter__(self):
            return self
        def __exit__(self, *a):
            return False

    fake = types.SimpleNamespace(open=lambda _: FakePDF())
    monkeypatch.setitem(sys.modules, "pdfplumber", fake)
    with pytest.raises(ValueError, match="more than 10 pages"):
        extract_text_from_pdf(b"%PDF-fake")
