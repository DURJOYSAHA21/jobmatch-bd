"""
Rules-based CV import: the text of a typical CV becomes sections without AI.

Adapted from roybipro/resume-tailor (MIT, Copyright (c) 2026 Roy Bipro), backend/app/parsing/heuristic.py:
the heading synonyms, date patterns and bullet markers come from there. Unlike that parser, an
unknown heading is kept as a "custom" section: nothing in the file may be dropped.

The rules, in order:
- a heading is a known section name, or an ALL-CAPS line (3-45 characters);
- everything before the first heading is the header: the first line is the name, then email,
  phone, links and location, split on "|";
- in experience, projects, education and certifications a non-bullet line starts a new entry
  when it holds dates or a "|", or follows a bullet that ended a sentence; otherwise it is a
  wrapped line of the bullet before it (PDF text loses the bullet marker on wrapped lines);
- skills are "Category: a, b, c" lines.
"""
import re

from app.cvdoc import DEFAULT_HEADINGS, CVData, Header, Item, Section, new_section

_MONTH = (
    r"(?:Jan(?:uary)?|Feb(?:ruary)?|Mar(?:ch)?|Apr(?:il)?|May|June?|July?|Aug(?:ust)?"
    r"|Sep(?:t(?:ember)?)?|Oct(?:ober)?|Nov(?:ember)?|Dec(?:ember)?)\.?"
)
_DATE = rf"(?:(?:{_MONTH}\s*)?(?<!\d)(?:19|20)\d{{2}}(?!\d)|(?<!\d)\d{{1,2}}/(?:19|20)\d{{2}}(?!\d))"
_PRESENT = r"(?:Present|Current|Now|Ongoing)"
_EXPECTED = r"(?:\s*\((?:Expected|Anticipated)\))?"
_RANGE_RE = re.compile(
    rf"(?P<start>{_DATE})\s*(?:[-–—]+|\bto\b)\s*(?P<end>(?:{_DATE}|{_PRESENT}\b){_EXPECTED})", re.IGNORECASE
)
_END_DATE_RE = re.compile(rf"(?P<d>{_DATE}{_EXPECTED})\s*$", re.IGNORECASE)

_EMAIL_RE = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)*\.[A-Za-z]{2,}")
_URL_RE = re.compile(r"(?:https?://|www\.)\S+|\b[\w-]+\.(?:com|org|io|dev|net|me|app|bd)(?:/\S*)?", re.IGNORECASE)
_PHONE_RE = re.compile(r"\+?\d[\d\s().-]{5,}\d")
_BULLET_RE = re.compile(r"^(?:[•▪◦●■□‣⁃∙○◆►▸➢✓]\s*|[-–—*·]\s+)(?P<text>\S.*)$")
_CAPS_HEADING_RE = re.compile(r"^(?=.*[A-Z]{3})[A-Z][A-Z0-9 &/,()'.-]{2,44}$")
_SKILL_LINE_RE = re.compile(r"^(?P<label>[^:]{1,40}):\s*(?P<list>\S.*)$")
_LINK_LABELS_RE = re.compile(r"\s+(?:Live Demo|Source Code|Demo|Code|GitHub|Link)$", re.IGNORECASE)
_LINK_WORDS_RE = re.compile(r"\b(?:Live Demo|Source Code|Demo|Code|GitHub|Link)\b", re.IGNORECASE)
_TITLE_RE = re.compile(
    r"\b(?:engineer\w*|developer|intern\w*|analyst|scientist|manager|lead|assistant|consultant|researcher"
    r"|designer|architect|specialist|associate|officer|instructor|tutor|programmer|founder|volunteer)\b",
    re.IGNORECASE,
)
MAX_TEXT = 50_000  # a CV is a few thousand characters
_INSTITUTION_RE = re.compile(r"\b(?:university|college|institute|school|academy|polytechnic)\b", re.IGNORECASE)
_DEGREE_RE = re.compile(
    r"\b(?:B\.?\s?Sc|M\.?\s?Sc|B\.?\s?A|M\.?\s?A|BBA|MBA|B\.?\s?Tech|Bachelor\w*|Master\w*|Ph\.?\s?D|Diploma"
    r"|Certificate|HSC|SSC|[AO][- ]Levels?|Degree)\b",
    re.IGNORECASE,
)
# Two-column layouts put "Frontend: a, b Backend: c" on one line: split before a label that
# follows a word (not a comma), after the line's own label. Labels here are 1-2 capitalised words.
_SECOND_LABEL_RE = re.compile(r"(?<![,;])\s+[A-Z][\w&+./-]*(?:\s+[A-Z][\w&+./-]*)?:\s")


