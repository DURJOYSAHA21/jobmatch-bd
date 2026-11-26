"""
Job type, work mode and minimum years of experience, read from a posting's
title and description with plain patterns.

Postings rarely give these as data, so this is a best guess: None means
"the posting doesn't say", never "no". Worked out on the fly (and cached)
instead of stored, so improving a pattern applies to every job at once.
"""
import re
from dataclasses import dataclass
from functools import lru_cache

JOB_TYPES = ("full_time", "part_time", "contract", "internship")
WORK_MODES = ("remote", "hybrid", "onsite")

# Checked in order: a "part-time internship" is an internship.
_JOB_TYPE_PATTERNS = [
    ("internship", re.compile(r"\b(internships?|interns?|trainees?)\b")),
    ("part_time", re.compile(r"\bpart[\s-]?time\b")),
    ("contract", re.compile(r"\b(contract|contractual|freelance)\b")),
    ("full_time", re.compile(r"\bfull[\s-]?time\b|\bpermanent\b")),
]

_WORK_MODE_PATTERNS = [
    ("hybrid", re.compile(r"\bhybrid\b")),
    # "remote" as a word only: "we remotely monitor servers" is not a remote job.
    ("remote", re.compile(r"\bremote\b|\bwork(ing)?[\s-]from[\s-]home\b|\bwfh\b")),
    ("onsite", re.compile(r"\bon[\s-]?site\b|\bin[\s-]office\b|\bwork(ing)? (at|from|in) (the |our )?office\b")),
]

_NO_EXPERIENCE = re.compile(
    r"\bfreshers?\b|\bfresh graduates?\b|\bentry[\s-]level\b|\bno (prior )?experience\b"
)
# "3 years", "5+ years", "2 to 4 year(s)", "3-5 yrs": the first number is the minimum.
_YEARS = re.compile(
    r"\b(\d{1,2})\s*\+?\s*(?:(?:-|–|to)\s*\d{1,2}\s*\+?\s*)?(?:years?|yrs?)\b(?:\s*\(s\))?"
)
_EXPERIENCE_WORD = re.compile(r"\bexp(erience|\.)?\b")
_MAX_SENSIBLE_YEARS = 20


@dataclass(frozen=True)
class JobFacts:
    job_type: str | None
    work_mode: str | None
    min_years: int | None


def job_facts(title: str | None, description: str | None) -> JobFacts:
    return _job_facts(title or "", description or "")


@lru_cache(maxsize=4096)
def _job_facts(title: str, description: str) -> JobFacts:
    text = f"{title}\n{description}".lower()
    return JobFacts(
        job_type=_first_match(_JOB_TYPE_PATTERNS, text),
        work_mode=_first_match(_WORK_MODE_PATTERNS, text),
        min_years=_min_years(text),
    )


def _first_match(patterns, text: str) -> str | None:
    for name, pattern in patterns:
        if pattern.search(text):
            return name
    return None


def _min_years(text: str) -> int | None:
    if _NO_EXPERIENCE.search(text):
        return 0
    found = []
    for match in _YEARS.finditer(text):
        years = int(match.group(1))
        # Only years that sit next to the word "experience": "founded 15
        # years ago" says nothing about the candidate.
        nearby = text[max(0, match.start() - 40) : match.end() + 40]
        if years <= _MAX_SENSIBLE_YEARS and _EXPERIENCE_WORD.search(nearby):
            found.append(years)
    return min(found) if found else None
