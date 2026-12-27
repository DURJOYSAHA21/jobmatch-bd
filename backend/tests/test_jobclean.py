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


def test_job_board_titles_name_the_employer():
    cases = {
        "Full Stack Software Engineer (SaaS) - For Renessa Info Systems Limited - Job ID : 1566823":
            ("Full Stack Software Engineer (SaaS)", "Renessa Info Systems Limited"),
        "Senior Manager - Card Management System (IT) - (For Prime Bank PLC.)-Job ID: 1569573":
            ("Senior Manager - Card Management System (IT)", "Prime Bank PLC"),
        "Application Security Engineer (Senior Manager / Manager)- Nagad Limited- Job ID:1567743":
            ("Application Security Engineer (Senior Manager / Manager)", "Nagad Limited"),
        # A bracket inside the employer's name.
        "Full-stack Software Engineer (Assistant Manager/Deputy Manager) - Software Engineering & Innovation "
        "(For Tekvision (BD) Limited) - Job ID: 1563010":
            ("Full-stack Software Engineer (Assistant Manager/Deputy Manager) - Software Engineering & Innovation",
             "Tekvision (BD) Limited"),
    }
    for raw, (title, company) in cases.items():
        assert jobclean.clean_title(raw) == title
        assert jobclean.clean_company(raw, "Bdjobs.com") == company
    # A real employer is never replaced, and a title without a job id is left alone.
    assert jobclean.clean_company(next(iter(cases)), "Acme") == "Acme"
    assert jobclean.clean_title("Associate Software Engineer: (Implementation & Support)") == \
        "Associate Software Engineer: (Implementation & Support)"


def test_a_category_in_another_script_is_dropped_from_the_title():
    assert jobclean.clean_title("অন্যান্য (হোয়াইট কলার): Web Developer") == "Web Developer"
    assert jobclean.clean_title("Hiring: AI Tech Lead") == "Hiring: AI Tech Lead"


def test_tidy_cleans_stored_jobs_and_hides_second_copies(client, db):
    from datetime import timedelta

    from app.deadlines import utcnow

    now = utcnow()
    own = models.Job(title="Full Stack Software Engineer (SaaS)", company="Renessa Info Systems Limited",
                     description="Python", location="Dhaka", source="jsearch",
                     source_url="https://renessa.example/jobs/1", last_seen_at=now - timedelta(days=1))
    board = models.Job(title="Full Stack Software Engineer (SaaS) - For Renessa Info Systems Limited - Job ID : 1",
                       company="Bdjobs.com", description="Python", location="Dhaka", source="jsearch",
                       source_url="https://bdjobs.com/jobs/1", last_seen_at=now)
    other = models.Job(title="Cloud &amp; DevOps Architect", company="SefBee Tech", description="AWS",
                       location="Dhaka", source="jsearch", last_seen_at=now)
    db.add_all([own, board, other])
    db.commit()
    result = manager.tidy_jobs(db)
    assert result == {"cleaned": 2, "duplicates_hidden": 1}
    db.refresh(own), db.refresh(board), db.refresh(other)
    assert own.duplicate_of is None and board.duplicate_of == own.id  # the employer's own posting stays
    assert board.company == "Renessa Info Systems Limited" and other.title == "Cloud & DevOps Architect"
    titles = [j["title"] for j in client.get("/jobs?limit=100").json()]
    assert titles.count("Full Stack Software Engineer (SaaS)") == 1
    assert manager.tidy_jobs(db) == {"cleaned": 0, "duplicates_hidden": 0}  # nothing left to do


def test_social_post_titles_keep_only_the_job():
    assert jobclean.clean_title(
        "DADA(DHAKA) LTD is hiring Software Engineer / Full Stack Web Developer | Join"
    ) == "Software Engineer / Full Stack Web Developer"
    assert jobclean.clean_title("Acme is hiring: Backend Developer") == "Backend Developer"
    assert jobclean.clean_title("Web Developer - Join Our Team") == "Web Developer"
    assert jobclean.clean_title("Software Engineer | Apply now") == "Software Engineer"
    # Left alone: no "is hiring", and "Join" that isn't a tail.
    assert jobclean.clean_title("Hiring: AI Tech Lead") == "Hiring: AI Tech Lead"
    assert jobclean.clean_title("Join Now Developer") == "Join Now Developer"
