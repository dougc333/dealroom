"""Fixed values of our OpenArch repository, shared by the client and the
ingestion (which writes the Parquet files OpenArch indexes)."""

# The root folder of the repository: everything is created under it.
ROOT_ID = "00000000-0000-0000-0000-000000000000"

# OpenArch cuts document names longer than this. A cut name no longer matches
# the full name we look it up by, so every run would create a new document.
MAX_NAME_LENGTH = 100

# The embedding type names the vector index in OpenArch. It is also part of
# the name of the embeddings document: "_e_" + type.
EMBEDDING_TYPE = "openai1024"
EMBEDDINGS_DOC_NAME = f"_e_{EMBEDDING_TYPE}"
