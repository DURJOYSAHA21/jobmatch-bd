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


def clean_title(title: str) -> str:
    return _LABEL_RE.sub("", clean_text(title)).strip() or clean_text(title)


def company_key(company: str) -> str:
    """The company for spotting duplicates: case, punctuation and "Ltd"/"Limited"/"PLC" don't count."""
    text = clean_text(company).lower().replace("&", " and ")
    text = _COMPANY_SUFFIX_RE.sub(" ", text)
    return " ".join(re.sub(r"[^\w\s]", " ", text).split())


def title_key(title: str) -> str:
    return " ".join(re.sub(r"[^\w\s]", " ", clean_title(title).lower()).split())
