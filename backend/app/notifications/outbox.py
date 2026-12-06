"""
Every email goes through send_counted(), which keeps the daily total under
EMAIL_DAILY_CAP (Gmail allows about 500 a day).

Account emails (verify, reset) always try to send: someone is waiting for
them. Digests (alerts, reminders) stop for the day at the cap.
"""
from datetime import datetime

from sqlalchemy.orm import Session

from app import models
from app.config import EMAIL_DAILY_CAP
from app.notifications.email_sender import send_email


def sent_today(db: Session) -> int:
    midnight = datetime.utcnow().replace(hour=0, minute=0, second=0, microsecond=0)
    return db.query(models.SentEmail).filter(models.SentEmail.sent_at >= midnight).count()


def send_counted(db: Session, to: str, subject: str, body: str, kind: str) -> bool:
    """Send and record one email; kind is "account" or "digest". Commits."""
    if kind == "digest" and sent_today(db) >= EMAIL_DAILY_CAP:
        return False
    if not send_email(to, subject, body):
        return False
    db.add(models.SentEmail(kind=kind))
    db.commit()
    return True
