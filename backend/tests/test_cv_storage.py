"""The uploaded CV is saved in the database, and only its owner can get it back."""
import pytest

from app.routers import profile as profile_router
from conftest import make_profile, models


def auth(profile):
    return {"X-Profile-Token": profile["access_token"]}


def make_pdf(text: str) -> bytes:
    """A minimal one-page PDF with `text` on it, readable by pdfplumber."""
    stream = f"BT /F1 12 Tf 72 720 Td ({text}) Tj ET".encode()
    objects = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] "
        b"/Contents 4 0 R /Resources << /Font << /F1 5 0 R >> >> >>",
        b"<< /Length %d >>\nstream\n" % len(stream) + stream + b"\nendstream",
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
    ]
    out = bytearray(b"%PDF-1.4\n")
    offsets = []
    for i, body in enumerate(objects, start=1):
        offsets.append(len(out))
        out += b"%d 0 obj\n" % i + body + b"\nendobj\n"
    xref = len(out)
    out += b"xref\n0 %d\n0000000000 65535 f \n" % (len(objects) + 1)
    out += b"".join(b"%010d 00000 n \n" % o for o in offsets)
    out += b"trailer\n<< /Size %d /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF\n" % (len(objects) + 1, xref)
    return bytes(out)


CV = make_pdf("Skills: Python, Django, Docker. BSc in CSE")


def upload(client, profile, data=CV, name="My CV.pdf", ctype="application/pdf"):
    return client.post(
        f"/profile/{profile['id']}/cv", files={"file": (name, data, ctype)}, headers=auth(profile)
    )


@pytest.fixture()
def alice(client):
    return make_profile(client, name="Alice", skills="")


def test_upload_saves_the_cv(client, alice, db):
    res = upload(client, alice)
    assert res.status_code == 200, res.text
    assert "Python" in res.json()["skills"]

    info = client.get(f"/profile/{alice['id']}", headers=auth(alice)).json()["cv"]
    assert info["filename"] == "My CV.pdf"
    assert info["size_bytes"] == len(CV)

    stored = db.query(models.CVFile).filter_by(profile_id=alice["id"]).one()
    assert stored.content == CV
    assert "Django" in stored.text


def test_owner_can_download_it(client, alice):
    upload(client, alice)
    res = client.get(f"/profile/{alice['id']}/cv", headers=auth(alice))
    assert res.status_code == 200
    assert res.content == CV
    assert res.headers["content-type"] == "application/pdf"
    assert 'filename="My CV.pdf"' in res.headers["content-disposition"]
    assert "no-store" in res.headers["cache-control"]


def test_profile_never_includes_the_file_itself(client, alice):
    upload(client, alice)
    cv = client.get(f"/profile/{alice['id']}", headers=auth(alice)).json()["cv"]
    assert set(cv) == {"filename", "size_bytes", "uploaded_at"}


@pytest.mark.parametrize("headers", [{}, {"X-Profile-Token": "guess"}])
def test_others_cannot_download_or_delete_it(client, alice, headers):
    upload(client, alice)
    assert client.get(f"/profile/{alice['id']}/cv", headers=headers).status_code == 403
    assert client.delete(f"/profile/{alice['id']}/cv", headers=headers).status_code == 403
    bob = make_profile(client, name="Bob")
    assert client.get(f"/profile/{alice['id']}/cv", headers=auth(bob)).status_code == 403
    assert client.get(f"/profile/{alice['id']}/cv", headers=auth(alice)).status_code == 200


def test_new_upload_replaces_the_old_one(client, alice, db):
    upload(client, alice)
    second = make_pdf("Skills: Java, Spring")
    upload(client, alice, data=second, name="new.pdf")
    rows = db.query(models.CVFile).filter_by(profile_id=alice["id"]).all()
    assert len(rows) == 1
    assert rows[0].content == second
    assert client.get(f"/profile/{alice['id']}/cv", headers=auth(alice)).content == second


def test_delete_removes_the_file_but_keeps_skills(client, alice):
    upload(client, alice)
    assert client.delete(f"/profile/{alice['id']}/cv", headers=auth(alice)).status_code == 200
    assert client.get(f"/profile/{alice['id']}/cv", headers=auth(alice)).status_code == 404
    data = client.get(f"/profile/{alice['id']}", headers=auth(alice)).json()
    assert data["cv"] is None
    assert "Python" in data["skills"]
    # Deleting again is harmless.
    assert client.delete(f"/profile/{alice['id']}/cv", headers=auth(alice)).status_code == 200


def test_download_without_a_cv_is_404(client, alice):
    assert client.get(f"/profile/{alice['id']}/cv", headers=auth(alice)).status_code == 404


