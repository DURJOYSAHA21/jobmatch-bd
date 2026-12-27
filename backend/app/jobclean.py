"""
Job text as sources send it, made fit to show and compare.

Sources send HTML entities ("&#038;"), styled Unicode letters ("𝗛𝗶𝗿𝗶𝗻𝗴", which screen readers
spell out and search can't find), a "Job Title:" label in front of the title, and the same
company under several spellings ("SefBee Tech" / "Sefbee Tech Limited").
"""
import html
import re
import unicodedata

_LABEL_RE = re.compile(r"^(?:job\s*title|position|job\s*role)\s*[:：]\s*", re.IGNORECASE)
_COMPANY_SUFFIX_RE = re.compile(
    r"\b(?:ltd|limited|plc|inc|incorporated|llc|pvt|private|co|corp|corporation|company)\b", re.IGNORECASE
)


def clean_text(text: str) -> str:
    """Entities decoded (twice: some sources encode "&amp;#038;"), styled letters made plain, spaces collapsed."""
    text = html.unescape(html.unescape(text or ""))
    return " ".join(unicodedata.normalize("NFKC", text).split())


# Bdjobs posts reach the feeds as "Title - For Acme Ltd - Job ID: 1566823" (or "- (For Acme Ltd.)-Job ID:…",
# "- Acme Ltd- Job ID:…"), under the company "Bdjobs.com".
_JOB_ID_RE = re.compile(
    r"\s*[-–]\s*\(?\s*(?:For\s+)?(?P<company>[^()]+?)\s*\.?\s*\)?\s*[-–]\s*Job\s*ID\s*:?\s*\d+\s*$",
    re.IGNORECASE,
)
# Social-post titles: "DADA(DHAKA) LTD is hiring Software Engineer / Full Stack Web Developer | Join".
_HIRING_RE = re.compile(r"^.{2,120}?\s+is\s+hiring\s*:?\s+(?P<title>.+)$", re.IGNORECASE)
_JOIN_TAIL_RE = re.compile(r"\s*[|–-]\s*(?:join(?:\s+us)?|apply(?:\s+now)?)\b[^|]*$", re.IGNORECASE)
# A category in another script in front of the title: "অন্যান্য (হোয়াইট কলার): Web Developer".
# "… (For Tekvision (BD) Limited) - Job ID: 1563010": a bracket inside the company, which _JOB_ID_RE can't hold.
_FOR_JOB_ID_RE = re.compile(
    r"\s*(?:[-–]\s*)?\(\s*For\s+(?P<company>.+?)\s*\.?\s*\)\s*[-–]\s*Job\s*ID\s*:?\s*\d+\s*$",
    re.IGNORECASE,
)
_CATEGORY_RE = re.compile(r"^(?P<cat>[^A-Za-z:]{2,80}):\s*(?=[A-Za-z])")
_BOARDS = ("bdjobs",)


def clean_title(title: str) -> str:
    text = _LABEL_RE.sub("", clean_text(title)).strip() or clean_text(title)
    text = _JOIN_TAIL_RE.sub("", text).strip() or text
    match = _HIRING_RE.match(text)
    if match:
        text = match["title"].strip() or text
    text = _FOR_JOB_ID_RE.sub("", text).strip() or text
    text = _JOB_ID_RE.sub("", text).strip() or text
    match = _CATEGORY_RE.match(text)
    if match and any(not ch.isascii() for ch in match["cat"]):
        text = text[match.end():].strip()
    return text


def clean_company(title: str, company: str) -> str:
    """The employer, when a job board is listed as the company and the title names the employer."""
    company = clean_text(company)
    if any(board in company.lower() for board in _BOARDS):
        text = _LABEL_RE.sub("", clean_text(title))
        match = _FOR_JOB_ID_RE.search(text) or _JOB_ID_RE.search(text)
        if match:
            return match["company"].strip(" .-")
    return company


def company_key(company: str) -> str:
    """The company for spotting duplicates: case, punctuation and "Ltd"/"Limited"/"PLC" don't count."""
    text = clean_text(company).lower().replace("&", " and ")
    text = _COMPANY_SUFFIX_RE.sub(" ", text)
    return " ".join(re.sub(r"[^\w\s]", " ", text).split())


def title_key(title: str) -> str:
    return " ".join(re.sub(r"[^\w\s]", " ", clean_title(title).lower()).split())
