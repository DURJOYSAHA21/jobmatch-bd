"""Tailoring without AI (app/rank.py): BM25 + skill bonus reorder what the person wrote, never change it."""
from collections import Counter

from app import rank
from app.cvdoc import CVData, Item, new_section

JOB = "Backend Engineer. You will build REST APIs with Django and PostgreSQL, and deploy with Docker."


def cv() -> CVData:
    return CVData(sections=[
        new_section("experience", [
            Item(title="Intern", org="Acme", start="2024", end="2025", bullets=[
                "Worked on the company's internal tools.",
                "Designed posters for the marketing team.",
                "Built REST APIs in Django backed by PostgreSQL.",
            ]),
            Item(title="Volunteer", org="Club", start="2022", end="2023", bullets=["Organised events."]),
        ]),
        new_section("projects", [
            Item(title="Game", org="C++, OpenGL", bullets=["Made a 2D game."]),
            Item(title="API Server", org="Django, Docker", bullets=["Deployed a Django API with Docker."]),
        ]),
        new_section("skills", [Item(title="Languages", text="C++, Java, Django, PostgreSQL")]),
    ])


def test_bm25_prefers_documents_sharing_query_terms():
    scores = rank.bm25_scores(["designed posters", "built rest apis in django"], JOB)
    assert scores[1] > scores[0] == 0


def test_skill_alias_counts_as_a_match():
    # "Postgres" is an alias of PostgreSQL in the taxonomy: the bullet saying "PostgreSQL" scores.
    scores = rank.relevance(["Wrote SQL reports in Excel.", "Tuned PostgreSQL queries."], "We use Postgres.")
    assert scores[1] > scores[0]


def test_deterministic_reorders_bullets_projects_and_skills():
    base = cv()
    result = rank.deterministic(base, JOB)
    exp, projects, skills = result.data.sections
    # The first bullet says what the job was and stays first; the relevant one moves up after it.
    assert exp.items[0].bullets == [
        "Worked on the company's internal tools.",
        "Built REST APIs in Django backed by PostgreSQL.",
        "Designed posters for the marketing team.",
    ]
    assert [i.title for i in exp.items] == ["Intern", "Volunteer"]  # experience keeps its date order
    assert [i.title for i in projects.items] == ["API Server", "Game"]
    assert skills.items[0].text.startswith("Django, PostgreSQL")
    assert result.changes and "Docker" not in result.missing_keywords  # the projects mention Docker


def test_deterministic_never_changes_or_drops_text():
    base = cv()
    result = rank.deterministic(base, JOB)
    words = lambda d: Counter(  # noqa: E731
        w for s in d.sections for i in s.items for t in (i.title, i.org, i.start, i.end, i.text, *i.bullets)
        for w in t.replace(",", " ").split()
    )
    assert words(result.data) == words(base)
    assert base.sections[1].items[0].title == "Game"  # the base CV itself is untouched


def test_missing_keywords_are_job_skills_the_cv_lacks():
    result = rank.deterministic(cv(), JOB + " Experience with Kubernetes is a plus.")
    assert "Kubernetes" in result.missing_keywords
    assert "Django" not in result.missing_keywords


def test_empty_job_text_changes_nothing():
    base = cv()
    result = rank.deterministic(base, "")
    assert result.data == base and result.changes == []


def test_skills_in_parentheses_stay_whole():
    base = CVData(sections=[new_section("skills", [Item(title="Tools", text="Cloud (AWS, GCP), Docker, Git")])])
    result = rank.deterministic(base, "We use Docker and Git on GCP.")
    assert result.data.sections[0].items[0].text == "Cloud (AWS, GCP), Docker, Git"


def test_a_reorder_never_makes_a_field_too_long():
    base = CVData(sections=[new_section("skills", [Item(title="Tools", text="x," * 2400 + "Git")])])
    result = rank.deterministic(base, "We use Git.")
    CVData.model_validate(result.data.model_dump())  # within the field limits


def test_each_entry_keeps_its_first_bullet_first():
    # Moving "Developed a course marketplace…" below its details made entries read backwards.
    base = CVData(sections=[new_section("projects", [Item(title="SkillHub", org="Next.js, FastAPI", bullets=[
        "Developed a course marketplace with portals for learners and mentors.",
        "Implemented quizzes and certificates.",
        "Wrote REST APIs in Django with PostgreSQL and pytest.",
    ])])])
    bullets = rank.deterministic(base, JOB).data.sections[0].items[0].bullets
    assert bullets[0].startswith("Developed a course marketplace")
    assert bullets[1].startswith("Wrote REST APIs")
