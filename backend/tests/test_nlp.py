"""Skill extraction and match scoring (no database, no web server)."""
from types import SimpleNamespace

from app.nlp.extractor import extract_skills, extract_skills_from_list
from app.nlp.matcher import (
    WEIGHTS,
    compute_match,
    score_education,
    score_experience,
    score_location,
    score_skill_overlap,
)


def profile(**kw):
    base = dict(name="", email="", education="", skills="", interests="", experience="", location="")
    base.update(kw)
    return SimpleNamespace(**base)


def job(title="Developer", description="", location="Dhaka"):
    return SimpleNamespace(title=title, description=description, location=location)


# ── skill extraction ──

def test_aliases_map_to_one_skill_name():
    skills = extract_skills("We use JS, React.js and Postgres daily")
    assert {"JavaScript", "React", "PostgreSQL"} <= skills


def test_multi_word_skill_is_found():
    assert "Machine Learning" in extract_skills("Experience with machine learning models")


def test_skill_list_from_profile_field():
    assert extract_skills_from_list("python, docker ,  SQL") >= {"Python", "Docker", "SQL"}


def test_no_skills_in_unrelated_text():
    assert extract_skills("We are looking for a friendly receptionist") == set()


# ── individual signals ──

def test_weights_add_up_to_one():
    assert abs(sum(WEIGHTS.values()) - 1.0) < 1e-9


def test_skill_overlap_is_share_of_job_skills_you_have():
    assert score_skill_overlap({"Python", "SQL"}, {"Python", "SQL", "Docker", "AWS"}) == 50.0


def test_job_without_skills_is_not_penalised():
    assert score_skill_overlap({"Python"}, set()) == 70.0


def test_location_scores():
    assert score_location(profile(location="Dhaka"), job(location="Dhaka")) == 100.0
    assert score_location(profile(location="Dhaka"), job(location="Remote")) == 100.0
    assert score_location(profile(location="Dhaka"), job(location="Gulshan, Dhaka")) == 85.0
    assert score_location(profile(location="Dhaka"), job(location="Chittagong")) == 40.0


def test_job_without_level_is_not_penalised():
    assert score_experience(profile(experience="junior"), job(description="Build APIs")) == 80.0


# ── whole match ──

def test_matching_job_scores_higher_than_unrelated_job():
    p = profile(skills="Python, Django, SQL", location="Dhaka", experience="junior")
    good = job(title="Junior Django Developer",
               description="Junior Python Django developer, SQL, REST APIs", location="Dhaka")
    bad = job(title="Senior iOS Engineer",
              description="Senior Swift iOS engineer, Objective-C", location="Chittagong")
    assert compute_match(p, good).overall_score > compute_match(p, bad).overall_score


def test_explanation_names_matched_and_missing_skills():
    p = profile(skills="Python, SQL")
    result = compute_match(p, job(description="Python, SQL and Docker required"))
    assert result.matched_skills == ["Python", "SQL"]
    assert result.missing_skills == ["Docker"]
    assert "Strong match on Python, SQL." in result.explanation
    assert "Docker" in result.explanation


def test_scores_stay_between_0_and_100():
    result = compute_match(profile(skills="Python"), job(description="Python " * 200))
    assert 0 <= result.overall_score <= 100
    assert all(0 <= v <= 100 for v in result.breakdown.values())


# ── whole words only (CHANGES.md step 5) ──

def test_international_is_not_an_internship():
    senior_job = job(title="Senior Backend Engineer", description="Join an international team")
    assert score_experience(profile(experience="senior, 6 years"), senior_job) == 100.0


def test_internal_tools_job_is_not_an_internship():
    j = job(title="Developer", description="Maintain internal tools")
    assert score_experience(profile(experience="junior"), j) == 80.0  # no level stated


def test_real_internship_is_still_detected():
    j = job(title="Software Intern", description="3-month internship")
    assert score_experience(profile(experience="intern"), j) == 100.0


def test_it_degree_does_not_match_the_word_with():
    j = job(description="Work with clients on web projects")
    assert score_education(profile(education="IT"), j) == 65.0


def test_it_degree_matches_computer_science_posting():
    j = job(description="BSc in Computer Science or equivalent")
    assert score_education(profile(education="IT"), j) == 90.0


def test_degree_ending_in_punctuation_still_matches():
    j = job(description="Requires a B.Sc. in a related field")
    assert score_education(profile(education="B.Sc."), j) == 100.0


def test_profile_skills_are_read_once_for_all_jobs(monkeypatch):
    # /match scores every open job against one profile; spaCy over the profile
    # text per job was most of the cost.
    from types import SimpleNamespace

    from app.nlp import matcher

    matcher._profile_skills.cache_clear()
    calls = []
    real = matcher.extract_skills
    monkeypatch.setattr(matcher, "extract_skills", lambda text: calls.append(text) or real(text))
    profile = SimpleNamespace(skills="Python, Django", education="BSc CSE", interests="", experience="unique text 8431",
                              location="Dhaka")
    jobs = [SimpleNamespace(title=f"Job {i}", description=f"Python developer {i}", location="Dhaka") for i in range(5)]
    for job in jobs:
        matcher.compute_match(profile, job)
    assert sum("unique text 8431" in c for c in calls) == 1


def test_cv_meaning_resume_is_not_computer_vision():
    # Job posts ask for "your CV": that is a résumé, not a skill.
    for text in ["Apply with your updated CV/resume", "CV, resume and cover letter", "CV: attach it",
                 "Send CV to hr@example.com", "Please attach a CV with photo"]:
        assert "Computer Vision" not in extract_skills(text), text
    # In a skills list it still counts.
    assert "Computer Vision" in extract_skills("Skills: Python, CV, NLP")
    assert "Computer Vision" in extract_skills("Python\nCV\nNLP")