def _split_columns(line: str) -> list[str]:
    head, sep, tail = line.partition(":")
    if not sep:
        return [line]
    cuts = [m.start() for m in _SECOND_LABEL_RE.finditer(tail)]  # leftmost, non-overlapping
    pieces = [tail[a:b] for a, b in zip([0, *cuts], [*cuts, len(tail)])]
    return [head + sep + pieces[0], *(p.strip() for p in pieces[1:])]


_SECTIONS = {
    "summary": "summary", "professional summary": "summary", "profile": "summary", "about": "summary",
    "about me": "summary", "objective": "summary", "career objective": "summary",
    "experience": "experience", "work experience": "experience", "professional experience": "experience",
    "employment": "experience", "employment history": "experience", "work history": "experience",
    "relevant experience": "experience", "research experience": "experience", "internships": "experience",
    "internship": "experience",
    "projects": "projects", "personal projects": "projects", "selected projects": "projects",
    "academic projects": "projects", "technical projects": "projects",
    "skills": "skills", "technical skills": "skills", "skills tools": "skills", "core competencies": "skills",
    "technologies": "skills", "technical skills tools": "skills",
    "education": "education", "academic background": "education", "academic qualifications": "education",
    "education training": "education",
    "certifications": "certifications", "certificates": "certifications", "licenses certifications": "certifications",
    "certifications licenses": "certifications", "courses": "certifications",
    "languages": "languages",
}  # fmt: skip
_ENTRY_TYPES = {"experience", "projects", "education", "certifications"}
_SMALL_WORDS = {"and", "of", "the", "in", "for", "on", "with"}


def _norm(text: str) -> str:
    return " ".join(re.sub(r"[^a-z]", " ", text.lower()).split())


def _heading_text(text: str) -> str:
    text = text.rstrip(":").strip()
    if text != text.upper():
        return text
    words = re.sub(r"[A-Za-z]+", lambda m: m.group().capitalize(), text).split(" ")
    return " ".join(w.lower() if i and w.lower() in _SMALL_WORDS else w for i, w in enumerate(words))


def _section_type(line: str, index: int) -> str | None:
    """The section type if `line` is a heading ("custom" for an unknown one), else None."""
    if len(line) > 45:
        return None
    known = _SECTIONS.get(_norm(line))
    if known:
        return known
    if (
        index > 0 and _CAPS_HEADING_RE.match(line.rstrip(":")) and ":" not in line.rstrip(":")
        # "BRAC UNIVERSITY", "SSC", "B.SC. IN CSE 2018 - 2022" are entries written in capitals
        and not any(c.isdigit() for c in line) and not _DEGREE_RE.search(line) and not _INSTITUTION_RE.search(line)
    ):
        return "custom"
    return None


def _join(previous: str, nxt: str) -> str:
    """Join a wrapped line to its predecessor, repairing a hyphen split at the line end."""
    if previous.endswith("-") and len(previous) > 1 and previous[-2].isalpha() and nxt[:1].islower():
        return previous + nxt
    return f"{previous} {nxt}"


def _split_dates(text: str) -> tuple[str, str, str]:
    """(text without its dates, start, end)."""
    match = _RANGE_RE.search(text)
    if match:
        rest = " ".join(f"{text[: match.start()]} {text[match.end():]}".split())
        return rest.strip(" ,|–—-"), match["start"].strip(), " ".join(match["end"].split())
    match = _END_DATE_RE.search(text)
    if match and match.start() > 0:
        return text[: match.start()].strip(" ,|–—-"), "", " ".join(match["d"].split())
    return text, "", ""


def _has_dates(text: str) -> bool:
    rest, start, end = _split_dates(text)
    return bool(start or end) and bool(rest)


