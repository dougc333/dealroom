"""Extract contracts end to end: saved chunks -> LLM facts -> checked graph.

This module chains the phase-2 steps for one contract at a time:
    chunks JSON -> extract_header (pass 1) -> extract_chunk on every chunk
    (pass 2) -> build_contract_graph -> data/interim/facts/<contract>.json

Run it from the repository root (needs OPENAI_API_KEY in .env and the
chunks saved by `scripts/preview_chunks.py --all --save`):
    uv run python -m contract_graphrag.ingestion.extraction.extract --only VITAMIN

Why a whole contract fails at once: if the LLM fails on one chunk, the graph
would silently miss that chunk's facts, so nothing is written for that
contract and the run ends with exit code 1.
"""

import argparse
import json
import sys
from dataclasses import asdict, dataclass
from pathlib import Path

from openai import OpenAI
from pydantic import ValidationError

from contract_graphrag.config import get_settings
from contract_graphrag.graph_model.schema import ContractGraph
from contract_graphrag.ingestion.extraction.build import BuildReport, build_contract_graph, preamble
from contract_graphrag.ingestion.extraction.llm import ExtractionError, extract_chunk, extract_header

CHUNKS_DIR = Path("data/interim/chunks")  # written by phase 1
FACTS_DIR = Path("data/interim/facts")  # one graph per contract, not versioned
# The quote-check report of each contract, kept apart from the graphs because
# the clause check reads every .json in FACTS_DIR as a graph.
REPORTS_DIR = Path("data/interim/reports")


@dataclass
class TokenUsage:
    calls: int = 0
    input_tokens: int = 0
    output_tokens: int = 0


class _MeteredResponses:
    """Passes every parse call on and adds its token use to the meter."""

    def __init__(self, responses, usage: TokenUsage):
        self._responses = responses
        self._usage = usage

    def parse(self, **kwargs):
        response = self._responses.parse(**kwargs)
        self._usage.calls += 1
        used = getattr(response, "usage", None)  # absent on some fakes
        if used is not None:
            self._usage.input_tokens += used.input_tokens
            self._usage.output_tokens += used.output_tokens
        return response


class MeteredClient:
    """An OpenAI client wrapper that counts tokens.

    llm.py only ever calls client.responses.parse(...), so any object with
    that shape works in its place (duck typing): this one forwards the call
    to the real client and keeps the sum of tokens in `usage`, without
    changing llm.py.
    """

    def __init__(self, client):
        self.usage = TokenUsage()
        self.responses = _MeteredResponses(client.responses, self.usage)


def load_chunks(path: Path) -> list[dict]:
    """The chunks of one contract, in contract order."""
    chunks = json.loads(path.read_text(encoding="utf-8"))
    return sorted(chunks, key=lambda chunk: chunk["index"])


def extract_contract(chunks_path: Path, client, *, model: str) -> tuple[ContractGraph, BuildReport]:
    """The checked graph of one contract and the report of dropped facts.

    The file name (without .json) is the contract key, the same key phase 1
    used for the chunk ids. Raises ExtractionError, naming the chunk, if
    the LLM fails on any chunk.
    """
    chunks = load_chunks(chunks_path)
    if not chunks:
        raise ValueError(f"{chunks_path.name}: no chunks")
    # Pass 1: parties, title and dates from the preamble: chunk 0, joined with
    # the next chunks when chunk 0 is only a heading ("# EXHIBIT 10.1").
    pre = preamble(chunks)
    header_chunk = {"id": pre[0]["id"], "text": "\n\n".join(c["text"] for c in pre)}
    header = extract_header(header_chunk, client=client, model=model)
    # Pass 2: every chunk, the first one included, told who the parties are.
    facts = {chunk["id"]: extract_chunk(chunk, header.parties, client=client, model=model) for chunk in chunks}
    try:
        return build_contract_graph(chunks_path.stem, chunks, header, facts)
    except ValidationError as error:
        # ContractGraph rejected the merged facts: this contract fails, named,
        # and a batch run goes on with the next one.
        raise ExtractionError(f"{chunks_path.stem}: the graph is invalid: {error}") from error


