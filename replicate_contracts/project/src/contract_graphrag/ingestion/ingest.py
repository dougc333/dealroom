"""Ingest contracts: PDF -> chunks -> embeddings -> Parquet -> OpenArch.

This module chains every stage built so far, for one contract at a time:

    subset -> parse -> clean -> chunking -> embeddings -> parquet -> openarch

Run it from the repository root (needs Docker Compose and OPENAI_API_KEY):
    uv run python -m contract_graphrag.ingestion.ingest              # all 30
    uv run python -m contract_graphrag.ingestion.ingest --only VITAMIN
Running it again is safe: documents are updated in place, chunks replaced,
and unchanged chunk texts are not sent to OpenAI again (embedding cache).
"""

import argparse
import sys
import time
from dataclasses import dataclass
from pathlib import Path

from openai import OpenAI

from contract_graphrag.config import Settings, get_settings
from contract_graphrag.embeddings import embed_texts_cached
from contract_graphrag.http_client import open_http_client
from contract_graphrag.ingestion.chunking import Chunk, split_into_chunks
from contract_graphrag.ingestion.clean import clean_markdown
from contract_graphrag.ingestion.parquet import write_embeddings_parquet
from contract_graphrag.ingestion.parse import parse_pdf
from contract_graphrag.ingestion.subset import select_subset
from contract_graphrag.openarch.client import OpenArchClient, document_name
from contract_graphrag.openarch.config import get_openarch_settings
from contract_graphrag.openarch.constants import ROOT_ID

CUAD_DIR = Path("data/raw/CUAD_v1")
PARQUET_DIR = Path("data/interim/parquet")
EMBEDDING_CACHE = Path("data/interim/embedding_cache.json")  # text hash -> vector
CONTRACTS_FOLDER = "contracts"  # folder under the OpenArch root


@dataclass
class IngestResult:
    """What one ingested contract became in OpenArch."""

    doc_id: str  # the contract's document id (filter searches with it)
    n_chunks: int
    n_chars: int = 0  # total characters embedded (for the cost estimate)


def ingest_contract(
    pdf_path: Path,
    folder_id: str,
    oa: OpenArchClient,
    openai_client: OpenAI,
    settings: Settings,
) -> IngestResult:
    """Put one contract in OpenArch with its chunks, ready to be searched.

    Our side runs first (parse, chunks, OpenAI, Parquet), OpenArch only at
    the end: if anything on our side fails, OpenArch is left untouched. A
    failure in the OpenArch steps themselves can still leave a contract with
    its PDF but without (new) chunks; the check at the end reports it, and
    running again fixes it.
    Running it again updates the same document and replaces its chunks.
    Raises RuntimeError if the contract gives no chunks, or if OpenArch's
    index does not hold exactly the chunks sent (see check_indexed).
    """
    # The PDF file name is both the document name in OpenArch and the key of
    # the chunk ids; it must be unique, since chunk ids are global in OpenArch.
    contract_key = pdf_path.stem

    # 1. Our side: text, cleaned, cut into chunks.
    chunks = split_into_chunks(clean_markdown(parse_pdf(pdf_path)), contract_key=contract_key)
    if not chunks:
        # Would go in as a contract with a PDF and nothing to search.
        raise RuntimeError(f"{pdf_path.name}: no text left after cleaning, no chunks")

    # 2. One vector per chunk, from OpenAI (the only paid step); texts
    #    already embedded in an earlier run come from the local cache.
    vectors = embed_texts_cached(
        [c.text for c in chunks],
        client=openai_client,
        model=settings.embedding_model,
        dimensions=settings.embedding_dimensions,
        cache_path=EMBEDDING_CACHE,
    )

    # 3. The Parquet, written locally (kept in data/interim for review).
    parquet = write_embeddings_parquet(chunks, vectors, PARQUET_DIR / f"{contract_key}.parquet")

    # 4-6. OpenArch, all together: the contract document with its PDF, the
    # right to have embeddings, then the Parquet attached to it.
    # document_name: OpenArch cuts names over 100 characters, so a long file
    # name is shortened the same way on every run (or reruns would duplicate).
    doc_id = oa.get_or_create(folder_id, "SysFile", document_name(pdf_path.name))
    oa.set_file(doc_id, oa.upload(pdf_path, "application/pdf"))
    oa.add_mixin(doc_id, "SysHasEmbeddings")
    oa.put_embeddings(doc_id, oa.upload(parquet, "application/x-parquet"))

    # 7-8. Wait for OpenArch to index the Parquet, then check what it holds.
    check_indexed(oa, doc_id, chunks, settings.embedding_dimensions)
    return IngestResult(doc_id=doc_id, n_chunks=len(chunks), n_chars=sum(len(c.text) for c in chunks))


