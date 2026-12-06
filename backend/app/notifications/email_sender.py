"""
Email sender: Brevo's HTTP API when BREVO_API_KEY is set, otherwise SMTP.

Render's free plan blocks outbound SMTP ports (25, 465, 587), so production
on Render uses Brevo over HTTPS. With neither configured, send_email()
returns False and logs the email (local development): the app still works.
"""

from __future__ import annotations

import logging
import smtplib
from email.message import EmailMessage

import httpx

from app.config import (
    BREVO_API_KEY,
    SMTP_FROM,
    SMTP_HOST,
    SMTP_PASSWORD,
    SMTP_PORT,
    SMTP_USE_TLS,
    SMTP_USER,
)

logger = logging.getLogger(__name__)


BREVO_URL = "https://api.brevo.com/v3/smtp/email"


def email_configured() -> bool:
    return bool(SMTP_FROM and (BREVO_API_KEY or SMTP_HOST))


def _send_brevo(to: str, subject: str, body: str) -> bool:
    try:
        res = httpx.post(
            BREVO_URL,
            headers={"api-key": BREVO_API_KEY, "accept": "application/json"},
            json={
                "sender": {"email": SMTP_FROM, "name": "JobMatch BD"},
                "to": [{"email": to}],
                "subject": subject,
                "textContent": body,
            },
            timeout=30,
        )
    except httpx.HTTPError as exc:
        logger.warning("Brevo send to %s failed: %s", to, exc)
        return False
    if res.status_code >= 300:
        logger.warning("Brevo refused the email to %s: HTTP %s", to, res.status_code)
        return False
    logger.info("Sent email to %s via Brevo", to)
    return True


def send_email(to: str, subject: str, body: str) -> bool:
    """Send a plain-text email. Returns True on success."""
    to = (to or "").strip()
    if not to or "@" not in to:
        return False

    if not email_configured():
        # Local development has no SMTP: print the email, so its links
        # (verify, reset) can be opened. Production sets BREVO_API_KEY or SMTP_HOST.
        logger.warning("SMTP not configured, email not sent. To: %s | %s\n%s", to, subject, body)
        return False

    if BREVO_API_KEY:
        return _send_brevo(to, subject, body)

    msg = EmailMessage()
    msg["Subject"] = subject
    msg["From"] = SMTP_FROM
    msg["To"] = to
    msg.set_content(body)

    try:
        with smtplib.SMTP(SMTP_HOST, SMTP_PORT, timeout=30) as server:
            if SMTP_USE_TLS:
                server.starttls()
            if SMTP_USER:
                server.login(SMTP_USER, SMTP_PASSWORD)
            server.send_message(msg)
        logger.info("Sent match alert email to %s", to)
        return True
    except Exception as exc:
        logger.warning("Failed to send email to %s: %s", to, exc)
        return False
