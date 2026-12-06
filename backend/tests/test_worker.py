"""
The worker replaces the daily GitHub Actions refresh. Its schedule lives in
the fetch_runs table, so restarts don't re-run a fetch (and spend the
RapidAPI quota) before it is due.
"""
from datetime import datetime, timedelta

import pytest

from app import models, worker
from app.worker import is_due, run_once

NOW = datetime(2026, 12, 6, 12)


def test_is_due():
    assert is_due(None, 72, NOW)
    assert not is_due(NOW - timedelta(hours=71), 72, NOW)
    assert is_due(NOW - timedelta(hours=72), 72, NOW)


@pytest.fixture()
def fake_work(monkeypatch):
    calls = []

    async def fake_fetch(db, source=None):
        calls.append(source)
        return {"status": "ok"}

    async def fake_maintenance(db):
        calls.append("maintenance")
        return {"embedded": 0}

    monkeypatch.setattr(worker, "fetch_and_store", fake_fetch)
    monkeypatch.setattr(worker, "daily_maintenance", fake_maintenance)
    monkeypatch.setattr(worker, "RAPIDAPI_KEY", "k")
    return calls


def test_run_once_survives_restart(client, db, fake_work):
    assert set(run_once(db, NOW)) == {"jsearch", "feeds", "maintenance"}
    # A new process reads the last runs from the database, not memory.
    assert run_once(db, NOW + timedelta(hours=1)) == []
    assert fake_work == ["jsearch", "feeds", "maintenance"]
    assert run_once(db, NOW + timedelta(hours=24)) == ["feeds", "maintenance"]


def test_run_once_records_errors(client, db, fake_work, monkeypatch):
    async def broken(db, source=None):
        raise RuntimeError("boom")

    monkeypatch.setattr(worker, "fetch_and_store", broken)
    assert "jsearch" in run_once(db, NOW)
    run = db.query(models.FetchRun).filter_by(source="jsearch").one()
    assert "boom" in run.error
    assert run.finished_at is not None


def test_jsearch_skipped_without_a_key(client, db, fake_work, monkeypatch):
    monkeypatch.setattr(worker, "RAPIDAPI_KEY", "")
    assert run_once(db, NOW) == ["feeds", "maintenance"]
    assert db.query(models.FetchRun).filter_by(source="jsearch").count() == 0
