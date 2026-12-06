import logging

from app.notifications.email_sender import send_email


def test_without_smtp_the_email_is_logged_for_local_development(caplog):
    with caplog.at_level(logging.WARNING):
        assert send_email("a@example.com", "Confirm", "Open http://localhost/?verify=abc") is False
    assert "?verify=abc" in caplog.text
