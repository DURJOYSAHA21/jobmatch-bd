"""
LinkedIn search cards only carry title, company and location. The public
job page has the real description and "Employment type", so new LinkedIn
jobs (and old card-only ones, a few per fetch) get it from there.
"""
import asyncio

from app.fetchers import linkedin, manager
from app.job_facts import job_facts
from conftest import models

DETAIL_HTML = """
<section>
  <div class="show-more-less-html__markup">
    <p>Build REST APIs in <strong>Django</strong> and PostgreSQL.</p>
    <ul><li>2+ years of experience</li></ul>
  </div>
  <ul class="description__job-criteria-list">
    <li class="description__job-criteria-item">
      <h3 class="description__job-criteria-subheader">Seniority level</h3>
      <span class="description__job-criteria-text">Mid-Senior level</span>
    </li>
    <li class="description__job-criteria-item">
      <h3 class="description__job-criteria-subheader">Employment type</h3>
      <span class="description__job-criteria-text">Full-time</span>
    </li>
  </ul>
</section>
"""

URL = "https://bd.linkedin.com/jobs/view/backend-developer-at-acme-4494685126"


def test_detail_page_gives_description_and_criteria():
    text = linkedin.parse_linkedin_detail(DETAIL_HTML)
    assert "Build REST APIs in Django and PostgreSQL." in text
    assert "Employment type: Full-time" in text
    assert "Seniority level: Mid-Senior level" in text
    facts = job_facts("Backend Developer", text)
    assert (facts.job_type, facts.min_years) == ("full_time", 2)


def test_page_without_description_gives_nothing():
    assert linkedin.parse_linkedin_detail("<html><body>Sign in</body></html>") == ""


def test_job_id_comes_from_the_url():
    assert linkedin.linkedin_job_id(URL) == "4494685126"
    assert linkedin.linkedin_job_id("https://www.linkedin.com/jobs/view/4494685126/") == "4494685126"
    assert linkedin.linkedin_job_id("https://example.com/jobs/123") is None
    assert linkedin.linkedin_job_id("") is None


def card(title, url):
    return {"title": title, "company": "Acme", "location": "Dhaka", "source_url": url,
            "description": f"{title} · Company: Acme · Location: Dhaka", "source": "linkedin"}


def run_fetch(monkeypatch, db, scraped, pages):
    asked = []

    async def fake_cards():
        return [dict(job) for job in scraped]

    async def fake_details(urls, max_fetches):
        asked.extend(urls)
        return {url: pages[url] for url in urls if url in pages}

    monkeypatch.setattr(manager, "fetch_linkedin_jobs", fake_cards)
    monkeypatch.setattr(manager, "fetch_linkedin_details", fake_details)
    monkeypatch.setattr(manager, "notify_profiles_of_new_jobs", lambda db, jobs: {"emails_sent": 0})
    asyncio.run(manager.fetch_and_store(db, source="linkedin"))
    return asked


def test_new_linkedin_jobs_get_the_full_description(client, db, monkeypatch):
    run_fetch(monkeypatch, db, [card("Backend Developer", URL)], {URL: "Full text. Employment type: Full-time"})
    job = db.query(models.Job).one()
    assert job.description == "Full text. Employment type: Full-time"


def test_card_text_is_kept_when_the_page_fails(client, db, monkeypatch):
    run_fetch(monkeypatch, db, [card("Backend Developer", URL)], {})
    assert "Company: Acme" in db.query(models.Job).one().description


def test_old_card_only_jobs_are_upgraded_and_known_ones_not_refetched(client, db, monkeypatch):
    old_url = "https://bd.linkedin.com/jobs/view/old-role-111111111"
    done_url = "https://bd.linkedin.com/jobs/view/done-role-222222222"
    db.add(models.Job(title="Old Role", company="Acme", location="Dhaka", source_url=old_url,
                      description="Old Role · Company: Acme · Location: Dhaka"))
    db.add(models.Job(title="Done Role", company="Acme", location="Dhaka", source_url=done_url,
                      description="A real description we already have."))
    db.commit()

    asked = run_fetch(monkeypatch, db, [card("Done Role", done_url)], {old_url: "Now with details."})

    assert asked == [old_url]
    db.expire_all()
    assert db.query(models.Job).filter_by(title="Old Role").one().description == "Now with details."


def test_no_database_transaction_is_held_while_pages_download(client, db, monkeypatch):
    """Neon drops a connection left idle that long, and the commit after fails."""
    done_url = "https://bd.linkedin.com/jobs/view/done-role-222222222"
    db.add(models.Job(title="Done Role", company="Acme", location="Dhaka", source_url=done_url,
                      description="A real description we already have."))
    db.commit()
    held = []

    async def fake_cards():
        return [card("Done Role", done_url), card("Backend Developer", URL)]

    async def fake_details(urls, max_fetches):
        held.append(db.in_transaction())
        return {URL: "Full text."}

    monkeypatch.setattr(manager, "fetch_linkedin_jobs", fake_cards)
    monkeypatch.setattr(manager, "fetch_linkedin_details", fake_details)
    monkeypatch.setattr(manager, "notify_profiles_of_new_jobs", lambda db, jobs: {"emails_sent": 0})
    asyncio.run(manager.fetch_and_store(db, source="linkedin"))

    assert held == [False]
    db.expire_all()
    assert db.query(models.Job).filter_by(title="Done Role").one().last_seen_at is not None
    assert db.query(models.Job).filter_by(title="Backend Developer").one().description == "Full text."


def test_failed_fetch_gives_a_readable_error_the_browser_can_see(client, monkeypatch):
    from app.routers import jobs

    async def broken(db, source=None):
        raise RuntimeError("SSL connection has been closed unexpectedly")

    monkeypatch.setattr(jobs, "fetch_and_store", broken)
    monkeypatch.setattr(jobs, "_last_fetch_at", None)
    origin = "http://localhost:5173"
    res = client.post("/jobs/fetch", headers={"Origin": origin})

    assert res.status_code == 502
    assert "try again" in res.json()["detail"]
    assert res.headers.get("access-control-allow-origin") == origin
    assert jobs._last_fetch_at is None  # the visitor may retry straight away
