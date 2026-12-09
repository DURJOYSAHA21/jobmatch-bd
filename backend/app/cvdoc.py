"""
The structured CV (design doc §7.2): a header plus typed sections, stored as
JSON in cv_documents.data and validated here.

The limits keep one CV small (well under 1 MB) whatever a client sends.
The base CV's text is copied into the profile's fields (sync_profile), so
matching, alerts and insights use it without knowing about this module.
"""
import re
import secrets
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field

Short = Annotated[str, Field(max_length=300)]
Long = Annotated[str, Field(max_length=5000)]

SectionType = Literal[
    "summary", "experience", "education", "projects", "skills", "certifications", "languages", "custom"
]

DEFAULT_HEADINGS = {
    "summary": "Summary",
    "experience": "Experience",
    "education": "Education",
    "projects": "Projects",
    "skills": "Skills",
    "certifications": "Certifications",
    "languages": "Languages",
    "custom": "Other",
}


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Header(_Strict):
    name: Short = ""
    headline: Short = ""
    email: Short = ""
    phone: Short = ""
    location: Short = ""
    links: list[Short] = Field(default_factory=list, max_length=20)


class Item(_Strict):
    """One entry. Which fields matter depends on the section type:
    experience/education/projects use title, org, location, start, end, bullets;
    summary/custom use text; skills use title (group) + text (comma list)."""

    title: Short = ""
    org: Short = ""
    location: Short = ""
    start: Short = ""
    end: Short = ""
    text: Long = ""
    bullets: list[Short] = Field(default_factory=list, max_length=20)


class Section(_Strict):
    id: Annotated[str, Field(max_length=40)]
    type: SectionType
    heading: Short = ""
    visible: bool = True
    items: list[Item] = Field(default_factory=list, max_length=50)


class CVData(_Strict):
    header: Header = Field(default_factory=Header)
    sections: list[Section] = Field(default_factory=list, max_length=30)


def split_list(text: str) -> list[str]:
    """A comma-separated skills list; commas inside parentheses ("Cloud (AWS, GCP)") don't split."""
    return [n.strip() for n in re.split(r",(?![^()]*\))", text) if n.strip()]


def new_section(type_: str, items: list[Item] | None = None) -> Section:
    return Section(id=secrets.token_hex(4), type=type_, heading=DEFAULT_HEADINGS[type_], items=items or [])


def _item_text(item: Item) -> str:
    head = " ".join(p for p in (item.title, item.org, item.location) if p)
    return "\n".join(p for p in (head, item.text, *item.bullets) if p)


def cv_text(data: CVData, visible_only: bool = True, types: set[str] | None = None) -> str:
    """The CV as plain text (for matching and the LLM), section by section."""
    blocks = []
    for section in data.sections:
        if (visible_only and not section.visible) or (types and section.type not in types):
            continue
        body = "\n".join(t for t in (_item_text(i) for i in section.items) if t)
        if body:
            blocks.append(f"{section.heading}\n{body}")
    return "\n\n".join(blocks)


def sync_profile(profile, data: CVData) -> None:
    """
    Copy the base CV into the profile fields the matcher reads. Every
    visible section counts: an imported CV often sits in one "custom"
    section until the user splits it, and it must still match jobs.
    """
    from app.nlp.cv_parser import guess_education
    from app.nlp.extractor import extract_skills

    if data.header.name:
        profile.name = data.header.name[:200]
    text = cv_text(data)
    visible = [s for s in data.sections if s.visible]
    skills = [
        skill.strip()
        for s in visible if s.type == "skills"
        for item in s.items
        for skill in item.text.split(",")
        if skill.strip()
    ]
    # No skills section yet: the skills the taxonomy finds in the text.
    profile.skills = ", ".join(dict.fromkeys(skills)) or ", ".join(sorted(extract_skills(text)))
    education = next((i for s in visible if s.type == "education" for i in s.items if i.title or i.org), None)
    if education:
        profile.education = ", ".join(p for p in (education.title, education.org) if p)[:200]
    else:
        profile.education = (guess_education(text) or "")[:200]
    profile.experience = text


def blank_cv(profile) -> CVData:
    """A starting CV with the usual sections, pre-filled from the profile."""
    return CVData(
        header=Header(name=profile.name or "", email=profile.email or "", location=profile.location or ""),
        sections=[
            # The profile's experience text, so saving the blank CV keeps it.
            new_section("summary", [Item(text=(profile.experience or "")[:5000])]),
            new_section("experience", [Item()]),
            new_section("education", [Item(title=profile.education or "")]),
            new_section("projects", []),
            new_section("skills", [Item(text=profile.skills or "")]),
        ],
    )


def from_raw_text(text: str) -> CVData:
    """Fallback import: the file's text in one section for the user to split up."""
    chunks = [text[i : i + 5000] for i in range(0, min(len(text), 50 * 5000), 5000)] or [""]
    return CVData(sections=[Section(id=secrets.token_hex(4), type="custom", heading="From your file",
                                    items=[Item(text=c) for c in chunks])])
