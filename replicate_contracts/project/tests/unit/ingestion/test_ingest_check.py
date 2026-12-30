"""Tests for the check that runs after a contract is sent to OpenArch.

OpenArch reports no error when it cannot read a Parquet: it just indexes
nothing, or leaves the chunks of the previous run in place. check_indexed
must catch those cases. A fake client stands in for OpenArch, so no network.
"""

from typing import cast

import pytest

from contract_graphrag.ingestion.chunking import Chunk
from contract_graphrag.ingestion.ingest import check_indexed
from contract_graphrag.openarch.client import OpenArchClient

DOC_ID = "3bfb317e-1ba9-49d8-9021-4c368a649caa"
CHUNKS = [Chunk(id=f"id-{i}", index=i, section=None, text=f"text {i}") for i in range(3)]


class FakeOpenArch:
    """Answers wait_for_indexing and vector_search with fixed values."""

    def __init__(self, hits, indexing_done=True):
        self.hits = hits
        self.indexing_done = indexing_done

    def wait_for_indexing(self):
        return self.indexing_done

    def vector_search(self, vector, limit, doc_id):
        return self.hits[:limit]


def openarch(hits, indexing_done=True) -> OpenArchClient:
    """The fake, typed as the client check_indexed expects (cast changes nothing at run time)."""
    return cast(OpenArchClient, FakeOpenArch(hits, indexing_done))


def hits_for(chunks):
    return [{"sysembed_id": c.id, "sysembed_text": c.text} for c in chunks]


def test_passes_when_the_index_has_exactly_the_chunks_sent():
    check_indexed(openarch(hits_for(CHUNKS)), DOC_ID, CHUNKS, dimensions=4)


def test_fails_when_chunks_are_missing():
    with pytest.raises(RuntimeError, match="indexed 2"):
        check_indexed(openarch(hits_for(CHUNKS[:2])), DOC_ID, CHUNKS, dimensions=4)


def test_fails_when_old_chunks_are_left_over():
    extra = Chunk(id="id-9", index=9, section=None, text="old text")
    with pytest.raises(RuntimeError, match="indexed 4"):
        check_indexed(openarch(hits_for([*CHUNKS, extra])), DOC_ID, CHUNKS, dimensions=4)


def test_fails_when_the_index_still_has_the_previous_texts():
    # Same ids and same count as a previous run (ids are positional), but
    # the texts are the old ones: the new Parquet was not indexed.
    stale = [Chunk(id=c.id, index=c.index, section=None, text="old " + c.text) for c in CHUNKS]
    with pytest.raises(RuntimeError, match="previous"):
        check_indexed(openarch(hits_for(stale)), DOC_ID, CHUNKS, dimensions=4)


def test_fails_when_indexing_did_not_finish():
    with pytest.raises(RuntimeError, match="indexing"):
        check_indexed(openarch(hits_for(CHUNKS), indexing_done=False), DOC_ID, CHUNKS, dimensions=4)
