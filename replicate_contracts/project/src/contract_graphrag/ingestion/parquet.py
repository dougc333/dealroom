"""Write chunks and their vectors to a Parquet file that OpenArch can index.

OpenArch receives embeddings as a Parquet file (one row per chunk) attached
to the contract. The columns and their types follow OpenArch's embedding
schema (embedding.avsc), so they are declared here explicitly instead of
being guessed from the data.
"""

from pathlib import Path

import pyarrow as pa
import pyarrow.parquet as pq

from contract_graphrag.ingestion.chunking import Chunk
from contract_graphrag.openarch.constants import EMBEDDING_TYPE

# Where a chunk sits in the source file. OpenArch's reader expects the column;
# we do not track pages yet, so every row holds null.
_LOCATION = pa.struct([pa.field("text", pa.struct([pa.field("page", pa.int32()), pa.field("paragraph", pa.int32())]))])

_SCHEMA = pa.schema(
    [
        pa.field("id", pa.string(), nullable=False),  # the chunk's stable UUID
        pa.field("type", pa.string(), nullable=False),  # always EMBEDDING_TYPE
        pa.field("vector", pa.list_(pa.float64()), nullable=False),  # float64, as OpenArch expects
        pa.field("text", pa.string(), nullable=False),
        pa.field("location", _LOCATION, nullable=True),
    ]
)


def write_embeddings_parquet(
    chunks: list[Chunk],
    vectors: list[list[float]],
    path: Path,
    embedding_type: str = EMBEDDING_TYPE,
) -> Path:
    """Write one row per chunk (id, type, vector, text, location) and return the path.

    Raises ValueError if the number of vectors differs from the number of
    chunks, since a chunk without its vector cannot be searched.
    """
    if len(chunks) != len(vectors):
        raise ValueError(f"{len(chunks)} chunks but {len(vectors)} vectors")

    # Build the table column by column, with the types fixed by the schema.
    table = pa.table(
        {
            "id": [c.id for c in chunks],
            "type": [embedding_type] * len(chunks),
            "vector": vectors,
            "text": [c.text for c in chunks],
            "location": [None] * len(chunks),
        },
        schema=_SCHEMA,
    )

    path.parent.mkdir(parents=True, exist_ok=True)
    pq.write_table(table, path)
    return path