def _parts(text: str, dashes: bool = False) -> list[str]:
    """Split "a | b" (and "a – b" for experience: "Engineer – Acme"; a project's dash is its subtitle)."""
    pattern = r"\s+\|\s+|\s+[–—]\s+" if dashes else r"\s+\|\s+"
    return [p.strip() for p in re.split(pattern, text) if p.strip()]


def _entry(kind: str, line: str) -> Item:
    rest, start, end = _split_dates(line)
    parts = _parts(rest, dashes=kind == "experience") or [rest]
    title, org = parts[0], ", ".join(parts[1:])
    if kind == "projects":
        if org:
            org = _LINK_LABELS_RE.sub("", org)
        else:
            title = _LINK_LABELS_RE.sub("", title)
    elif kind == "experience" and len(parts) >= 2 and _TITLE_RE.search(parts[1]) and not _TITLE_RE.search(parts[0]):
        title, org = parts[1], ", ".join([parts[0], *parts[2:]])
    elif kind == "education" and len(parts) == 1 and _INSTITUTION_RE.search(title) and not _DEGREE_RE.search(title):
        title, org = "", title
    return Item(title=title[:300], org=org[:300], start=start[:300], end=end[:300])


def _add_detail(kind: str, item: Item, line: str) -> None:
    """A non-bullet line under an entry's heading, before its bullets: it fills the empty one of
    title and org first ("Acme Ltd | Dhaka", "University | CGPA", a degree, a project's tech line);
    anything else goes to the text."""
    parts = _parts(line) or [line]
    if kind == "education" and not item.title and (_DEGREE_RE.search(parts[0]) or item.org):
        item.title, rest = parts[0][:300], parts[1:]
    elif not item.org:
        item.org, rest = parts[0][:300], parts[1:]
    else:
        rest = [line]
    if rest:
        extra = " | ".join(rest)
        item.text = (f"{item.text}\n{extra}" if item.text else extra)[:5000]


def _add_bullet(items: list[Item], text: str) -> None:
    parts = [p.strip() for p in text.split(" • ") if p.strip()]  # two columns on one line
    if len(parts) > 1:
        for part in parts:
            _add_bullet(items, part)
        return
    item = items[-1]
    if len(text) > 300:  # too long for a bullet: keep it whole as text
        item.text = (f"{item.text}\n{text}" if item.text else text)[:5000]
    elif len(item.bullets) >= 20:
        items.append(Item(bullets=[text]))
    else:
        item.bullets.append(text)


def _ends_sentence(text: str) -> bool:
    return text.rstrip().endswith((".", "!", "?"))


def _left_open(text: str) -> bool:
    """An opening quote or bracket without its closing one: the next line goes on with it."""
    return text.count("“") > text.count("”") or text.count("(") > text.count(")") or text.count('"') % 2 == 1


def _parse_entries(kind: str, lines: list[tuple[str, bool]], pool: "_Links | None" = None) -> list[Item]:
    items: list[Item] = []
    last = None  # "head" | "detail" | "bullet"
    for index, (text, bullet) in enumerate(lines):
        next_is_bullet = index + 1 < len(lines) and lines[index + 1][1]
        if bullet:
            if not items:
                items.append(Item())
            _add_bullet(items, text)
            last = "bullet"
            continue
        head = items[-1] if items else None
        if (kind == "education" and last == "head" and head and not head.title and not head.start and not head.end
                and _has_dates(text)):
            # Institution first, then "Degree 2018 - 2022": the same entry.
            rest, head.start, head.end = (p[:300] for p in _split_dates(text))
            head.title = rest[:300]
            continue
        # Right after an entry's heading, a dateless line fills its missing title/org ("University | CGPA").
        filling = last == "head" and not (head.org and head.title) and not _has_dates(text)
        new_entry = (
            not items or _has_dates(text) or (" | " in text and not filling)
            or (kind == "education" and head.title and _DEGREE_RE.search(text) and not _INSTITUTION_RE.search(text))
        )
        if not new_entry and last == "bullet":
            previous = items[-1].bullets[-1] if items[-1].bullets else ""
            # A short capitalised line with bullets under it is the next entry's heading, period or not.
            # Not when the line ends a sentence or the bullet left a quote or bracket open ("… a Case / Study,” 2025.").
            starts_entry = (
                next_is_bullet and len(text) <= 100 and not _ends_sentence(text) and not _left_open(previous)
            )
            if previous and not text[:1].islower() and (_ends_sentence(previous) or starts_entry):
                new_entry = True
            elif previous:
                items[-1].bullets[-1] = _join(previous, text)[:300]
                continue
        if new_entry:
            items.append(_entry(kind, text))
            if pool is not None:
                _attach_links(items[-1], text, pool)
            last = "head"
        else:
            _add_detail(kind, items[-1], text)
            last = "detail"
    return items[:50]


