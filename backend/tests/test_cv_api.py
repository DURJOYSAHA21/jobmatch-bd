"""CV documents API: owner-only CRUD; the base CV fills the profile."""
from conftest import make_profile
from test_cvdoc import sample


def auth(p):
    return {"X-Profile-Token": p["access_token"]}


def create(client, p, kind="base", **extra):
    body = {"title": "My CV", "data": sample(), "template": "classic", "kind": kind, **extra}
    return client.post(f"/cv/{p['id']}/documents", json=body, headers=auth(p))


def test_create_list_get_update_delete(seeded_client):
    p = make_profile(seeded_client)
    res = create(seeded_client, p)
    assert res.status_code == 201, res.text
    doc = res.json()
    assert doc["kind"] == "base" and doc["data"]["header"]["name"] == "Asha Rahman"
    listed = seeded_client.get(f"/cv/{p['id']}/documents", headers=auth(p)).json()
    assert [d["id"] for d in listed] == [doc["id"]] and "data" not in listed[0]
    url = f"/cv/{p['id']}/documents/{doc['id']}"
    assert seeded_client.get(url, headers=auth(p)).json()["title"] == "My CV"
    data = sample()
    data["header"]["headline"] = "Python developer"
    updated = seeded_client.put(url, json={"data": data, "template": "modern", "title": "CV 2"}, headers=auth(p)).json()
    assert updated["template"] == "modern" and updated["title"] == "CV 2"
    assert updated["data"]["header"]["headline"] == "Python developer"
    assert seeded_client.delete(url, headers=auth(p)).status_code == 200
    assert seeded_client.get(url, headers=auth(p)).status_code == 404


def test_only_one_base_cv(seeded_client):
    p = make_profile(seeded_client)
    assert create(seeded_client, p).status_code == 201
    assert create(seeded_client, p).status_code == 409


def test_at_most_20_tailored(seeded_client):
    p = make_profile(seeded_client)
    for _ in range(20):
        assert create(seeded_client, p, kind="tailored").status_code == 201
    assert create(seeded_client, p, kind="tailored").status_code == 409


def test_someone_elses_document_is_404(seeded_client):
    owner = make_profile(seeded_client)
    other = make_profile(seeded_client)
    doc = create(seeded_client, owner).json()
    # The other user's own profile id with the owner's document id.
    url = f"/cv/{other['id']}/documents/{doc['id']}"
    assert seeded_client.get(url, headers=auth(other)).status_code == 404
    assert seeded_client.put(url, json={"data": sample()}, headers=auth(other)).status_code == 404
    assert seeded_client.delete(url, headers=auth(other)).status_code == 404
    # And the owner's path with the wrong token.
    assert seeded_client.get(f"/cv/{owner['id']}/documents/{doc['id']}", headers=auth(other)).status_code == 403
    assert seeded_client.get(f"/cv/{owner['id']}/documents").status_code == 403


def test_saving_the_base_cv_updates_profile_and_matches(seeded_client):
    p = make_profile(seeded_client, skills="Excel")
    before = seeded_client.get(f"/match/{p['id']}", headers=auth(p)).json()
    create(seeded_client, p)
    profile = seeded_client.get(f"/profile/{p['id']}", headers=auth(p)).json()
    assert profile["skills"] == "Python, SQL, Docker, Git"
    after = seeded_client.get(f"/match/{p['id']}", headers=auth(p)).json()
    assert before != after


def test_tailored_cv_never_touches_the_profile(seeded_client):
    p = make_profile(seeded_client, skills="Excel")
    create(seeded_client, p, kind="tailored")
    assert seeded_client.get(f"/profile/{p['id']}", headers=auth(p)).json()["skills"] == "Excel"


def test_invalid_or_oversized_cv_is_422(seeded_client):
    p = make_profile(seeded_client)
    data = sample()
    data["sections"][0]["type"] = "hobbies"
    assert create(seeded_client, p, data=data).status_code == 422
    data = sample()
    data["sections"][1]["items"][0]["bullets"] = ["x" * 100] * 21
    assert create(seeded_client, p, data=data).status_code == 422
    assert create(seeded_client, p, template="comic-sans").status_code == 422


