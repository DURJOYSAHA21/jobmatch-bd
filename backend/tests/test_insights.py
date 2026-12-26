"""Market insights: what open jobs in Bangladesh ask for right now."""
from datetime import timedelta

from app import insights
from app.deadlines import today_bd, utcnow
from conftest import models


def add_job(db, title, description, location="Dhaka, Bangladesh", **fields):
    db.add(models.Job(title=title, company="Acme", description=description, location=location, **fields))
    db.commit()


def test_empty_market(client):
    data = client.get("/insights").json()
    assert data["open_jobs"] == 0
    assert data["top_skills"] == [] and data["top_locations"] == []


def test_counts_what_open_jobs_ask_for(client, db):
    insights.clear_cache()
    long_ago = utcnow() - timedelta(days=20)
    add_job(db, "Remote Python Developer", "Remote. Python, Django and SQL. 2 years of experience.")
    add_job(db, "Python Intern", "Internship. Python and Python again.", location="Chattogram, Bangladesh")
    add_job(db, "React Developer", "Full-time, on-site. React and SQL. 6+ years of experience.",
            created_at=long_ago, last_seen_at=utcnow())
    add_job(db, "Old Closed Job", "Python", deadline=today_bd() - timedelta(days=1))

    data = client.get("/insights").json()

    assert data["open_jobs"] == 3
    assert data["new_this_week"] == 2
    skills = {s["name"]: s["count"] for s in data["top_skills"]}
    assert skills["Python"] == 2  # once per job, closed job not counted
    assert skills["SQL"] == 2
    assert data["top_skills"][0]["count"] >= data["top_skills"][-1]["count"]
    assert {l["name"]: l["count"] for l in data["top_locations"]} == {"Dhaka": 2, "Chattogram": 1}
    assert data["work_modes"] == {"remote": 1, "hybrid": 0, "onsite": 1, "not_stated": 1}
    assert data["job_types"]["internship"] == 1 and data["job_types"]["full_time"] == 1
    assert data["experience"] == {"0": 0, "1-2": 1, "3-5": 0, "6+": 1, "not_stated": 1}


def test_country_only_locations_are_grouped(client, db):
    insights.clear_cache()
    add_job(db, "A", "Python", location="Bangladesh")
    add_job(db, "B", "Python", location="")
    add_job(db, "C", "Python", location="BD")
    names = [l["name"] for l in client.get("/insights").json()["top_locations"]]
    assert names == ["Anywhere in Bangladesh"]


def test_results_refresh_when_jobs_change(client, db):
    insights.clear_cache()
    add_job(db, "A", "Python")
    assert client.get("/insights").json()["open_jobs"] == 1
    add_job(db, "B", "Python")
    assert client.get("/insights").json()["open_jobs"] == 2
