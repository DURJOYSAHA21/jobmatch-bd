"""CV import: PDF/DOCX text, AI structuring only with consent and quota, raw-text fallback."""
import io

import pytest

from app import llm, models
from conftest import make_profile
from test_cvdoc import sample


def pdf_bytes(lines) -> bytes:
    """A minimal one-page PDF with text (no extra libraries)."""
    content = "BT /F1 12 Tf 50 750 Td 16 TL " + " ".join(f"({l}) Tj T*" for l in lines) + " ET"
    objs = [
        "<< /Type /Catalog /Pages 2 0 R >>",
        "<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        "<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Contents 4 0 R /Resources << /Font << /F1 5 0 R >> >> >>",
        f"<< /Length {len(content)} >>\nstream\n{content}\nendstream",
        "<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
    ]
    out, offs = b"%PDF-1.4\n", []
    for i, o in enumerate(objs, 1):
        offs.append(len(out))
        out += f"{i} 0 obj\n{o}\nendobj\n".encode()
    x = len(out)
    out += f"xref\n0 {len(objs) + 1}\n0000000000 65535 f \n".encode()
    out += b"".join(f"{o:010d} 00000 n \n".encode() for o in offs)
    out += f"trailer\n<< /Size {len(objs) + 1} /Root 1 0 R >>\nstartxref\n{x}\n%%EOF\n".encode()
    return out


def docx_bytes(paragraphs) -> bytes:
    import docx

    document = docx.Document()
    for p in paragraphs:
        document.add_paragraph(p)
    table = document.add_table(rows=1, cols=1)
    table.cell(0, 0).text = "Skills: Python, SQL"
    buf = io.BytesIO()
    document.save(buf)
    return buf.getvalue()


DOCX = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"


def auth(p):
    return {"X-Profile-Token": p["access_token"]}


def upload(client, p, data, name="cv.docx", ctype=DOCX):
    return client.post(f"/cv/{p['id']}/import", files={"file": (name, data, ctype)}, headers=auth(p))


@pytest.fixture()
def ai(monkeypatch):
    """AI switched on with a fake model; `calls` counts requests."""
    calls = []
    monkeypatch.setattr(llm, "available", lambda: True)

    def fake_chat_json(system, user):
        calls.append(user)
        assert "Asha Rahman" in user  # the CV text is sent
        return sample()

    monkeypatch.setattr(llm, "chat_json", fake_chat_json)
    return calls


def consent(client, p):
    assert client.post(f"/cv/{p['id']}/ai-consent", headers=auth(p)).status_code == 200


def test_docx_import_without_ai_falls_back_to_raw_text(seeded_client):
    p = make_profile(seeded_client)
    res = upload(seeded_client, p, docx_bytes(["Asha Rahman", "Backend developer"]))
    assert res.status_code == 200, res.text
    body = res.json()
    assert body["ai_used"] is False and body["reason"] == "no_ai"
    text = body["data"]["sections"][0]["items"][0]["text"]
    assert "Asha Rahman" in text and "Skills: Python, SQL" in text  # table cells too


def test_pdf_import(seeded_client):
    p = make_profile(seeded_client)
    res = upload(seeded_client, p, pdf_bytes(["Asha Rahman", "Python developer"]), name="cv.pdf", ctype="application/pdf")
    assert res.status_code == 200
    assert "Python developer" in res.json()["data"]["sections"][0]["items"][0]["text"]


def test_bad_files_are_400(seeded_client):
    p = make_profile(seeded_client)
    assert upload(seeded_client, p, b"hello", name="cv.txt", ctype="text/plain").status_code == 400
    assert upload(seeded_client, p, b"PK\x03\x04 not really a docx").status_code == 400
    assert upload(seeded_client, p, pdf_bytes([]), name="cv.pdf", ctype="application/pdf").status_code == 400


def test_no_ai_without_consent(seeded_client, ai, db):
    p = make_profile(seeded_client)
    body = upload(seeded_client, p, docx_bytes(["Asha Rahman"])).json()
    assert body["reason"] == "no_consent" and ai == []
    assert db.query(models.AIUsage).count() == 0


def test_ai_import_with_consent(seeded_client, ai, db):
    p = make_profile(seeded_client)
    consent(seeded_client, p)
    body = upload(seeded_client, p, docx_bytes(["Asha Rahman"])).json()
    assert body["ai_used"] is True and body["reason"] == ""
    assert body["data"]["header"]["name"] == "Asha Rahman"
    assert db.query(models.AIUsage).filter_by(profile_id=p["id"], kind="import").count() == 1
    profile = seeded_client.get(f"/profile/{p['id']}", headers=auth(p)).json()
    assert profile["ai_consent_at"] and profile["skills"] != "Python, SQL, Docker, Git"  # a draft is not saved


def test_third_ai_import_in_a_day_hits_the_quota(seeded_client, ai):
    p = make_profile(seeded_client)
    consent(seeded_client, p)
    assert [upload(seeded_client, p, docx_bytes(["Asha Rahman"])).json()["reason"] for _ in range(3)] == ["", "", "quota"]
    assert len(ai) == 2


def test_global_cap(seeded_client, ai, monkeypatch):
    from app.routers import cv

    monkeypatch.setattr(cv, "AI_GLOBAL_DAILY_CAP", 0)
    p = make_profile(seeded_client)
    consent(seeded_client, p)
    assert upload(seeded_client, p, docx_bytes(["Asha Rahman"])).json()["reason"] == "quota"


