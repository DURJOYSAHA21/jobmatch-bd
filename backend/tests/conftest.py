"""
Shared test setup.

- Every test session gets its own throwaway SQLite file, so tests never touch
  a real database.
- The embedding model (fastembed on ONNX Runtime) is
  replaced by a tiny bag-of-words fake. The matcher code under test is the
  real one; only the vectors are fake. This keeps the tests fast and lets CI
  run without the model.
"""
import hashlib
import os
import sys
import tempfile
from pathlib import Path

import numpy as np
import pytest

# Must be set before `app` is imported: app.config reads them at import time.
_DB_FILE = Path(tempfile.mkdtemp()) / "test.db"
os.environ["DATABASE_URL"] = f"sqlite:///{_DB_FILE.as_posix()}"
os.environ["ADMIN_KEY"] = "test-admin-key"
os.environ["SMTP_HOST"] = ""  # never send real email from tests

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from fastapi.testclient import TestClient  # noqa: E402

from app import models  # noqa: E402
from app.database import Base, SessionLocal, engine  # noqa: E402
from app.main import app  # noqa: E402
from app.nlp import embeddings  # noqa: E402

ADMIN_HEADERS = {"X-Admin-Key": "test-admin-key"}


def fake_embed(text: str) -> np.ndarray:
    """Deterministic 64-dim bag-of-words vector: shared words -> higher cosine."""
    vec = np.zeros(64)
    for word in (text or "").lower().split():
        vec[int(hashlib.md5(word.encode()).hexdigest(), 16) % 64] += 1.0
    norm = np.linalg.norm(vec)
    return vec / norm if norm else vec


@pytest.fixture(autouse=True)
def fake_embeddings(monkeypatch):
    monkeypatch.setattr(embeddings, "embed_cached", fake_embed)
    monkeypatch.setattr(embeddings, "embed", fake_embed)
    monkeypatch.setattr(embeddings, "warm_cache", lambda texts: None)
    monkeypatch.setattr(embeddings, "embed_batch", lambda texts: np.array([fake_embed(t) for t in texts]))
    monkeypatch.setattr(embeddings, "preload", lambda: None)


@pytest.fixture()
def client():
    """A test client on an empty database."""
    Base.metadata.drop_all(bind=engine)
    Base.metadata.create_all(bind=engine)
    with TestClient(app) as c:
        yield c


@pytest.fixture()
def seeded_client(client):
    """A test client with the 16 sample jobs loaded."""
    assert client.post("/jobs/seed").json()["status"] == "seeded"
    return client


@pytest.fixture()
def db():
    session = SessionLocal()
    try:
        yield session
    finally:
        session.close()


def make_profile(client, **fields):
    body = {
        "name": "Test Student",
        "education": "BSc in CSE",
        "skills": "Python, Django, SQL, PostgreSQL, Git",
        "interests": "backend development",
        "experience": "junior",
        "location": "Dhaka",
    }
    body.update(fields)
    res = client.post("/profile", json=body)
    assert res.status_code == 200, res.text
    return res.json()


__all__ = ["ADMIN_HEADERS", "fake_embed", "make_profile", "models"]
