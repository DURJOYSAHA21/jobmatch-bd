"""
Every email goes through send_counted(), which keeps the daily total under
EMAIL_DAILY_CAP (Gmail allows about 500 a day).

Digests (alerts, reminders) stop for the day at the cap. Account emails
(verify, reset) have ACCOUNT_EMAIL_HEADROOM more, because someone is
waiting for them, but still stop before Gmail's own limit.
"""
from datetime import datetime

from sqlalchemy.orm import Session

from app import models
from app.config import EMAIL_DAILY_CAP
from app.notifications.email_sender import send_email


def sent_today(db: Session) -> int:
    midnight = datetime.utcnow().replace(hour=0, minute=0, second=0, microsecond=0)
    return db.query(models.SentEmail).filter(models.SentEmail.sent_at >= midnight).count()


# Account emails may go past the cap by this many, staying under Gmail's ~500.
ACCOUNT_EMAIL_HEADROOM = 80


def send_counted(db: Session, to: str, subject: str, body: str, kind: str) -> bool:
    """Send and record one email; kind is "account" or "digest". Commits.

    The row is reserved (insert + commit under a Postgres advisory lock)
    before sending, so parallel senders cannot all pass the cap check;
    a failed send deletes its reservation.
    """
    from sqlalchemy import text

    limit = EMAIL_DAILY_CAP + (ACCOUNT_EMAIL_HEADROOM if kind == "account" else 0)
    if db.bind is not None and db.bind.dialect.name == "postgresql":
        db.execute(text("SELECT pg_advisory_xact_lock(hashtext('email-quota'))"))
    if sent_today(db) >= limit:
        db.rollback()
        return False
    row = models.SentEmail(kind=kind)
    db.add(row)
    db.commit()
    db.refresh(row)
    if not send_email(to, subject, body):
        db.query(models.SentEmail).filter_by(id=row.id).delete()
        db.commit()
        return False
    return True
