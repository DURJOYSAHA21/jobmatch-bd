"""Licensed job sources (design doc §6.1): Himalayas, Remote OK, company job boards. No network."""
import asyncio
from datetime import date

import httpx
import pytest

from app import models
from app.fetchers import feeds, manager
from conftest import ADMIN_HEADERS

DESC = "We build REST APIs with Python, Django, PostgreSQL and Docker."


def himalayas_job(**over):
    job = {"title": "Backend Engineer", "companyName": "Acme", "description": f"<p>{DESC}</p>",
           "locationRestrictions": [], "applicationLink": "https://acme.com/apply/1",
           "guid": "https://himalayas.app/companies/acme/jobs/backend-engineer", "expiryDate": 1893456000,
           "pubDate": 1764979200}
    job.update(over)
    return job


@pytest.fixture()
def net(monkeypatch):
    routes: dict[str, httpx.Response] = {}
    seen: list[str] = []

    def handler(request):
        url = str(request.url)
        seen.append(url)
        assert request.headers["user-agent"].startswith("JobMatchBD/1.0")
        return routes.get(url, httpx.Response(404))

    monkeypatch.setattr(feeds, "_transport", httpx.MockTransport(handler))
    monkeypatch.setattr(feeds, "RETRY_DELAY", 0)
    return routes, seen


def run(coro):
    return asyncio.run(coro)


def test_himalayas_keeps_worldwide_and_bangladesh_jobs(net):
    routes, _ = net
    routes["https://himalayas.app/jobs/api?limit=20"] = httpx.Response(200, json={"jobs": [
        himalayas_job(),
        himalayas_job(title="Data Engineer", locationRestrictions=["Bangladesh", "India"]),
        himalayas_job(title="US only", locationRestrictions=["United States"]),
        himalayas_job(title="Sales Manager", description="<p>Sell things to people.</p>"),  # not tech
    ], "nextCursor": None})
    jobs = run(feeds.fetch_himalayas_jobs())
    assert [j["title"] for j in jobs] == ["Backend Engineer", "Data Engineer"]
    job = jobs[0]
    assert job["source"] == "himalayas" and job["company"] == "Acme"
    assert job["apply_url"] == "https://acme.com/apply/1"  # the API's applicationLink, unchanged
    assert job["source_attribution_url"] == "https://himalayas.app/companies/acme/jobs/backend-engineer"
    assert "<p>" not in job["description"] and "Python" in job["description"]
    assert job["deadline"] == date(2030, 1, 1)
    assert job["posted_on"] == date(2025, 12, 6)  # pubDate


def test_himalayas_follows_the_cursor_a_few_pages(net):
    routes, seen = net
    routes["https://himalayas.app/jobs/api?limit=20"] = httpx.Response(200, json={"jobs": [himalayas_job()], "nextCursor": "c2"})
    routes["https://himalayas.app/jobs/api?limit=20&cursor=c2"] = httpx.Response(
        200, json={"jobs": [himalayas_job(title="Frontend Engineer")], "nextCursor": None})
    assert len(run(feeds.fetch_himalayas_jobs())) == 2
    assert len(seen) == 2


def test_remoteok_skips_the_legal_notice_and_keeps_worldwide_jobs(net):
    routes, _ = net
    routes["https://remoteok.com/api"] = httpx.Response(200, json=[
        {"legal": "API Terms of Service: Please link back..."},
        {"id": "1", "position": "Python Developer", "company": "Beta", "description": DESC, "location": "Worldwide",
         "url": "https://remoteOK.com/remote-jobs/1", "apply_url": "https://remoteOK.com/l/1", "date": "2026-12-05T09:40:03+00:00"},
        {"id": "2", "position": "Python Developer", "company": "Gamma", "description": DESC, "location": "US Only",
         "url": "https://remoteOK.com/remote-jobs/2", "apply_url": "https://remoteOK.com/l/2"},
    ])
    jobs = run(feeds.fetch_remoteok_jobs())
    assert [j["company"] for j in jobs] == ["Beta"]
    assert jobs[0]["source"] == "remoteok" and jobs[0]["source_attribution_url"] == "https://remoteOK.com/remote-jobs/1"
    assert jobs[0]["apply_url"] == "https://remoteOK.com/l/1"
    assert jobs[0]["posted_on"] == date(2026, 12, 5)


