"""Show how contracts are cut into chunks: parse -> clean -> chunking.

A tool for looking at the results by eye. With --save it also writes each
contract's chunks to data/interim/chunks/<contract>.json (not versioned), so
they can be read later without running the pipeline again.

Usage (from the repository root):
    uv run python scripts/preview_chunks.py VITAMIN            # summary + table
    uv run python scripts/preview_chunks.py VITAMIN --show 3   # + text of 3 chunks
    uv run python scripts/preview_chunks.py VITAMIN --save     # + write the JSON
    uv run python scripts/preview_chunks.py --all --save       # all 30 contracts
"""

import argparse
import json
from dataclasses import asdict
from pathlib import Path

from contract_graphrag.ingestion.chunking import Chunk, split_into_chunks
from contract_graphrag.ingestion.clean import clean_markdown
from contract_graphrag.ingestion.parse import parse_pdf
from contract_graphrag.ingestion.subset import select_subset

CUAD_DIR = Path("data/raw/CUAD_v1")
CHUNKS_DIR = Path("data/interim/chunks")


def save_chunks(chunks: list[Chunk], pdf: Path) -> Path:
    """Write the chunks of one contract to a readable JSON file."""
    CHUNKS_DIR.mkdir(parents=True, exist_ok=True)
    path = CHUNKS_DIR / f"{pdf.stem}.json"
    # asdict turns each Chunk into a plain dict; indent and ensure_ascii=False
    # keep the file easy to read in an editor.
    data = [asdict(c) for c in chunks]
    path.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")
    return path


def print_report(pdf: Path, text: str, chunks: list[Chunk], show: int) -> None:
    """Print the summary, the chunk table and the text of the first `show` chunks."""
    sizes = [len(c.text) for c in chunks]
    print(f"Contract: {pdf.name}")
    print(f"Clean text: {len(text):,} characters")
    if not chunks:
        print("Chunks: 0 (no text left after cleaning)")
        return
    print(f"Chunks: {len(chunks)} | size min {min(sizes)}, avg {sum(sizes) // len(sizes)}, max {max(sizes)}\n")

    # One line per chunk: position, size, section title.
    print(f"{'#':>3}  {'chars':>5}  section")
    for c in chunks:
        print(f"{c.index:>3}  {len(c.text):>5}  {c.section or '(preamble)'}")

    # Full text of the first N chunks, if asked.
    for c in chunks[:show]:
        print(f"\n{'=' * 80}\nchunk {c.index} | {c.section or '(preamble)'} | id {c.id}\n{'=' * 80}")
        print(c.text)


def main() -> None:
    # Read the command-line arguments.
    args = argparse.ArgumentParser(description=__doc__)
    args.add_argument("contract", nargs="?", help="part of the PDF file name, e.g. VITAMIN")
    args.add_argument("--all", action="store_true", help="run on all 30 contracts")
    args.add_argument("--show", type=int, default=0, help="print the text of N chunks")
    args.add_argument("--save", action="store_true", help="write the chunks to JSON")
    opts = args.parse_args()

    # Pick the contracts: all of the subset, or the one matching the name.
    subset = select_subset(CUAD_DIR)
    if opts.all:
        pdfs = subset
    elif opts.contract:
        pdfs = [p for p in subset if opts.contract.upper() in p.name.upper()]
        if len(pdfs) != 1:
            names = "\n  ".join(p.name for p in pdfs) or "(none)"
            raise SystemExit(f"Expected one contract matching {opts.contract!r}, found:\n  {names}")
    else:
        raise SystemExit("Give a contract name or --all")

    for pdf in pdfs:
        # Run the pipeline built so far, step by step.
        text = clean_markdown(parse_pdf(pdf))
        chunks = split_into_chunks(text, contract_key=pdf.stem)

        if opts.all:
            # Many contracts: one short line each instead of the full table.
            print(f"{len(chunks):>4} chunks  {pdf.name}")
        else:
            print_report(pdf, text, chunks, opts.show)

        if opts.save:
            path = save_chunks(chunks, pdf)
            if not opts.all:
                print(f"\nSaved to {path}")


if __name__ == "__main__":
    main()
