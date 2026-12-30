"""Run the four tools on the full graph and write what they return.

What: the questions of spec 5.2, each through the tool path the spec gives
for it, on the real Neo4j and OpenArch. For every call: the arguments, the
shape check against spec 5, and the size of the answer the LLM would read.

Why: the tool tests use a small graph whose answers are known; this run
shows the same tools on the 30 real contracts, which closes phase 4 (spec 9:
"on the fixture and on the full graph"). It costs one embedding per search
(well under US$ 0.001 in all) and never calls the chat LLM.

Run:
    uv run python -m contract_graphrag.chat.tools.check
"""

import json
import sys
from pathlib import Path

from neo4j import GraphDatabase
from openai import OpenAI

from contract_graphrag.chat.tools import filter_contracts, get_contract_details, get_graph_context, search_chunks
from contract_graphrag.config import get_settings
from contract_graphrag.http_client import open_http_client
from contract_graphrag.neo4j_db.config import get_neo4j_settings
from contract_graphrag.openarch.client import OpenArchClient
from contract_graphrag.openarch.config import get_openarch_settings
from contract_graphrag.openarch.vector_store import OpenArchVectorStore

REPORT = Path("docs/evaluation/phase-4-tools.md")

# The fields spec 5 promises, per tool: top level, then each list item.
SHAPES = {
    "search_chunks": ({"chunks"}, "chunks", {"text", "chunk_id", "doc_id", "score"}),
    "get_graph_context": ({"statements", "truncated", "chunks_without_facts", "hint"}, None, set()),
    "filter_contracts": (
        {"count", "contracts"},
        "contracts",
        {"doc_id", "title", "counterparties", "jurisdiction", "chunk_ids"},
    ),
    "get_contract_details": (
        {"doc_id", "title", "parties", "clauses", "jurisdiction", "amends", "amended_by"},
        "clauses",
        {"category", "text", "chunk_id", "binds", "benefits"},
    ),
}


def shape_problems(tool: str, data: dict) -> list[str]:
    """What the answer lacks against spec 5; an empty list means it is fine."""
    top, list_key, item_fields = SHAPES[tool]
    problems = [f"lacks {key}" for key in sorted(top - data.keys())]
    items = data.get(list_key, []) if list_key else []
    for i, item in enumerate(items):
        problems += [f"{list_key}[{i}] lacks {key}" for key in sorted(item_fields - item.keys())]
        if tool == "filter_contracts" and not item.get("chunk_ids"):
            problems.append(f"{list_key}[{i}] has no chunk_id to cite")
    # Spec 5.3: every answer carries chunk ids, so the final answer can cite.
    # The values are checked, not the text: field names contain "chunk_id" too.
    if not _cited(data):
        problems.append("no chunk_id to cite")
    return problems


def _cited(value) -> bool:
    """True if the answer holds at least one real chunk id (or a cited statement)."""
    if isinstance(value, dict):
        return any(
            (k == "chunk_id" and v)
            or (k == "chunk_ids" and v)
            or (k == "statements" and any(s.endswith("]") for s in v))
            or _cited(v)
            for k, v in value.items()
        )
    if isinstance(value, list):
        return any(_cited(v) for v in value)
    return False


def _short(data: dict) -> str:
    """The answer with long texts cut, for the report."""

    def cut(value):
        if isinstance(value, str) and len(value) > 90:
            return value[:90] + "…"
        if isinstance(value, list):
            return [cut(v) for v in value[:4]] + (["…"] if len(value) > 4 else [])
        if isinstance(value, dict):
            return {k: cut(v) for k, v in value.items()}
        return value

    return json.dumps(cut(data), indent=1, ensure_ascii=False)


def main() -> int:
    settings = get_settings()
    neo4j = get_neo4j_settings()
    auth = (neo4j.neo4j_user, neo4j.neo4j_password.get_secret_value())
    # Both close when the block ends, also if a call fails on the way.
    with open_http_client() as http, GraphDatabase.driver(neo4j.neo4j_uri, auth=auth) as driver:
        text = {
            "store": OpenArchVectorStore(OpenArchClient.from_settings(get_openarch_settings(), http)),
            "openai_client": OpenAI(api_key=settings.openai_api_key.get_secret_value(), http_client=http),
            "settings": settings,
        }
        calls: list[tuple[str, str, dict, dict]] = []  # (question, tool, args, answer)

        def call(question, tool, deps, **args):
            answer = tool(**args, **deps).model_dump(mode="json")
            calls.append((question, tool.__name__, args, answer))
            return answer

        # Spec 5.2, path "1 → answer" (with 2 to show the graph context).
        q = "Who owns the user data in the Vitamin Shoppe agreement?"
        found = call(q, search_chunks, text, query=q, k=5)
        call(q, get_graph_context, {"driver": driver}, chunk_ids=[c["chunk_id"] for c in found["chunks"]], hops=2)

        # Path "3 → answer".
        q = "How many contracts bind Excite to an anti-assignment clause?"
        call(q, filter_contracts, {"driver": driver}, party="Excite", clause_category="Anti-Assignment", side="BINDS")

        # Path "3 → 4 for each".
        q = "What obligations does Excite have in contracts governed by California law?"
        listed = call(q, filter_contracts, {"driver": driver}, party="Excite", jurisdiction="California")
        for contract in listed["contracts"]:
            call(q, get_contract_details, {"driver": driver}, doc_id=contract["doc_id"])

        # Path "1 → 2 → 4 if one contract dominates" (a vague question).
        q = "Which agreement caps liability for damages?"
        found = call(q, search_chunks, text, query=q, k=5)
        call(q, get_graph_context, {"driver": driver}, chunk_ids=[c["chunk_id"] for c in found["chunks"]], hops=1)
        call(q, get_contract_details, {"driver": driver}, doc_id=found["chunks"][0]["doc_id"])

        lines = [
            "# Phase 4: the tools on the full graph",
            "",
            "Written by `uv run python -m contract_graphrag.chat.tools.check`: the questions of spec 5.2, each "
            "through its tool path, on the 30 contracts in Neo4j and OpenArch. Size is the JSON the LLM "
            "would read (about 4 characters per token).",
            "",
            "| # | Tool | Arguments | Shape (spec 5) | Size (chars) |",
            "|---|---|---|---|---|",
        ]
        failed = 0
        for i, (_, tool, args, answer) in enumerate(calls, 1):
            problems = shape_problems(tool, answer)
            failed += bool(problems)
            shown = ", ".join(
                f"{k}={v!r}" if k != "chunk_ids" else f"chunk_ids=[{len(v)} ids]" for k, v in args.items()
            )
            lines.append(
                f"| {i} | `{tool}` | {shown} | {'ok' if not problems else '; '.join(problems)} "
                f"| {len(json.dumps(answer)):,} |"
            )
        question = None
        for i, (q, tool, _, answer) in enumerate(calls, 1):
            if q != question:
                lines += ["", f"## {q}"]
                question = q
            lines += ["", f"**{i}. `{tool}`**", "", "```json", _short(answer), "```"]
        REPORT.write_text("\n".join(lines) + "\n")

        print(f"{len(calls)} calls, {failed} with shape problems; report: {REPORT}")
        return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