def _parse_skills(lines: list[tuple[str, bool]]) -> list[Item]:
    items: list[Item] = []
    pieces = [p for text, _ in lines for p in _split_columns(text)]
    for text in pieces:
        match = _SKILL_LINE_RE.match(text)
        if match:
            names = [n.strip() for n in re.split(r",|;", match["list"]) if n.strip()]
            items.append(Item(title=match["label"].strip()[:300], text=", ".join(names)[:5000]))
        elif items and items[-1].text.endswith(","):
            items[-1].text = f"{items[-1].text} {text}"[:5000]
        else:
            items.append(Item(text=text[:5000]))
    return items[:50]


def _attach_links(item: Item, line: str, pool: "_Links") -> None:
    """A "Live Demo" or "Source Code" link on an entry's heading line: its address goes on a line of the entry's
    text ("Live Demo: app.example.com"), where it can be edited and is printed as a link."""
    found = []
    for label in _LINK_WORDS_RE.findall(line):
        uri = pool.take(label)
        if uri:
            found.append(f"{label}: {short_url(uri)}")
    if found:
        extra = "\n".join(found)
        item.text = (f"{item.text}\n{extra}" if item.text else extra)[:5000]


def _parse_free(lines: list[tuple[str, bool]], entries: bool = False) -> list[Item]:
    """Summary, languages and custom sections: text plus bullets, wrapped lines joined.
    In a custom section (entries=True), a line with bullets under it is an entry's heading, split like a
    project ("Hackathon: Field Shift | Next.js, Python  Oct 2026" -> title, tech line, date)."""
    items = [Item()]
    last_bullet = False
    for index, (text, bullet) in enumerate(lines):
        item = items[-1]
        next_is_bullet = index + 1 < len(lines) and lines[index + 1][1]
        if entries and not bullet and next_is_bullet and len(text) <= 200 and not _ends_sentence(text) and (
            not last_bullet or not item.bullets or text[:1].isupper()
        ):
            head = _entry("projects", text)
            if item.text or item.bullets or item.title:
                items.append(head)
            else:
                items[-1] = head
            last_bullet = False
            continue
        if bullet:
            _add_bullet(items, text)
            last_bullet = True
        elif last_bullet and item.bullets and (text[:1].islower() or not _ends_sentence(item.bullets[-1])):
            item.bullets[-1] = _join(item.bullets[-1], text)[:300]
        elif last_bullet:
            items.append(Item(text=text[:5000]))
            last_bullet = False
        else:
            item.text = (_join(item.text, text) if item.text else text)[:5000]
    return [i for i in items if i.text or i.bullets][:50]


def _parse_header(lines: list[str]) -> tuple[Header, list[str]]:
    """The contact block; returns the header and any lines that are not contact details."""
    header = Header()
    if not lines:
        return header, []
    header.name = re.split(r"\s+[|•·]\s+", lines[0])[0][:300]
    leftover = []
    for line in lines[1:]:
        tokens = [t.strip() for t in re.split(r"\s*[|•·]\s*", line) if t.strip()]
        for token in tokens:
            email = _EMAIL_RE.search(token) if "@" in token and len(token) <= 300 else None
            if email and not header.email:
                header.email = email.group()[:300]
            elif _URL_RE.fullmatch(token) or (len(token) <= 25 and " " not in token and token[:1].isupper()):
                header.links.append(token[:300])
            elif _PHONE_RE.fullmatch(token) and not header.phone:
                header.phone = token[:300]
            elif "," in token and not header.location and len(token) <= 80:
                header.location = token[:300]
            elif not header.headline and len(lines) > 1 and line is lines[1] and len(tokens) == 1:
                header.headline = token[:300]
            else:
                leftover.append(token)
    header.links = header.links[:20]
    return header, leftover


