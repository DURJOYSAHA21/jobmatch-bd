"""
Stricter checks on an AI rewrite of one bullet or summary sentence.

Adapted from roybipro/resume-tailor (MIT, Copyright (c) 2026 Roy Bipro), backend/app/grounding/rephrase.py and
backend/app/verify/relations.py: the synonym table, scope words, function words and inflection rules come from
there. A rewrite may only
- reorder, drop words, or swap a word for a synonym from a closed table;
- write a skill under another name of the same skill ("Postgres" for "PostgreSQL");
- use a scope or seniority word ("led", "team", "senior") only if the original does;
- keep the same negations ("not", "without") and only numbers of its own original, with any
  "from X to Y" in the same direction.
An empty list of problems means the rewrite says nothing the original doesn't.
"""
import re
from collections import Counter

from app.nlp.extractor import extract_skills
from app.nlp.skills_taxonomy import SKILLS_TAXONOMY

SYNONYM_GROUPS: tuple[frozenset[str], ...] = tuple(
    frozenset(group)
    for group in (
        {"built", "build", "developed", "develop", "created", "create", "implemented", "implement", "wrote", "write",
         "coded"},
        {"reduced", "cut", "lowered", "decreased", "trimmed"},
        {"improved", "raised", "increased", "boosted", "lifted"},
        {"used", "applied", "utilized", "utilised", "leveraged", "employed"},
        {"helped", "supported", "assisted", "contributed"},
        {"published", "released"},
        {"analyzed", "analysed", "examined"},
        {"moved", "migrated"},
        {"added", "introduced"},
        {"processes", "handles"},
        {"faster", "quicker"},
        {"forecast", "predicted"},
        {"made", "produced"},
        {"app", "application"},
        {"db", "database"},
    )
)  # fmt: skip

SCOPE_WORDS = frozenset(
    "lead led leading leader leadership manage managed manager management managing own owned owner ownership "
    "owning mentor mentored mentoring coached team teams senior sr junior principal staff chief head headed "
    "architect architected direct directed director directing spearhead spearheaded cross oversee oversaw "
    "overseen oversight supervise supervised supervisor supervising executive vp cto ceo founder founded "
    "cofounded entire sole solely single handedly expert championed drove orchestrated coordinated".split()
)

FUNCTION_WORDS = frozenset(
    "a an the and or of in on for to with by at from into onto over via as that which who whose while using per "
    "its their this these those it s is was are were be been than then through within up so".split()
)

NUMBER_WORDS = frozenset(
    "one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen sixteen seventeen "
    "eighteen nineteen twenty thirty forty fifty sixty seventy eighty ninety hundred thousand million billion "
    "dozen percent".split()
)

# Before a scope word, these make it someone else's ("worked UNDER a senior engineer", "ASSISTED the team lead"):
# a rewrite that keeps the scope word must keep them too.
DEPENDENT_WORDS = frozenset(
    "under with for alongside assisted assist assisting helped help helping supported support supporting "
    "reporting reported shadowed shadowing".split()
)

_SUFFIXES = (("ies", "y"), ("ied", "y"), ("es", ""), ("s", ""), ("ed", ""), ("ed", "e"), ("d", ""), ("ing", ""),
             ("ing", "e"), ("ly", ""))
_WORD_RE = re.compile(r"[a-z][a-z+#]*")
_NUMBER_RE = re.compile(r"\d+(?:[.,]\d+)*")
_FROM_TO_RE = re.compile(r"\bfrom\s+(\d[\d.,]*)\s*[a-z%]*\s+to\s+(\d[\d.,]*)", re.IGNORECASE)
_NEGATION_RE = re.compile(r"\b(?:not|no|never|without|none|neither|nor|zero)\b|n['’]t\b", re.IGNORECASE)
_SENTENCE_RE = re.compile(r"(?<=[.!?;])\s+")


def _forms(word: str) -> set[str]:
    """The word and its conservative inflection-stripped forms (stem of 3+ letters)."""
    forms = {word}
    for suffix, repl in _SUFFIXES:
        if word.endswith(suffix) and len(word) - len(suffix) >= 3:
            stem = word[: -len(suffix)]
            forms.add(stem + repl)
            if len(stem) >= 4 and stem[-1] == stem[-2] and stem[-1] not in "aeiouls":
                forms.add(stem[:-1])  # cutting -> cut, planned -> plan
    return forms


def _words(text: str) -> list[str]:
    return _WORD_RE.findall(text.lower())


def _numbers(text: str) -> list[str]:
    return [n.replace(",", "") for n in _NUMBER_RE.findall(text)]


