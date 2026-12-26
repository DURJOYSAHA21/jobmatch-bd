"""
Tailoring without AI: put what the person already wrote in the order that suits one job.

Adapted from roybipro/resume-tailor (MIT, Copyright (c) 2026 Roy Bipro), backend/app/tailor/retrieval.py:
BM25 over the CV's bullets with the job text as the query, plus a bonus for each skill the job
asks for (canonical names from our taxonomy, so "Postgres" matches "PostgreSQL").

Nothing is rewritten, added or dropped: bullets are reordered inside each item, projects by
relevance (experience keeps its date order), and the skills the job asks for go first in each
skills group. This runs whenever AI tailoring isn't available, so tailoring always gives a CV.
"""
import math
import re
from collections import Counter

from app.cvdoc import CVData, Item, cv_text, split_list
from app.nlp.extractor import extract_skills
from app.tailor import Tailored

K1, B = 1.5, 0.75
SKILL_BONUS = 1.5

_TOKEN_RE = re.compile(r"[a-z0-9][a-z0-9+#]*(?:[.\-][a-z0-9+#]+)*")
_STOPWORDS = frozenset(
    "a an and are as at be by for from has have in into is it its of on or our that the their this to we will "
    "with you your using use used etc also such than then via per over who what which while can able".split()
)


def _stem(word: str) -> str:
    for suffix in ("ing", "ed", "es", "s"):
        if word.endswith(suffix) and len(word) - len(suffix) >= 3:
            return word[: -len(suffix)]
    return word


def tokenize(text: str) -> list[str]:
    return [_stem(t) for t in _TOKEN_RE.findall((text or "").lower()) if t not in _STOPWORDS]


def bm25_scores(docs: list[str], query: str) -> list[float]:
    """Okapi BM25 of each doc against the query; each query term counts once."""
    tokens = [tokenize(d) for d in docs]
    terms = set(tokenize(query))
    if not docs or not terms:
        return [0.0] * len(docs)
    avg = sum(len(t) for t in tokens) / len(tokens) or 1.0
    df = Counter(term for t in tokens for term in set(t) if term in terms)
    n = len(docs)
    scores = []
    for t in tokens:
        tf = Counter(t)
        score = 0.0
        for term in terms & tf.keys():
            idf = math.log(1 + (n - df[term] + 0.5) / (df[term] + 0.5))
            score += idf * tf[term] * (K1 + 1) / (tf[term] + K1 * (1 - B + B * len(t) / avg))
        scores.append(score)
    return scores


def relevance(docs: list[str], job_text: str) -> list[float]:
    """BM25 plus SKILL_BONUS for each of the job's skills a doc mentions."""
    job_skills = extract_skills(job_text)
    return [
        score + SKILL_BONUS * len(extract_skills(doc) & job_skills)
        for doc, score in zip(docs, bm25_scores(docs, job_text))
    ]


def _item_doc(item: Item) -> str:
    return " ".join([item.title, item.org, item.text, *item.bullets])


def _by_score(values: list, scores: list[float]) -> list:
    """Highest score first; ties keep the person's order."""
    order = sorted(range(len(values)), key=lambda i: -scores[i])
    return [values[i] for i in order]


def deterministic(base: CVData, job_text: str) -> Tailored:
    data = base.model_copy(deep=True)
    if not job_text.strip():
        return Tailored(data=data)
    job_skills = extract_skills(job_text)
    changes: list[str] = []

    moved_bullets = False
    for section in data.sections:
        if section.type not in ("experience", "projects"):
            continue
        for item in section.items:
            # The first bullet usually says what the job or project was ("Developed a course marketplace…");
            # moved down, the entry reads backwards. It stays first and the rest are reordered.
            lead, rest = item.bullets[:1], item.bullets[1:]
            ordered = lead + _by_score(rest, relevance(rest, job_text))
            moved_bullets |= ordered != item.bullets
            item.bullets = ordered
        if section.type == "projects":
            ordered = _by_score(section.items, relevance([_item_doc(i) for i in section.items], job_text))
            if ordered != section.items:
                changes.append("Put the projects most relevant to this job first.")
            section.items = ordered
    if moved_bullets:
        changes.insert(0, "Moved the bullets most relevant to this job up in each entry (each entry's first bullet stays first).")

    moved_skills = False
    for section in data.sections:
        if section.type != "skills":
            continue
        for item in section.items:
            names = split_list(item.text)
            wanted = [bool(extract_skills(n) & job_skills) for n in names]
            ordered = [n for n, w in zip(names, wanted) if w] + [n for n, w in zip(names, wanted) if not w]
            joined = ", ".join(ordered)
            if ordered != names and len(joined) <= 5000:  # cvdoc.Long
                moved_skills = True
                item.text = joined
    if moved_skills:
        changes.append("Listed the skills this job asks for first.")

    missing = sorted(job_skills - extract_skills(cv_text(base, visible_only=False)))
    return Tailored(data=data, missing_keywords=missing, changes=changes)
