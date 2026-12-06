import logging

from app.notifications.email_sender import send_email


def test_without_smtp_the_email_is_logged_for_local_development(caplog):
    with caplog.at_level(logging.WARNING):
        assert send_email("a@example.com", "Confirm", "Open http://localhost/?verify=abc") is False
    assert "?verify=abc" in caplog.text


class _Resp:
    def __init__(self, status):
        self.status_code = status


def test_with_a_brevo_key_the_email_goes_through_brevos_http_api(monkeypatch):
    """Render's free plan blocks SMTP ports, so production sends over HTTPS."""
    from app.notifications import email_sender

    sent = {}

    def fake_post(url, headers, json, timeout):
        sent.update(url=url, headers=headers, json=json)
        return _Resp(201)

    monkeypatch.setattr(email_sender, "BREVO_API_KEY", "test-brevo-key")
    monkeypatch.setattr(email_sender, "SMTP_FROM", "alerts@example.com")
    monkeypatch.setattr(email_sender.httpx, "post", fake_post)

    assert email_sender.send_email("a@example.com", "Confirm", "Open the link") is True
    assert sent["url"] == "https://api.brevo.com/v3/smtp/email"
    assert sent["headers"]["api-key"] == "test-brevo-key"
    assert sent["json"]["sender"]["email"] == "alerts@example.com"
    assert sent["json"]["to"] == [{"email": "a@example.com"}]
    assert sent["json"]["subject"] == "Confirm"
    assert sent["json"]["textContent"] == "Open the link"


def test_a_brevo_error_or_timeout_is_reported_as_not_sent(monkeypatch):
    """send_counted() records an email only when it was sent, so failures must return False."""
    from app.notifications import email_sender

    monkeypatch.setattr(email_sender, "BREVO_API_KEY", "test-brevo-key")
    monkeypatch.setattr(email_sender, "SMTP_FROM", "alerts@example.com")
    monkeypatch.setattr(email_sender.httpx, "post", lambda *a, **k: _Resp(401))
    assert email_sender.send_email("a@example.com", "Confirm", "x") is False

    def timeout(*a, **k):
        raise email_sender.httpx.TimeoutException("slow")

    monkeypatch.setattr(email_sender.httpx, "post", timeout)
    assert email_sender.send_email("a@example.com", "Confirm", "x") is False