def _skill_words(candidate: str, source: str) -> set[str]:
    """Every word of every name of a skill both texts mention: any alias may stand for it.
    `source` may include context (the item's tech line), so a tool the entry already lists can be named."""
    words: set[str] = set()
    for skill in extract_skills(candidate) & extract_skills(source):
        for name in [skill, *SKILLS_TAXONOMY.get(skill, [])]:
            words.update(_words(name))
    return words


def rewrite_problems(
    candidate: str, source: str, context: str = "", allowed_words: frozenset[str] = frozenset()
) -> list[str]:
    """What `candidate` claims that `source` doesn't, in plain words, most serious first; empty when it's a
    faithful rewrite.

    `context` is the rest of the same CV entry (its title, tech line, other bullets) or, for a summary, the
    whole CV: a skill named there may appear in the rewrite ("Built the API with FastAPI" for a project whose
    tech line lists FastAPI). Only skills: every other word, number, scope word and negation must still come
    from `source` itself. Without this, a rewrite that names the project's own stack was always refused.
    `allowed_words` are other plain words the caller vouches for (a summary may say "backend" when the CV
    has a "Backend" skills group)."""
    problems: list[str] = []
    words: list[str] = []
    source_forms = {f for w in _words(source) for f in _forms(w)}
    synonyms = {w for group in SYNONYM_GROUPS if group & source_forms for w in group}
    skill_words = _skill_words(candidate, f"{source}\n{context}")

    for word in dict.fromkeys(_words(candidate)):
        forms = _forms(word)
        if forms & source_forms:
            continue
        if word in SCOPE_WORDS or forms & SCOPE_WORDS:
            problems.append(f"adds “{word}”")
        elif word in NUMBER_WORDS and not (word == "percent" and "%" in source):
            problems.append(f"adds the number “{word}”")
        elif not (word in FUNCTION_WORDS or forms & synonyms or word in skill_words or forms & allowed_words):
            words.append(f"uses “{word}”, which the original doesn't")

    problems += _scope_context_problems(_words(candidate), _words(source))
    scope, problems = problems, []
    if Counter(m.lower() for m in _NEGATION_RE.findall(candidate)) != Counter(
        m.lower() for m in _NEGATION_RE.findall(source)
    ):
        problems.append("adds or drops a negation")

    source_numbers = set(_numbers(source))
    for number in dict.fromkeys(_numbers(candidate)):
        if number not in source_numbers:
            problems.append(f"number {number} isn't in the original")
    source_pairs = {(a.replace(",", ""), b.replace(",", "")) for a, b in _FROM_TO_RE.findall(source)}
    for a, b in _FROM_TO_RE.findall(candidate):
        pair = (a.replace(",", ""), b.replace(",", ""))
        if pair not in source_pairs and (pair[1], pair[0]) in source_pairs:
            problems.append(f"turns “from {pair[1]} to {pair[0]}” around")
    return problems + scope + words


def _scope_context_problems(candidate: list[str], source: list[str]) -> list[str]:
    """A scope word the source has, written without the word that made it someone else's."""
    problems: list[str] = []
    for i, word in enumerate(candidate):
        forms = _forms(word)
        if not forms & SCOPE_WORDS:
            continue
        kept = {f for w in candidate[max(0, i - 3): i] for f in _forms(w)}
        for j, source_word in enumerate(source):
            if not _forms(source_word) & forms:
                continue
            for marker in source[max(0, j - 3): j]:
                if marker in DEPENDENT_WORDS and not _forms(marker) & kept:
                    problems.append(f"drops “{marker}” before “{word}”")
    return list(dict.fromkeys(problems))


def sentences(text: str) -> list[str]:
    return [s.strip() for line in text.splitlines() for s in _SENTENCE_RE.split(line) if s.strip()]


def summary_problems(summary: str, sources: list[str], allowed_words: frozenset[str] = frozenset()) -> list[str]:
    """Each sentence of a new summary must be a faithful rewrite of ONE sentence of the CV."""
    cv_sentences = [s for text in sources for s in sentences(text)]
    everything = "\n".join(sources)  # a summary sums up the whole CV: any skill it lists may be named
    return [
        f"“{sentence[:80]}” doesn't restate one sentence of your CV"
        for sentence in sentences(summary)
        if not any(not rewrite_problems(sentence, source, everything, allowed_words) for source in cv_sentences)
    ]


def group_words(labels: list[str]) -> frozenset[str]:
    """The words of the CV's own skill group labels ("Backend", "Testing and DevOps"), minus function words:
    the CV claims those areas, so a summary may name them."""
    return frozenset(w for label in labels for w in _words(label) if w not in FUNCTION_WORDS and len(w) > 2)