def test_blank_draft_from_profile(seeded_client):
    p = make_profile(seeded_client, skills="Python, SQL")
    draft = seeded_client.post(f"/cv/{p['id']}/blank", headers=auth(p)).json()
    assert draft["sections"][-1]["items"][0]["text"] == "Python, SQL"
    assert seeded_client.get(f"/cv/{p['id']}/documents", headers=auth(p)).json() == []  # not saved


def test_a_cv_over_200k_characters_is_refused(seeded_client):
    p = make_profile(seeded_client)
    data = sample()
    data["sections"] = [
        {"id": f"s{i}", "type": "custom", "heading": "x", "visible": True, "items": [{"text": "y" * 5000}] * 2}
        for i in range(25)
    ]  # each field is within its limit, the whole is ~250k
    assert create(seeded_client, p, data=data).status_code == 422


# --- PDF and Word downloads ------------------------------------------------------


def test_download_pdf_and_docx(seeded_client):
    p = make_profile(seeded_client)
    doc = create(seeded_client, p).json()
    url = f"/cv/{p['id']}/documents/{doc['id']}"
    res = seeded_client.get(f"{url}/pdf", headers=auth(p))
    assert res.status_code == 200 and res.headers["content-type"] == "application/pdf"
    assert res.content.startswith(b"%PDF") and 'attachment; filename="My CV.pdf"' == res.headers["content-disposition"]
    res = seeded_client.get(f"{url}/docx", headers=auth(p))
    assert res.status_code == 200 and res.content.startswith(b"PK")
    assert res.headers["content-type"].startswith("application/vnd.openxmlformats-officedocument")
    assert res.headers["content-disposition"].endswith('.docx"')


def test_download_uses_the_saved_template(seeded_client, monkeypatch):
    from app.render import pdf

    seen = []
    monkeypatch.setattr(pdf, "render_pdf", lambda data, template: seen.append(template) or b"%PDF-fake")
    p = make_profile(seeded_client)
    doc = create(seeded_client, p, template="compact").json()
    assert doc["template"] == "compact"
    seeded_client.get(f"/cv/{p['id']}/documents/{doc['id']}/pdf", headers=auth(p))
    assert seen == ["compact"]


def test_only_the_owner_can_download(seeded_client):
    owner, other = make_profile(seeded_client), make_profile(seeded_client)
    doc = create(seeded_client, owner).json()
    for fmt in ("pdf", "docx"):
        res = seeded_client.get(f"/cv/{owner['id']}/documents/{doc['id']}/{fmt}", headers=auth(other))
        assert res.status_code == 403


def test_download_of_an_unknown_document_is_404(seeded_client):
    p = make_profile(seeded_client)
    assert seeded_client.get(f"/cv/{p['id']}/documents/99999/pdf", headers=auth(p)).status_code == 404


def test_download_filename_is_safe(seeded_client):
    p = make_profile(seeded_client)
    doc = create(seeded_client, p, title='a"b/c\\d\r\nä;x').json()
    res = seeded_client.get(f"/cv/{p['id']}/documents/{doc['id']}/pdf", headers=auth(p))
    assert res.headers["content-disposition"] == 'attachment; filename="a b c d x.pdf"'
    doc = create(seeded_client, p, kind="tailored", title="ä").json()
    res = seeded_client.get(f"/cv/{p['id']}/documents/{doc['id']}/docx", headers=auth(p))
    assert res.headers["content-disposition"] == 'attachment; filename="cv.docx"'


def test_a_render_failure_is_a_clear_error(seeded_client, monkeypatch):
    from app.render import pdf

    def busy(data, template):
        raise pdf.RenderBusy("Too many CVs are being made right now.")

    monkeypatch.setattr(pdf, "render_pdf", busy)
    p = make_profile(seeded_client)
    doc = create(seeded_client, p).json()
    res = seeded_client.get(f"/cv/{p['id']}/documents/{doc['id']}/pdf", headers=auth(p))
    assert res.status_code == 503 and "Too many" in res.json()["detail"]
