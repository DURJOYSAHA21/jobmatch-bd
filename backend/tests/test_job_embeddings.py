"""
Job embeddings are saved in the database when jobs are fetched, so the
Matches page only has to encode the profile. Encoding every job on Render's
free CPU took longer than the browser would wait.
"""
import asyncio

import numpy as np

from app.fetchers import manager
from app.nlp import embeddings
from conftest import fake_embed, models


def saved(db, title):
    db.expire_all()
    job = db.query(models.Job).filter_by(title=title).one()
    return job.embedding, job.embedding_key


def test_fetch_saves_vectors_and_redoes_them_when_the_description_changes(client, db):
    db.add(models.Job(title="Old Role", company="Acme", location="Dhaka", description="Django developer"))
    db.commit()

    assert asyncio.run(manager._save_job_embeddings(db)) == 1
    vector, key = saved(db, "Old Role")
    assert key == embeddings.text_key("Django developer")
    assert np.allclose(np.frombuffer(vector, dtype=np.float32), fake_embed("Django developer"))

    # Nothing new: no work.
    assert asyncio.run(manager._save_job_embeddings(db)) == 0

    db.query(models.Job).filter_by(title="Old Role").update({"description": "React developer"})
    db.commit()
    assert asyncio.run(manager._save_job_embeddings(db)) == 1
    assert saved(db, "Old Role")[1] == embeddings.text_key("React developer")


def test_a_saved_vector_is_only_used_for_the_text_it_was_made_from(monkeypatch):
    monkeypatch.setattr(embeddings, "_cache", {})
    vector = np.ones(4, dtype=np.float32)

    embeddings.seed_cache("React developer", vector.tobytes(), embeddings.text_key("Django developer"))
    assert embeddings._cache == {}

    embeddings.seed_cache("React developer", vector.tobytes(), embeddings.text_key("React developer"))
    assert np.array_equal(embeddings._cache[embeddings.text_key("React developer")], vector)
