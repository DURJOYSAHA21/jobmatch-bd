"""
Which jobs are still open.

A job is hidden from Matches, All Jobs and email alerts once it has closed:

- It has a deadline (from the source) and that day is over in Bangladesh.
- It has no deadline (LinkedIn cards never show one) and no fetch has seen it
  for JOB_MAX_AGE_DAYS. Sources only list live postings, so "not seen for
  weeks" is the best signal we have that it closed. 0 switches this off.

Shortlisted jobs stay in the shortlist after they close (marked "Closed" in
the UI) so people keep a record of what they applied to.
"""
import re
from datetime import date, datetime, timedelta, timezone

from sqlalchemy import and_, func, or_

from app import models
from app.config import JOB_MAX_AGE_DAYS, JOB_MAX_POSTED_DAYS

# Bangladesh has no daylight saving, so a fixed offset is exact and avoids
# depending on tzdata being installed in the container.
BD_TZ = timezone(timedelta(hours=6))


def today_bd() -> date:
    """Today's date in Bangladesh: a deadline of the 25th is open all of the 25th there."""
    return datetime.now(BD_TZ).date()


def utcnow() -> datetime:
    """Naive UTC, matching how created_at is stored (datetime.utcnow)."""
    return datetime.now(timezone.utc).replace(tzinfo=None)


def open_jobs_filter(today: date | None = None, now: datetime | None = None):
    """SQLAlchemy condition that keeps only open jobs."""
    today = today or today_bd()
    conditions = [
        or_(models.Job.deadline.is_(None), models.Job.deadline >= today),
        # Leftovers of the removed scrapers only live on in users' trackers; "old" rows came from the
        # pre-Alembic database with no source or posting date (migration 0008), until a fetch sees them again.
        models.Job.source.notin_(("legacy", "old")),
        models.Job.duplicate_of.is_(None),  # another row is the same job (fetchers/manager.tidy_jobs)
    ]
    if JOB_MAX_POSTED_DAYS > 0:
        posted_cutoff = today - timedelta(days=JOB_MAX_POSTED_DAYS)
        conditions.append(or_(
            models.Job.deadline.isnot(None), models.Job.posted_on.is_(None), models.Job.posted_on >= posted_cutoff
        ))
    if JOB_MAX_AGE_DAYS > 0:
        cutoff = (now or utcnow()) - timedelta(days=JOB_MAX_AGE_DAYS)
        last_seen = func.coalesce(models.Job.last_seen_at, models.Job.created_at)
        conditions.append(or_(models.Job.deadline.isnot(None), last_seen >= cutoff))
    return and_(*conditions)


def is_expired(deadline: date | None, today: date | None = None) -> bool:
    return deadline is not None and deadline < (today or today_bd())


def posted_too_long_ago(posted_on: date | None, today: date | None = None) -> bool:
    """The same cutoff as open_jobs_filter, for a job about to be stored."""
    if not posted_on or JOB_MAX_POSTED_DAYS <= 0:
        return False
    return posted_on < (today or today_bd()) - timedelta(days=JOB_MAX_POSTED_DAYS)


# ── Parsing deadlines out of source data ─────────────────────────────────

_MONTHS = {
    m: i
    for i, names in enumerate(
        [
            ("jan", "january"), ("feb", "february"), ("mar", "march"),
            ("apr", "april"), ("may",), ("jun", "june"), ("jul", "july"),
            ("aug", "august"), ("sep", "sept", "september"), ("oct", "october"),
            ("nov", "november"), ("dec", "december"),
        ],
        start=1,
    )
    for m in names
}

_MONTH = r"([A-Za-z]{3,9})\.?"
_DATE_PATTERNS = [
    # 2026-11-30 (ISO, possibly followed by a time)
    (re.compile(r"(\d{4})-(\d{1,2})-(\d{1,2})"), lambda m: (m[1], m[2], m[3])),
    # 30 Nov 2026 / 30-Nov-2026 / 30th November, 2026
    (re.compile(r"(\d{1,2})(?:st|nd|rd|th)?[\s\-/]+" + _MONTH + r",?[\s\-/]+(\d{4})"),
     lambda m: (m[3], m[2], m[1])),
    # Nov 30, 2026
    (re.compile(_MONTH + r"\s+(\d{1,2})(?:st|nd|rd|th)?,?\s+(\d{4})"),
     lambda m: (m[3], m[1], m[2])),
    # 30/11/2026 or 30.11.2026 (day first, as written in Bangladesh)
    (re.compile(r"(\d{1,2})[/.](\d{1,2})[/.](\d{4})"), lambda m: (m[3], m[2], m[1])),
]


def parse_date(text: str | None) -> date | None:
    """Best-effort: the first date found in `text`, or None. Never raises."""
    if not text:
        return None
    for pattern, parts in _DATE_PATTERNS:
        match = pattern.search(text)
        if not match:
            continue
        year, month, day = parts(match)
        month = _MONTHS.get(month.lower()) if not month.isdigit() else int(month)
        try:
            return date(int(year), int(month), int(day)) if month else None
        except (TypeError, ValueError):
            return None
    return None


_DEADLINE_LABEL = re.compile(
    r"(?:deadline|apply\s+(?:by|before)|last\s+date(?:\s+to\s+apply)?|closing\s+date)\s*[:\-]?\s*(.{0,40})",
    re.I,
)


def find_deadline_in_text(text: str | None) -> date | None:
    """The date after a 'Deadline:' style label (BDjobs listing cards), or None."""
    if not text:
        return None
    match = _DEADLINE_LABEL.search(text)
    return parse_date(match.group(1)) if match else None


def date_from_timestamp(value) -> date | None:
    """Unix seconds -> date in Bangladesh, or None for missing/invalid input."""
    try:
        return datetime.fromtimestamp(int(value), BD_TZ).date()
    except (TypeError, ValueError, OverflowError, OSError):
        return None