def test_company_boards_greenhouse_lever_ashby(net):
    routes, _ = net
    routes["https://boards-api.greenhouse.io/v1/boards/acme/jobs?content=true"] = httpx.Response(200, json={"jobs": [
        {"title": "SRE", "location": {"name": "Remote"}, "content": "&lt;p&gt;" + DESC + "&lt;/p&gt;",
         "absolute_url": "https://job-boards.greenhouse.io/acme/jobs/1"},
        {"title": "Office Manager", "location": {"name": "Berlin"}, "content": DESC, "absolute_url": "https://x/2"},
    ]})
    routes["https://api.lever.co/v0/postings/beta?mode=json"] = httpx.Response(200, json=[
        {"text": "Backend Dev", "categories": {"location": "Dhaka, Bangladesh"}, "descriptionPlain": DESC,
         "hostedUrl": "https://jobs.lever.co/beta/1", "applyUrl": "https://jobs.lever.co/beta/1/apply"},
    ])
    routes["https://api.ashbyhq.com/posting-api/job-board/gamma"] = httpx.Response(200, json={"jobs": [
        {"title": "ML Engineer", "location": "Anywhere", "isRemote": True, "isListed": True, "descriptionPlain": DESC,
         "jobUrl": "https://jobs.ashbyhq.com/gamma/1", "applyUrl": "https://jobs.ashbyhq.com/gamma/1/application"},
        {"title": "Hidden", "location": "Anywhere", "isRemote": True, "isListed": False, "descriptionPlain": DESC,
         "jobUrl": "u", "applyUrl": "u"},
    ]})
    boards = [models.CompanyBoard(kind="greenhouse", slug="acme", company="Acme"),
              models.CompanyBoard(kind="lever", slug="beta", company="Beta"),
              models.CompanyBoard(kind="ashby", slug="gamma", company="Gamma")]
    jobs = run(feeds.fetch_board_jobs(boards))
    assert [(j["title"], j["source"]) for j in jobs] == [
        ("SRE", "greenhouse:acme"), ("Backend Dev", "lever:beta"), ("ML Engineer", "ashby:gamma")]
    assert jobs[0]["apply_url"] == "https://job-boards.greenhouse.io/acme/jobs/1" and "&lt;" not in jobs[0]["description"]
    assert jobs[1]["apply_url"] == "https://jobs.lever.co/beta/1/apply"
    assert jobs[2]["source_url"] == "https://jobs.ashbyhq.com/gamma/1"


def test_a_failing_board_does_not_stop_the_others(net):
    routes, _ = net
    routes["https://api.lever.co/v0/postings/beta?mode=json"] = httpx.Response(200, json=[
        {"text": "Backend Dev", "categories": {"location": "Remote"}, "descriptionPlain": DESC,
         "hostedUrl": "https://jobs.lever.co/beta/1", "applyUrl": "https://jobs.lever.co/beta/1/apply"}])
    boards = [models.CompanyBoard(kind="greenhouse", slug="gone", company="Gone"),
              models.CompanyBoard(kind="lever", slug="beta", company="Beta")]
    assert [j["title"] for j in run(feeds.fetch_board_jobs(boards))] == ["Backend Dev"]


def test_new_sources_are_stored_with_apply_and_attribution_links(client, db, net, monkeypatch):
    async def fake():
        return [{"title": "Backend Engineer", "company": "Acme", "description": DESC, "location": "Remote",
                 "source_url": "https://himalayas.app/j/1", "apply_url": "https://acme.com/apply",
                 "source_attribution_url": "https://himalayas.app/j/1", "source": "himalayas", "deadline": None}]

    monkeypatch.setattr(manager, "fetch_himalayas_jobs", fake)
    result = run(manager.fetch_and_store(db, source="himalayas"))
    assert result["sources"]["himalayas"]["new"] == 1
    job = db.query(models.Job).filter_by(source="himalayas").one()
    assert job.apply_url == "https://acme.com/apply" and job.source_attribution_url == "https://himalayas.app/j/1"


def test_the_job_api_shows_source_and_links(seeded_client, db):
    db.add(models.Job(title="T", company="C", description=DESC, location="Remote", source="remoteok",
                      source_url="https://remoteOK.com/remote-jobs/1", apply_url="https://remoteOK.com/l/1",
                      source_attribution_url="https://remoteOK.com/remote-jobs/1"))
    db.commit()
    job = next(j for j in seeded_client.get("/jobs?limit=100").json() if j["source"] == "remoteok")
    assert job["apply_url"] == "https://remoteOK.com/l/1"
    assert job["source_attribution_url"] == "https://remoteOK.com/remote-jobs/1"


def test_admin_manages_company_boards(client):
    assert client.post("/jobs/boards", json={"kind": "lever", "slug": "beta", "company": "Beta"}).status_code == 403
    res = client.post("/jobs/boards", json={"kind": "lever", "slug": "beta", "company": "Beta"}, headers=ADMIN_HEADERS)
    assert res.status_code == 201, res.text
    assert client.post("/jobs/boards", json={"kind": "lever", "slug": "beta", "company": "Beta"},
                       headers=ADMIN_HEADERS).status_code == 409
    assert client.post("/jobs/boards", json={"kind": "workday", "slug": "x", "company": "X"},
                       headers=ADMIN_HEADERS).status_code == 422
    assert client.post("/jobs/boards", json={"kind": "lever", "slug": "../x", "company": "X"},
                       headers=ADMIN_HEADERS).status_code == 422
    boards = client.get("/jobs/boards", headers=ADMIN_HEADERS).json()
    assert [b["slug"] for b in boards] == ["beta"]
    assert client.delete(f"/jobs/boards/{boards[0]['id']}", headers=ADMIN_HEADERS).status_code == 200
    assert client.get("/jobs/boards", headers=ADMIN_HEADERS).json() == []


def test_the_worker_schedules_the_new_sources(monkeypatch):
    from app import worker

    names = list(worker._schedule())
    # One run for the three feeds, so users get at most one alert email for them a day.
    assert "feeds" in names and names[-1] == "maintenance"


def test_himalayas_cursor_is_url_encoded(net):
    routes, seen = net
    routes["https://himalayas.app/jobs/api?limit=20"] = httpx.Response(200, json={"jobs": [], "nextCursor": "a b&c=1"})
    routes["https://himalayas.app/jobs/api?limit=20&cursor=a%20b%26c%3D1"] = httpx.Response(200, json={"jobs": []})
    run(feeds.fetch_himalayas_jobs())
    assert seen[-1] == "https://himalayas.app/jobs/api?limit=20&cursor=a%20b%26c%3D1"
