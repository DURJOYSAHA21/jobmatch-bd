"""
The product only uses job sources whose terms allow it (design doc §6):
no scrapers, no faked browser User-Agent.
"""
from pathlib import Path

from app import config
from app.fetchers import manager
from conftest import ADMIN_HEADERS

FETCHERS = Path(manager.__file__).parent


def test_scraper_modules_are_gone():
    assert not (FETCHERS / "linkedin.py").exists()
    assert not (FETCHERS / "bdjobs.py").exists()


def test_only_licensed_sources():
    assert manager.VALID_SOURCES == {"jsearch"}


def test_fetch_rejects_scraper_sources(client):
    for source in ("linkedin", "bdjobs"):
        r = client.post(f"/jobs/fetch?source={source}", headers=ADMIN_HEADERS)
        assert r.status_code == 400


def test_user_agent_is_honest():
    assert config.USER_AGENT.startswith("JobMatchBD/1.0 (+")
    assert "Mozilla" not in config.USER_AGENT