@pytest.mark.parametrize("failure", ["raise", "bad_shape"])
def test_ai_failure_falls_back_and_costs_nothing(seeded_client, monkeypatch, db, failure):
    monkeypatch.setattr(llm, "available", lambda: True)

    def broken(system, user):
        if failure == "raise":
            raise llm.Unavailable("timeout")
        return {"header": "nope", "sections": "nope"}  # nothing usable

    monkeypatch.setattr(llm, "chat_json", broken)
    p = make_profile(seeded_client)
    consent(seeded_client, p)
    body = upload(seeded_client, p, docx_bytes(["Asha Rahman"])).json()
    assert body["ai_used"] is False and body["reason"] == "ai_failed"
    assert db.query(models.AIUsage).count() == 0


def test_chat_json_without_a_key_is_unavailable(monkeypatch):
    monkeypatch.setattr(llm, "LLM_API_KEY", "")
    assert llm.available() is False
    with pytest.raises(llm.Unavailable):
        llm.chat_json("system", "user")


def test_profile_says_whether_ai_is_available(seeded_client, monkeypatch):
    p = make_profile(seeded_client)
    assert seeded_client.get(f"/profile/{p['id']}", headers=auth(p)).json()["ai_available"] is False


def test_zip_bomb_docx_is_refused(seeded_client):
    import zipfile

    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("[Content_Types].xml", "<Types/>")
        z.writestr("word/document.xml", "<w>" + "A" * 30_000_000 + "</w>")  # 30 MB that compresses to ~30 KB
    p = make_profile(seeded_client)
    res = upload(seeded_client, p, buf.getvalue())
    assert res.status_code == 400
    assert "unpacked" in res.json()["detail"]  # refused before python-docx inflates it


def test_import_does_not_block_the_event_loop():
    """pdfplumber, python-docx and the 30 s LLM call are blocking: the route must run in the thread pool."""
    import inspect

    from app.routers import cv

    assert not inspect.iscoroutinefunction(cv.import_cv)


def test_structure_accepts_small_slips_in_the_answer(monkeypatch):
    """A model answer with nulls, numbers, lists, unknown types or extra keys is fixed, not thrown away."""
    from app import cvimport

    monkeypatch.setattr(llm, "chat_json", lambda system, user: {
        "header": {"name": "Asha Rahman", "email": None, "links": None, "website": "x.dev"},
        "sections": [
            {"type": "Research papers", "items": [{"title": "Paper", "end": 2026, "bullets": None, "id": 3}]},
            {"type": "Experience", "heading": None,
             "items": [{"title": "Dev", "bullets": ["a" * 400] + ["b"] * 30}, "Freelance work"]},
            {"type": "skills", "items": [{"title": "Languages", "text": ["Python", "SQL"]}]},
            "junk",
        ],
    })
    data = cvimport.structure("Asha Rahman")
    assert data.header.name == "Asha Rahman" and data.header.email == "" and data.header.links == []
    research, experience, skills = data.sections
    assert (research.type, research.heading) == ("custom", "Research papers")
    assert research.items[0].end == "2026" and research.items[0].bullets == []
    assert (experience.type, experience.heading) == ("experience", "Experience")
    assert len(experience.items[0].bullets) == 20 and len(experience.items[0].bullets[0]) == 300
    assert experience.items[1].text == "Freelance work"
    assert skills.items[0].text == "Python, SQL"


def test_structure_with_nothing_usable_is_unavailable(monkeypatch):
    from app import cvimport

    monkeypatch.setattr(llm, "chat_json", lambda system, user: {"sections": []})
    with pytest.raises(llm.Unavailable):
        cvimport.structure("Asha Rahman")


def test_ai_failure_is_logged_without_the_cv(seeded_client, monkeypatch, caplog):
    monkeypatch.setattr(llm, "available", lambda: True)

    def broken(system, user):
        raise llm.Unavailable("HTTP 401")

    monkeypatch.setattr(llm, "chat_json", broken)
    p = make_profile(seeded_client)
    consent(seeded_client, p)
    with caplog.at_level("WARNING"):
        upload(seeded_client, p, docx_bytes(["Asha Rahman"]))
    assert "AI import failed (provider): HTTP 401" in caplog.text
    assert "Asha Rahman" not in caplog.text


def test_import_sorts_by_rules_without_ai(seeded_client, ai, db):
    """A CV with headings is sorted by rules: no AI call, no quota used, even with consent."""
    from test_cvparse import SAMPLE

    p = make_profile(seeded_client)
    consent(seeded_client, p)
    body = upload(seeded_client, p, docx_bytes(SAMPLE.splitlines())).json()
    assert body["ai_used"] is False and body["reason"] == "rules"
    assert [s["heading"] for s in body["data"]["sections"]][:2] == ["Summary", "Projects"]
    assert ai == [] and db.query(models.AIUsage).count() == 0


def test_file_without_headings_still_goes_to_ai(seeded_client, ai):
    p = make_profile(seeded_client)
    consent(seeded_client, p)
    body = upload(seeded_client, p, docx_bytes(["Asha Rahman", "I build web apps in Python."])).json()
    assert body["ai_used"] is True and len(ai) == 1
