"""
Reminder emails for tracked applications.

Sent from the job fetch (the daily refresh is the app's only clock), only to
profiles with an alert email, and at most once a day per application:

- the day before and the day of a next step ("Tomorrow: Interview")
- 14 days after applying with the status still "applied": a follow-up nudge
"""
from __future__ import annotations

from collections import defaultdict
from datetime import date, timedelta

from sqlalchemy.orm import Session

from app import models
from app.accounts import confirmed_alert_email
from app.deadlines import BD_TZ, today_bd
from app.notifications.outbox import send_counted

FOLLOW_UP_DAYS = 14
_FINISHED = {"not_interested", "rejected"}


def _bd_date(utc_naive) -> date:
    return (utc_naive + BD_TZ.utcoffset(None)).date()


def reminder_reason(entry: models.Shortlist, today: date) -> str | None:
    if entry.status in _FINISHED or entry.reminded_on == today:
        return None
    if entry.next_step_date in (today, today + timedelta(days=1)):
        when = "Today" if entry.next_step_date == today else "Tomorrow"
        return f"{when}: {entry.next_step or 'next step'}"
    if (
        entry.status == "applied"
        and entry.applied_at is not None
        and (today - _bd_date(entry.applied_at)).days == FOLLOW_UP_DAYS
    ):
        return f"You applied {FOLLOW_UP_DAYS} days ago and haven't heard back: worth a polite follow up?"
    return None


def send_application_reminders(db: Session, today: date | None = None) -> dict:
    today = today or today_bd()
    entries = (
        db.query(models.Shortlist)
        .join(models.Profile)
        .filter(models.Profile.email.isnot(None), models.Profile.email != "")
        .filter(models.Shortlist.status.notin_(_FINISHED))
        .all()
    )
    due: dict[int, list[tuple[models.Shortlist, str]]] = defaultdict(list)
    for entry in entries:
        reason = reminder_reason(entry, today)
        if reason:
            due[entry.profile_id].append((entry, reason))

    sent = 0
    for items in due.values():
        profile = items[0][0].profile
        if not confirmed_alert_email(profile):
            continue  # an address the account never confirmed gets nothing
        if _send(db, profile, items):
            sent += 1
            for entry, _ in items:
                entry.reminded_on = today
    db.commit()
    return {"reminder_emails": sent}


def _send(db: Session, profile: models.Profile, items: list) -> bool:
    name = (profile.name or "").strip() or "there"
    lines = [f"Hi {name},", "", "A quick reminder about your job applications:", ""]
    for entry, reason in items:
        job = entry.job
        lines.append(f"• {job.title} @ {job.company}")
        lines.append(f"  {reason}")
        if entry.notes:
            lines.append(f"  Your notes: {entry.notes[:200]}")
        if job.source_url:
            lines.append(f"  Link: {job.source_url}")
        lines.append("")
    lines += ["Update them in JobMatch BD → Applications.", "", "— JobMatch BD"]
    count = len(items)
    subject = f"JobMatch BD: {count} application reminder{'' if count == 1 else 's'}"
    return send_counted(db, confirmed_alert_email(profile), subject, "\n".join(lines), kind="digest")
