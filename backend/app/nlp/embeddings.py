"""Thin wrapper around the embedding model so the rest of the app never
touches it directly.

Model choice: all-MiniLM-L6-v2 — 80MB, runs fine on a CPU-only free-tier
dyno, and is the standard baseline for semantic-similarity tasks like this
one. Swap it for a bigger model later if match quality needs it; nothing
outside this file would need to change.

Runtime: fastembed (ONNX Runtime), not sentence-transformers + PyTorch. Same
model, same vectors, but PyTorch alone needs ~350 MB and peaked near 700 MB
encoding the jobs table, so Render's 512 MB free plan killed the server
mid-request and the browser only saw "Failed to fetch". fastembed loads in
~185 MB and peaks near 320 MB with batches of _BATCH_SIZE texts.

IMPORTANT — lazy loading
------------------------
Importing the runtime and loading the model takes seconds, far longer on a
throttled free-tier instance.

uvicorn must finish importing the app BEFORE it can bind a port, and hosts
like Render kill a deploy that hasn't opened a port in time. Importing it
at module scope therefore risks the deploy failing outright with
"No open ports detected". So the heavy import happens inside `_get_model()`,
on the first request that actually needs an embedding — long after the port
is open.

Embedding cache
---------------
Encoding is the expensive part of matching, and job descriptions basically
never change once ingested, so every embedding we compute is remembered:

  - warm_cache(texts) encodes anything new in ONE batch call, which is far
    faster than one call per text. The match router calls it before scoring.
  - embed(text) / embed_cached(text) are cache lookups that fall back to a
    single encode.

Before the cache existed, every /match request re-encoded the whole jobs table
one job at a time: ~57 seconds per page load on a free-tier instance. Now
repeat loads do no model work at all.

If the model can't be loaded — interrupted download, out of memory, no
network — the failure is remembered so we don't retry (and stall) 85 times in
one request, and callers fall back to a neutral score instead of 500ing.
"""

import hashlib
import threading
import traceback

import numpy as np

_MODEL_NAME = "sentence-transformers/all-MiniLM-L6-v2"

# Texts encoded per step. Bigger batches are barely faster but use far more
# memory (16 peaked at ~440 MB, fastembed's default of 256 at ~2 GB).
_BATCH_SIZE = 8

# Roughly 4x the number of jobs you'd have before moving to a real vector store.
_CACHE_LIMIT = 20_000

_cache: dict[str, np.ndarray] = {}
_hits = 0
_misses = 0

# Guards model loading and every encode call. FastAPI runs sync endpoints in a
# threadpool and the tokenizer underneath is not safe from two threads at once.
_lock = threading.RLock()

_model = None
_load_error: str | None = None
_load_failed = False


def _get_model():
    """
    Load the model on first use. Raises if it can't be loaded.

    On failure the state is remembered: later calls raise immediately instead
    of re-running the import (which would otherwise be retried once per job,
    turning one failure into 85 slow failures).
    """
    global _model, _load_error, _load_failed

    if _model is not None:
        return _model
    if _load_failed:
        raise RuntimeError(f"Embedding model unavailable: {_load_error}")

    with _lock:
        if _model is not None:
            return _model
        try:
            from fastembed import TextEmbedding

            # One thread: Render's free plan has a tenth of a CPU, and ONNX
            # Runtime would otherwise start a thread per host core.
            _model = TextEmbedding(_MODEL_NAME, threads=1)
        except Exception:
            _load_failed = True
            _load_error = traceback.format_exc()
            raise
    return _model


def is_available() -> bool:
    """True if the embedding model can be used right now."""
    try:
        _get_model()
        return True
    except Exception:
        return False


def load_error() -> str | None:
    """Traceback from the failed model load, or None if it's fine."""
    try:
        _get_model()
        return None
    except Exception:
        return _load_error


def _encode(texts: list[str]) -> np.ndarray:
    """L2-normalized vectors, one row per text."""
    with _lock:
        vectors = np.array(list(_get_model().embed(texts, batch_size=_BATCH_SIZE)))
    return vectors / np.linalg.norm(vectors, axis=1, keepdims=True).clip(min=1e-12)


def _key(text: str) -> str:
    return hashlib.blake2b((text or "").encode("utf-8"), digest_size=16).hexdigest()


def text_key(text: str | None) -> str:
    """Identifies a text's vector; saved next to it in the database."""
    return _key(text or "")


def seed_cache(text: str | None, stored: bytes | None, stored_key: str | None) -> None:
    """Reuse a vector saved in the database, if it was made from this exact text."""
    key = text_key(text)
    if stored and stored_key == key and key not in _cache:
        _store(text or "", np.frombuffer(stored, dtype=np.float32))


def _store(text: str, vector: np.ndarray) -> None:
    if len(_cache) >= _CACHE_LIMIT:
        # Crude eviction: drop everything rather than tracking LRU order.
        # Only reachable at tens of thousands of distinct texts.
        _cache.clear()
    _cache[_key(text)] = vector


def warm_cache(texts: list[str]) -> None:
    """Batch-encode every text that isn't cached yet, in a single model call."""
    global _misses

    missing: list[str] = []
    seen: set[str] = set()
    for text in texts:
        key = _key(text)
        if key in _cache or key in seen:
            continue
        seen.add(key)
        missing.append(text or "")

    if not missing:
        return

    vectors = _encode(missing)

    for text, vector in zip(missing, vectors):
        _store(text, vector)
    _misses += len(missing)


def embed(text: str) -> np.ndarray:
    """Embedding for `text` — computed once, then served from the cache."""
    return embed_cached(text)


def embed_cached(text: str) -> np.ndarray:
    global _hits, _misses

    text = text or ""
    cached = _cache.get(_key(text))
    if cached is not None:
        _hits += 1
        return cached

    vector = _encode([text])[0]

    _store(text, vector)
    _misses += 1
    return vector


def embed_batch(texts: list[str]) -> np.ndarray:
    return _encode(texts)


def cache_stats() -> dict:
    total = _hits + _misses
    return {
        "size": len(_cache),
        "limit": _CACHE_LIMIT,
        "hits": _hits,
        "misses": _misses,
        "hit_rate": round(_hits / total, 3) if total else 0.0,
        "model_loaded": _model is not None,
        "model_failed": _load_failed,
    }


def cosine_similarity(vec_a: np.ndarray, vec_b: np.ndarray) -> float:
    # Vectors are already L2-normalized (see _encode above),
    # so cosine similarity is just the dot product.
    return float(np.dot(vec_a, vec_b))


def preload() -> None:
    """
    Load the model now. Called from a background thread at startup so the
    first user request doesn't pay the import + model-load cost. Safe to call
    more than once.
    """
    try:
        _get_model()
    except Exception:
        pass
