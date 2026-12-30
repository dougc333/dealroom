"""Turn chunk texts into embedding vectors with the OpenAI API.

An embedding is a list of numbers that stands for the meaning of a text:
texts with similar meaning get similar vectors, which is what vector search
in OpenArch compares. The same model and size must be used for the chunks
and for the questions, otherwise their vectors cannot be compared.
"""

import hashlib
import json
import os
from pathlib import Path

from openai import OpenAI


def embed_texts(
    texts: list[str],
    client: OpenAI,
    model: str,
    dimensions: int,
    batch_size: int = 100,
) -> list[list[float]]:
    """Return one vector per text, in the same order as the texts.

    Texts are sent in batches of `batch_size` (one API call per batch).
    Raises ValueError if a vector does not have `dimensions` numbers, since
    the OpenArch index only accepts vectors of that size.
    """
    vectors: list[list[float]] = []
    for start in range(0, len(texts), batch_size):
        batch = texts[start : start + batch_size]
        # `dimensions` asks the model for shorter vectors than its default
        # (1536 for text-embedding-3-small); OpenArch's index is fixed at 1024.
        response = client.embeddings.create(model=model, input=batch, dimensions=dimensions)

        # Each result carries the position of its text in the batch; sorting
        # by it keeps the vectors aligned with the texts.
        for item in sorted(response.data, key=lambda d: d.index):
            if len(item.embedding) != dimensions:
                raise ValueError(f"Expected vectors of {dimensions} numbers, got {len(item.embedding)}")
            vectors.append(item.embedding)
    return vectors


def _cache_key(model: str, dimensions: int, text: str) -> str:
    """A short fingerprint of (model, size, text): same inputs, same key.

    The model and size are part of the key, so changing either never reuses
    an old vector. The text (not the chunk id) is the key because chunk ids
    are positional: a chunk added early shifts every later id, while the
    texts, and so their vectors, stay the same.
    """
    return hashlib.sha256(f"{model}|{dimensions}|{text}".encode()).hexdigest()


def embed_texts_cached(
    texts: list[str],
    client: OpenAI,
    model: str,
    dimensions: int,
    cache_path: Path,
    batch_size: int = 100,
) -> list[list[float]]:
    """Like embed_texts, but only texts never embedded before go to the API.

    Vectors are kept in a JSON file (key -> vector). Re-running ingestion on
    unchanged contracts then makes no API call; a changed chunk costs one.
    """
    cache: dict[str, list[float]] = {}
    if cache_path.exists():
        cache = json.loads(cache_path.read_text(encoding="utf-8"))

    keys = [_cache_key(model, dimensions, t) for t in texts]
    # Texts missing from the cache, each once even if repeated.
    missing = list(dict.fromkeys(t for t, k in zip(texts, keys, strict=True) if k not in cache))
    if missing:
        new_vectors = embed_texts(missing, client, model, dimensions, batch_size)
        for text, vector in zip(missing, new_vectors, strict=True):
            cache[_cache_key(model, dimensions, text)] = vector
        # Written to a temporary file first, which then replaces the cache
        # in one step: a stop halfway (Ctrl-C) never leaves a broken cache.
        cache_path.parent.mkdir(parents=True, exist_ok=True)
        temporary = cache_path.with_name(cache_path.name + ".tmp")
        temporary.write_text(json.dumps(cache), encoding="utf-8")
        os.replace(temporary, cache_path)

    # Every text now has a vector in the cache: return them in input order.
    return [cache[k] for k in keys]