def test_too_large_is_refused_and_not_saved(client, alice, monkeypatch):
    monkeypatch.setattr(profile_router, "MAX_CV_MB", len(CV) / 1024 / 1024 / 2)
    res = upload(client, alice)
    assert res.status_code == 413
    assert client.get(f"/profile/{alice['id']}", headers=auth(alice)).json()["cv"] is None


@pytest.mark.parametrize("data", [b"not a pdf at all", b"", b"MZ\x90\x00 pretending"])
def test_files_that_are_not_pdfs_are_refused(client, alice, data):
    assert upload(client, alice, data=data).status_code == 400


def test_a_broken_pdf_is_a_400_not_a_crash(client, alice):
    res = upload(client, alice, data=b"%PDF-1.4 but then garbage")
    assert res.status_code == 400
    assert "Couldn't read" in res.json()["detail"]


@pytest.mark.parametrize(
    "name, expected",
    [
        ('evil"\r\nX-Header: 1.pdf', "evil___X-Header_ 1.pdf"),
        ("../../etc/passwd", "passwd.pdf"),
        ("C:\\Users\\me\\cv.pdf", "cv.pdf"),
        ("সিভি.pdf", "____.pdf"),  # 4 Bengali code points
        ("", "cv.pdf"),
    ],
)
def test_filenames_are_made_safe(name, expected):
    assert profile_router._safe_filename(name) == expected


def test_cv_is_there_on_a_second_device_after_google_sign_in(client, monkeypatch):
    from app.routers import auth as auth_router

    monkeypatch.setattr(auth_router, "GOOGLE_CLIENT_ID", "x")
    monkeypatch.setattr(
        auth_router, "verify_google_credential",
        lambda c: {"sub": "g1", "email": "a@gmail.com", "email_verified": True},
    )
    laptop = client.post("/auth/google", json={"credential": "t"}).json()
    upload(client, laptop)
    phone = client.post("/auth/google", json={"credential": "t"}).json()
    assert phone["cv"]["filename"] == "My CV.pdf"
    assert client.get(f"/profile/{phone['id']}/cv", headers=auth(phone)).content == CV


# ── Total storage cap: anonymous profiles must not be able to fill the database ──

def test_uploads_stop_when_total_cv_storage_is_full(client, alice, monkeypatch):
    upload(client, alice)
    # Room for one CV only: a second profile's upload is refused, nothing saved.
    monkeypatch.setattr(profile_router, "MAX_TOTAL_CV_MB", len(CV) * 1.5 / 1024 / 1024)
    bob = make_profile(client, name="Bob")
    res = upload(client, bob)
    assert res.status_code == 507
    assert "storage is full" in res.json()["detail"]
    assert client.get(f"/profile/{bob['id']}", headers=auth(bob)).json()["cv"] is None


def test_replacing_your_own_cv_does_not_count_the_old_one(client, alice, monkeypatch):
    upload(client, alice)
    monkeypatch.setattr(profile_router, "MAX_TOTAL_CV_MB", len(CV) * 1.5 / 1024 / 1024)
    assert upload(client, alice).status_code == 200


def test_upload_fills_an_empty_name_and_location_from_the_cv(client, db):
    from test_cv_import import pdf_bytes

    p = make_profile(client, name="", location="")
    cv = pdf_bytes(["Rahim Ahmed", "rahim@example.com | Dhaka, Bangladesh", "Skills", "Python, Django"])
    res = upload(client, p, data=cv)
    assert res.status_code == 200
    assert res.json()["name_guess"] == "Rahim Ahmed" and res.json()["location_guess"] == "Dhaka, Bangladesh"
    row = db.get(models.Profile, p["id"])
    db.refresh(row)
    assert (row.name, row.location) == ("Rahim Ahmed", "Dhaka, Bangladesh")


def test_upload_keeps_what_the_profile_already_says(client, db):
    from test_cv_import import pdf_bytes

    p = make_profile(client, name="Asha", location="Chattogram")
    upload(client, p, data=pdf_bytes(["Rahim Ahmed", "rahim@example.com | Dhaka, Bangladesh"]))
    row = db.get(models.Profile, p["id"])
    db.refresh(row)
    assert (row.name, row.location) == ("Asha", "Chattogram")


@pytest.mark.parametrize("first_line", ["CURRICULUM VITAE", "Resume", "Software engineer with 3 years of Python and Django"])
def test_a_title_or_sentence_is_not_taken_as_the_name(first_line):
    assert profile_router._contact_guesses(f"{first_line}\nme@example.com | Dhaka, Bangladesh")[0] == ""