def check_indexed(oa: OpenArchClient, doc_id: str, chunks: list[Chunk], dimensions: int) -> None:
    """Raise RuntimeError unless OpenArch's index holds exactly these chunks.

    OpenArch returns no error for a Parquet it cannot read: it indexes zero
    rows, or, on a rerun, leaves the previous run's chunks in place. Those
    have the same ids and often the same count (ids are positional), so the
    count alone is not enough: each chunk's text is compared too.
    """
    if not oa.wait_for_indexing():
        raise RuntimeError(f"{doc_id}: OpenArch indexing did not finish in time")
    # Any non-zero vector works: every chunk of the document is asked for,
    # plus 10, so leftovers from an earlier, longer version show up too.
    probe = [0.0] * (dimensions - 1) + [1.0]
    hits = oa.vector_search(probe, limit=len(chunks) + 10, doc_id=doc_id)
    if len(hits) != len(chunks):
        raise RuntimeError(f"{doc_id}: sent {len(chunks)} chunks but OpenArch indexed {len(hits)}")
    indexed = {h["sysembed_id"]: h["sysembed_text"] for h in hits}
    if indexed != {c.id: c.text for c in chunks}:
        raise RuntimeError(f"{doc_id}: the index still has the previous chunks, not the ones sent")


def ingest_all(
    pdfs: list[Path], oa: OpenArchClient, openai_client: OpenAI, settings: Settings
) -> tuple[list[IngestResult], list[tuple[Path, str]]]:
    """Ingest every PDF; a failing contract is reported and the rest go on.

    Returns the results of the contracts that went in, and (pdf, error)
    for those that failed.
    """
    folder_id = oa.get_or_create(ROOT_ID, "SysFolder", CONTRACTS_FOLDER)
    results: list[IngestResult] = []
    failures: list[tuple[Path, str]] = []
    for pdf in pdfs:
        start = time.perf_counter()
        try:
            result = ingest_contract(pdf, folder_id, oa, openai_client, settings)
        except Exception as error:  # any failure: note it, keep going
            failures.append((pdf, f"{type(error).__name__}: {error}"))
            print(f"FAILED       {time.perf_counter() - start:5.1f}s  {pdf.name}: {error}")
            continue
        results.append(result)
        print(f"{result.n_chunks:>4} chunks  {time.perf_counter() - start:5.1f}s  {pdf.name}")
    return results, failures


def main() -> None:
    # Command-line options: which contracts to ingest.
    args = argparse.ArgumentParser(description="Ingest CUAD contracts into OpenArch.")
    args.add_argument("--only", help="ingest only contracts whose file name contains this text")
    opts = args.parse_args()

    pdfs = select_subset(CUAD_DIR)
    if opts.only:
        pdfs = [p for p in pdfs if opts.only.upper() in p.name.upper()]
    if not pdfs:
        raise SystemExit(f"No contract matches {opts.only!r}" if opts.only else f"No contract found in {CUAD_DIR}")

    # One set of clients for the whole run, built from .env.
    settings = get_settings()
    with open_http_client() as http:
        oa = OpenArchClient.from_settings(get_openarch_settings(), http)
        openai_client = OpenAI(api_key=settings.openai_api_key.get_secret_value())
        results, failures = ingest_all(pdfs, oa, openai_client, settings)

    # Totals. Cost estimate: about 4 characters per token, US$ 0.02 per
    # million tokens (text-embedding-3-small); cached texts cost nothing,
    # so this is the cost of a run with an empty cache.
    chars = sum(r.n_chars for r in results)
    print(
        f"\n{len(results)} contracts, {sum(r.n_chunks for r in results)} chunks, "
        f"{len(failures)} failed; full-run cost about US$ {chars / 4 / 1e6 * 0.02:.4f}"
    )
    for pdf, error in failures:
        print(f"  FAILED {pdf.name}: {error}")
    # Exit code 1 tells a script or CI that something went wrong.
    sys.exit(1 if failures else 0)


if __name__ == "__main__":
    main()