def extract_to_file(
    chunks_path: Path, client, *, model: str, out_dir: Path, report_dir: Path | None = None
) -> tuple[ContractGraph, BuildReport]:
    """Extract one contract and write its graph to out_dir/<contract>.json
    (and, if report_dir is given, its quote-check report to report_dir).

    On failure the contract's old output is removed before the error is
    raised again, so a graph from an earlier run never looks current.
    """
    out = out_dir / chunks_path.name
    report_out = report_dir / chunks_path.name if report_dir else None
    try:
        graph, report = extract_contract(chunks_path, client, model=model)
    except ExtractionError:
        out.unlink(missing_ok=True)
        if report_out:
            report_out.unlink(missing_ok=True)
        raise
    out.write_text(graph.model_dump_json(indent=2), encoding="utf-8")
    if report_out:
        report_out.parent.mkdir(parents=True, exist_ok=True)  # report_dir
        report_out.write_text(json.dumps(asdict(report), indent=2), encoding="utf-8")
    return graph, report


def pending(paths: list[Path], out_dir: Path) -> list[Path]:
    """The chunk files whose contract has no graph in out_dir yet (--skip-existing)."""
    return [path for path in paths if not (out_dir / path.name).exists()]


def print_report(graph: ContractGraph, report: BuildReport) -> None:
    counts = graph.counts()
    print("  " + ", ".join(f"{name} {n}" for name, n in counts.items()))
    dropped = len(report.discarded_quotes) + len(report.unknown_parties) + len(report.value_mismatches)
    print(f"  facts kept {report.kept}, dropped {dropped}")
    for title, items in (
        ("quote not in its chunk", report.discarded_quotes),
        ("unknown party", report.unknown_parties),
        ("value not in its quote", report.value_mismatches),
        ("kept, quote does not name it", report.weak_quotes),
    ):
        for item in items:
            print(f"    {title}: {item}")


def main() -> None:
    # Command-line options: which contracts to extract.
    args = argparse.ArgumentParser(description="Extract graph facts from saved contract chunks.")
    args.add_argument("--only", help="extract only contracts whose file name contains this text")
    args.add_argument(
        "--skip-existing",
        action="store_true",
        help="leave out contracts that already have a graph (no LLM cost for them)",
    )
    opts = args.parse_args()

    paths = sorted(CHUNKS_DIR.glob("*.json"))
    if opts.only:
        paths = [p for p in paths if opts.only.upper() in p.name.upper()]
    if not paths:
        raise SystemExit(
            f"No chunks match {opts.only!r} in {CHUNKS_DIR}" if opts.only else f"No chunks in {CHUNKS_DIR}"
        )
    if opts.skip_existing:
        paths = pending(paths, FACTS_DIR)
        if not paths:
            raise SystemExit(f"Every selected contract already has a graph in {FACTS_DIR}")

    # One client for the whole run, built from .env, wrapped to count tokens.
    settings = get_settings()
    client = MeteredClient(OpenAI(api_key=settings.openai_api_key.get_secret_value()))

    failures = 0
    FACTS_DIR.mkdir(parents=True, exist_ok=True)
    for path in paths:
        print(path.stem)
        try:
            graph, report = extract_to_file(
                path, client, model=settings.llm_model, out_dir=FACTS_DIR, report_dir=REPORTS_DIR
            )
        except ExtractionError as error:
            # No graph for this contract (a partial one would look complete).
            failures += 1
            print(f"  FAILED: {error}")
            continue
        print_report(graph, report)

    usage = client.usage
    print(
        f"\n{len(paths) - failures} contracts written to {FACTS_DIR}, {failures} failed; "
        f"model {settings.llm_model}, {usage.calls} calls, "
        f"{usage.input_tokens} input + {usage.output_tokens} output tokens"
    )
    # Exit code 1 tells a script or CI that something went wrong.
    sys.exit(1 if failures else 0)


if __name__ == "__main__":
    main()