def short_url(uri: str) -> str:
    """How a CV shows an address: "github.com/asha", not "https://www.github.com/asha/"."""
    if uri.lower().startswith("mailto:"):
        return uri[7:].split("?")[0]
    shown = re.sub(r"^https?://(?:www\.)?", "", uri, flags=re.IGNORECASE).rstrip("/")
    return shown[:300]


class _Links:
    """The PDF's links (cvimport.pdf_links), handed out by the words they sit on, in reading order."""

    def __init__(self, links: list[tuple[str, str]] | None):
        self._left = [(words.lower(), uri) for words, uri in (links or []) if words]

    def take(self, words: str) -> str:
        """The address of the next link on exactly these words, or ""."""
        key = words.strip().lower()
        for index, (on, uri) in enumerate(self._left):
            if on == key:
                del self._left[index]
                return uri
        return ""


def parse_cv(text: str, links: list[tuple[str, str]] | None = None) -> CVData:
    """The CV's sections by rules. Never raises; a file it can't read gives few sections (see found_sections).
    `links` (from cvimport.pdf_links) turn link words ("LinkedIn", "Live Demo") back into addresses."""
    # Runs of spaces collapsed and the text capped: hostile files must not make the regexes slow.
    raw = [" ".join(line.split()) for line in (text or "")[:MAX_TEXT].splitlines()]
    lines = [line for line in raw if line]

    header_lines: list[str] = []
    sections: list[tuple[str, str, list[tuple[str, bool]]]] = []
    for index, line in enumerate(lines):
        match = _BULLET_RE.match(line)
        bullet_text = match["text"].strip() if match else None
        kind = None if bullet_text else _section_type(line, index)
        if kind:
            heading = _heading_text(line) if kind == "custom" else _heading_text(line) or DEFAULT_HEADINGS[kind]
            sections.append((kind, heading, []))
        elif sections:
            sections[-1][2].append((bullet_text or line, bullet_text is not None))
        else:
            header_lines.append(bullet_text or line)

    header, leftover = _parse_header(header_lines)
    pool = _Links(links)
    # "LinkedIn | GitHub" in the header: the words become the addresses they link to.
    header.links = [short_url(pool.take(label)) or label for label in header.links]
    if header.email:
        pool.take(header.email)  # its mailto link is the email itself
    out: list[Section] = []
    if leftover:
        out.append(new_section("custom", [Item(text=" | ".join(leftover)[:5000])]))
    for kind, heading, body in sections[:30 - len(out)]:
        if kind in _ENTRY_TYPES:
            items = _parse_entries(kind, body, pool)
        elif kind == "skills":
            items = _parse_skills(body)
        else:
            items = _parse_free(body, entries=kind == "custom")
        section = new_section(kind, items)
        section.heading = heading[:300]
        out.append(section)
    return CVData(header=header, sections=out)


def found_sections(data: CVData) -> int:
    """How many sections hold something: below 2, the rules didn't understand the file."""
    return sum(
        1 for s in data.sections if any(i.title or i.org or i.text or i.bullets for i in s.items)
    )


def is_raw(data: CVData) -> bool:
    """A CV still as the fallback import left it (cvdoc.from_raw_text): one section of plain text."""
    if len(data.sections) != 1:
        return False
    section = data.sections[0]
    return section.type == "custom" and bool(section.items) and all(
        i.text and not (i.title or i.org or i.location or i.start or i.end or i.bullets) for i in section.items
    )


def split_raw(data: CVData) -> CVData | None:
    """A raw-text CV sorted into sections by the rules, or None when it isn't raw or the rules can't.
    What the person typed in the header wins over what the rules read from the text."""
    if not is_raw(data):
        return None
    parsed = parse_cv("\n".join(i.text for i in data.sections[0].items))
    if found_sections(parsed) < 2:
        return None
    for field in Header.model_fields:
        mine = getattr(data.header, field)
        if mine:
            setattr(parsed.header, field, mine)
    return parsed
