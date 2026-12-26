"""Job titles, companies and places as sources send them, made fit to show and compare."""
import asyncio

from app import insights, jobclean, models
from app.fetchers import manager


def test_entities_styled_letters_and_labels_are_cleaned():
    assert jobclean.clean_title("IT Operator (Digital Marketing &#038; IT Support)") == \
        "IT Operator (Digital Marketing & IT Support)"
    assert jobclean.clean_title("&amp;#038; double") == "& double"
    assert jobclean.clean_title("𝗛𝗶𝗿𝗶𝗻𝗴: 𝗔𝗜 𝗧𝗲𝗰𝗵 𝗟𝗲𝗮𝗱") == "Hiring: AI Tech Lead"
    assert jobclean.clean_title("Job Title: Junior Software Engineer") == "Junior Software Engineer"
    assert jobclean.clean_title("  Backend   Engineer ") == "Backend Engineer"


def test_company_spellings_compare_equal():
    assert jobclean.company_key("Sefbee Tech Limited") == jobclean.company_key("SefBee Tech")
    assert jobclean.company_key("Sunset Kuakata Hotel & Resort PLC") == \
        jobclean.company_key("Sunset Kuakata Hotel and Resort")
    assert jobclean.company_key("Acme") != jobclean.company_key("Acme Labs")


def test_the_same_job_under_two_company_spellings_is_stored_once(client, db, monkeypatch):
    async def fake():
        base = {"description": "Python and Docker.", "location": "Dhaka", "source": "jsearch", "deadline": None}
        return [{**base, "title": "Cloud &amp; DevOps Architect", "company": "Sefbee Tech Limited"},
                {**base, "title": "Cloud & DevOps Architect", "company": "SefBee Tech"}]

    monkeypatch.setattr(manager, "fetch_jsearch_jobs", fake)
    asyncio.run(manager.fetch_and_store(db, source="jsearch"))
    jobs = db.query(models.Job).filter_by(source="jsearch").all()
    assert [j.title for j in jobs] == ["Cloud & DevOps Architect"]


def test_jobs_stored_before_cleaning_are_shown_clean(client, db):
    db.add(models.Job(title="Job Title: Web &#038; App Dev", company="Acme &amp; Co", description="Python",
                      location="Dhaka"))
    db.commit()
    job = next(j for j in client.get("/jobs?limit=100").json() if j["company"].startswith("Acme"))
    assert (job["title"], job["company"]) == ("Web & App Dev", "Acme & Co")


def test_a_long_remote_country_list_is_one_place_in_insights():
    assert insights._city("Remote (Albania, Algeria, Angola, Argentina)") == "Remote"
    assert insights._city("Remote (Worldwide)") == "Remote (Worldwide)"
    assert insights._city("Sylhet, Bangladesh") == "Sylhet"
