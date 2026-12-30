"""Tests for turning chunk texts into embedding vectors.

The real OpenAI client is replaced by a fake one with the same shape
(client.embeddings.create(...) -> response.data[i].embedding), so the tests
need no network, no API key and cost nothing.
"""

import math
from types import SimpleNamespace
from typing import cast

import pytest
from openai import OpenAI
from pydantic import ValidationError

from contract_graphrag.config import get_settings
from contract_graphrag.embeddings import embed_texts, embed_texts_cached

MODEL = "text-embedding-3-small"


class FakeEmbeddings:
    """Stands in for client.embeddings and records every call it receives."""

    def __init__(self, size: int):
        self.size = size  # length of the vectors it returns
        self.calls = []  # the keyword arguments of each call, in order

    def create(self, *, model, input, dimensions):
        self.calls.append({"model": model, "input": input, "dimensions": dimensions})
        # The texts are "text 0", "text 1", ...: each vector is filled with
        # its text's number, so the test can check that the order is kept.
        data = [
            SimpleNamespace(index=i, embedding=[float(text.split()[1])] * self.size) for i, text in enumerate(input)
        ]
        return SimpleNamespace(data=data)


def fake_client(size: int = 1024) -> SimpleNamespace:
    """A fake OpenAI client: only the `embeddings` attribute is needed."""
    return SimpleNamespace(embeddings=FakeEmbeddings(size))


def test_batches_and_keeps_order():
    texts = [f"text {i}" for i in range(250)]
    client = fake_client()

    vectors = embed_texts(texts, client=cast(OpenAI, client), model=MODEL, dimensions=1024, batch_size=100)

    # 250 texts in batches of 100: three calls of 100, 100 and 50 texts.
    assert [len(c["input"]) for c in client.embeddings.calls] == [100, 100, 50]
    # One vector per text, in the same order as the texts.
    assert len(vectors) == 250
    assert [v[0] for v in vectors] == [float(i) for i in range(250)]


def test_passes_model_and_dimensions():
    client = fake_client()

    embed_texts([f"text {i}" for i in range(5)], client=cast(OpenAI, client), model=MODEL, dimensions=1024)

    # Every call asks for the same model and for 1024-long vectors.
    for call in client.embeddings.calls:
        assert call["model"] == MODEL
        assert call["dimensions"] == 1024


def test_wrong_size_raises():
    # The API returns 1536-long vectors (its default) instead of 1024: the
    # OpenArch index would reject them, so stop before anything is uploaded.
    client = fake_client(size=1536)

    with pytest.raises(ValueError, match="1536"):
        embed_texts(["text 0"], client=cast(OpenAI, client), model=MODEL, dimensions=1024)


def test_unchanged_chunks_are_not_re_embedded(tmp_path):
    # The cache keeps one vector per (model, dimensions, text): a second run
    # over the same texts must not call the API at all.
    cache = tmp_path / "embedding_cache.json"
    texts = [f"text {i}" for i in range(3)]

    first = fake_client()
    vectors = embed_texts_cached(texts, client=cast(OpenAI, first), model=MODEL, dimensions=1024, cache_path=cache)
    assert [len(c["input"]) for c in first.embeddings.calls] == [3]

    second = fake_client()
    again = embed_texts_cached(texts, client=cast(OpenAI, second), model=MODEL, dimensions=1024, cache_path=cache)
    assert second.embeddings.calls == []  # everything came from the cache
    assert again == vectors

    # One text changed: only that one is sent, and the order is kept.
    third = fake_client()
    changed = ["text 0", "text 7", "text 2"]
    result = embed_texts_cached(changed, client=cast(OpenAI, third), model=MODEL, dimensions=1024, cache_path=cache)
    assert [c["input"] for c in third.embeddings.calls] == [["text 7"]]
    assert [v[0] for v in result] == [0.0, 7.0, 2.0]

    # Another model never reuses these vectors.
    fourth = fake_client()
    embed_texts_cached(texts, client=cast(OpenAI, fourth), model="another-model", dimensions=1024, cache_path=cache)
    assert [len(c["input"]) for c in fourth.embeddings.calls] == [3]


