import pytest
from pydantic import ValidationError

from app import models
from app.cvdoc import CVData, blank_cv, cv_text, from_raw_text, sync_profile


def sample() -> dict:
    return {
        "header": {"name": "Asha Rahman", "headline": "Backend developer", "email": "asha@example.com",
                   "phone": "", "location": "Dhaka", "links": ["https://github.com/asha"]},
        "sections": [
            {"id": "s1", "type": "summary", "heading": "Summary", "visible": True,
             "items": [{"text": "Junior backend developer who likes APIs."}]},
            {"id": "s2", "type": "experience", "heading": "Experience", "visible": True,
             "items": [{"title": "Intern", "org": "Acme", "location": "Dhaka", "start": "2025-01", "end": "2025-06",
                        "bullets": ["Built REST APIs in Django", "Wrote SQL reports"]}]},
            {"id": "s3", "type": "education", "heading": "Education", "visible": True,
             "items": [{"title": "BSc in CSE", "org": "BRAC University", "start": "2021", "end": "2025"}]},
            {"id": "s4", "type": "skills", "heading": "Skills", "visible": True,
             "items": [{"title": "Languages", "text": "Python, SQL"}, {"title": "Tools", "text": "Docker, Git"}]},
            {"id": "s5", "type": "custom", "heading": "Secret", "visible": False,
             "items": [{"text": "hidden words"}]},
        ],
    }


def test_round_trip():
    data = CVData.model_validate(sample())
    assert CVData.model_validate(data.model_dump()) == data


def test_limits_and_unknown_types_are_rejected():
    too_many = sample()
    too_many["sections"] = [dict(too_many["sections"][0], id=f"s{i}") for i in range(31)]
    with pytest.raises(ValidationError):
        CVData.model_validate(too_many)
    bad_type = sample()
    bad_type["sections"][0]["type"] = "hobbies"
    with pytest.raises(ValidationError):
        CVData.model_validate(bad_type)
    huge = sample()
    huge["header"]["name"] = "x" * 301
    with pytest.raises(ValidationError):
        CVData.model_validate(huge)


def test_cv_text_skips_hidden_sections():
    text = cv_text(CVData.model_validate(sample()))
    assert "Built REST APIs in Django" in text and "BRAC University" in text
    assert "hidden words" not in text


def test_sync_profile_keeps_profile_fields_in_step():
    profile = models.Profile(skills="Old", education="", experience="")
    sync_profile(profile, CVData.model_validate(sample()))
    assert profile.name == "Asha Rahman"
    assert profile.skills == "Python, SQL, Docker, Git"
    assert profile.education == "BSc in CSE, BRAC University"
    assert "Built REST APIs in Django" in profile.experience
    assert "Junior backend developer" in profile.experience
    assert "hidden words" not in profile.experience


def test_blank_cv_starts_from_the_profile():
    profile = models.Profile(name="Asha", skills="Python, SQL", education="BSc in CSE", location="Dhaka")
    data = blank_cv(profile)
    assert data.header.name == "Asha"
    types = [s.type for s in data.sections]
    assert types == ["summary", "experience", "education", "projects", "skills"]
    skills = next(s for s in data.sections if s.type == "skills")
    assert skills.items[0].text == "Python, SQL"


def test_raw_text_fallback():
    data = from_raw_text("Line one\nLine two")
    assert [s.type for s in data.sections] == ["custom"]
    assert data.sections[0].items[0].text == "Line one\nLine two"


def test_raw_text_import_keeps_matching_working():
    """The default import (one custom section) must still feed skills, education and experience."""
    profile = models.Profile(skills="Excel", education="", experience="")
    raw = "Asha Rahman\nBSc in Computer Science and Engineering\nBuilt REST APIs with Python, Django and React"
    sync_profile(profile, from_raw_text(raw))
    assert {"Python", "Django", "React"} <= set(profile.skills.split(", "))
    assert profile.education.startswith("BSc")
    assert "Built REST APIs" in profile.experience


def test_every_visible_section_reaches_matching():
    profile = models.Profile()
    data = CVData.model_validate(sample())
    data.sections.append(CVData.model_validate({"sections": [{"id": "c", "type": "certifications", "heading": "Certs",
        "items": [{"title": "AWS Cloud Practitioner"}]}]}).sections[0])
    sync_profile(profile, data)
    assert "AWS Cloud Practitioner" in profile.experience


def test_blank_cv_keeps_the_profiles_experience():
    profile = models.Profile(name="Asha", skills="Python", experience="Two internships building Django APIs" + "x" * 6000)
    data = blank_cv(profile)
    summary = next(s for s in data.sections if s.type == "summary")
    assert summary.items[0].text.startswith("Two internships")
    sync_profile(profile, data)
    assert "Two internships" in profile.experience
