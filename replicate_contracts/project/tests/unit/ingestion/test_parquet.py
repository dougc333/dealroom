"""Tests for writing chunks and their vectors to a Parquet file for OpenArch.

The vectors are random numbers: what is tested is the file (columns, types,
values), not the meaning of the vectors, so no API call is needed.
"""

import random

import pyarrow.parquet as pq
import pytest

from contract_graphrag.ingestion.chunking import Chunk, chunk_id
from contract_graphrag.ingestion.parquet import write_embeddings_parquet


def make_chunks(n: int) -> list[Chunk]:
    """n small chunks of a made-up contract, with real stable ids."""
    return [Chunk(chunk_id("test", i), i, f"{i + 1}. SECTION", f"Text of chunk {i}.") for i in range(n)]


def random_vectors(n: int, size: int = 1024) -> list[list[float]]:
    return [[random.random() for _ in range(size)] for _ in range(n)]


def test_round_trip(tmp_path):
    # tmp_path is a temporary folder that pytest creates for this test.
    chunks = make_chunks(3)
    vectors = random_vectors(3)

    path = write_embeddings_parquet(chunks, vectors, tmp_path / "embeddings.parquet")
    table = pq.read_table(path)

    # Exactly the columns of OpenArch's embedding schema, in this order.
    assert table.column_names == ["id", "type", "vector", "text", "location"]

    rows = table.to_pylist()  # one dict per row
    assert [r["id"] for r in rows] == [c.id for c in chunks]
    assert [r["text"] for r in rows] == [c.text for c in chunks]
    assert [r["vector"] for r in rows] == vectors  # float64: no precision lost
    assert all(r["type"] == "openai1024" for r in rows)
    assert all(r["location"] is None for r in rows)  # present but empty


def test_length_mismatch_raises(tmp_path):
    # 3 chunks but 2 vectors: one chunk would end up without a vector.
    with pytest.raises(ValueError):
        write_embeddings_parquet(make_chunks(3), random_vectors(2), tmp_path / "e.parquet")