def test_repeated_texts_are_embedded_once(tmp_path):
    # Two chunks can have the same text (it happens in the real subset):
    # the API gets it once, and both chunks get the vector.
    client = fake_client()
    vectors = embed_texts_cached(
        ["text 1", "text 2", "text 1"],
        client=cast(OpenAI, client),
        model=MODEL,
        dimensions=1024,
        cache_path=tmp_path / "cache.json",
    )
    assert [c["input"] for c in client.embeddings.calls] == [["text 1", "text 2"]]
    assert [v[0] for v in vectors] == [1.0, 2.0, 1.0]


class ShortEmbeddings(FakeEmbeddings):
    """Answers with one vector fewer than the texts it was sent."""

    def create(self, **kwargs):
        response = super().create(**kwargs)
        response.data.pop()
        return response


def test_a_short_answer_fails_before_the_cache_is_written(tmp_path):
    # Fewer vectors than texts would pair a text with another's vector:
    # it must fail before anything reaches the cache file.
    cache = tmp_path / "cache.json"
    client = SimpleNamespace(embeddings=ShortEmbeddings(1024))
    with pytest.raises(ValueError, match="shorter"):
        embed_texts_cached(
            ["text 1", "text 2"], client=cast(OpenAI, client), model=MODEL, dimensions=1024, cache_path=cache
        )
    assert not cache.exists()


def test_a_failed_write_keeps_the_old_cache(tmp_path, monkeypatch):
    # The cache is written to a temporary file that then replaces the old
    # one. If the program stops while writing (Ctrl-C, crash), the old cache
    # must still be readable, or every later run would fail.
    cache = tmp_path / "cache.json"
    embed_texts_cached(["text 0"], client=cast(OpenAI, fake_client()), model=MODEL, dimensions=1024, cache_path=cache)
    before = cache.read_text()

    def crash(*args):
        raise KeyboardInterrupt  # stands in for Ctrl-C during the write

    monkeypatch.setattr("contract_graphrag.embeddings.os.replace", crash)
    with pytest.raises(KeyboardInterrupt):
        embed_texts_cached(
            ["text 5"], client=cast(OpenAI, fake_client()), model=MODEL, dimensions=1024, cache_path=cache
        )
    assert cache.read_text() == before


def cosine_similarity(a: list[float], b: list[float]) -> float:
    """How close two vectors point: 1 = same direction, 0 = unrelated.
    The same measure OpenArch's vector search uses to rank chunks."""
    dot = sum(x * y for x, y in zip(a, b, strict=True))
    return dot / (math.sqrt(sum(x * x for x in a)) * math.sqrt(sum(y * y for y in b)))


@pytest.mark.integration
def test_real_api_vectors_follow_meaning():
    # The fake client proves our logic; this test proves the real API works
    # with our key, model and size. It costs a fraction of a cent.
    try:
        settings = get_settings()
    except ValidationError:
        pytest.skip("no .env with OPENAI_API_KEY and the OpenArch settings")
    client = OpenAI(api_key=settings.openai_api_key.get_secret_value())

    question = "Can either party end the agreement early?"
    termination = "Either party may terminate this Agreement upon 30 days written notice."
    payment = "Client shall pay Excite a fee of $500,000 per quarter."

    vectors = embed_texts(
        [question, termination, payment],
        client=client,
        model=settings.embedding_model,
        dimensions=settings.embedding_dimensions,
    )

    # Shape: one vector per text, 1024 numbers each.
    assert len(vectors) == 3
    assert all(len(v) == 1024 for v in vectors)

    # Meaning: the question about ending the agreement is closer to the
    # termination clause than to the payment clause.
    to_termination = cosine_similarity(vectors[0], vectors[1])
    to_payment = cosine_similarity(vectors[0], vectors[2])
    print(f"\nquestion x termination: {to_termination:.3f}")
    print(f"question x payment:     {to_payment:.3f}")
    assert to_termination > to_payment
