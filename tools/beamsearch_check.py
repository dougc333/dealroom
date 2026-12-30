#!/usr/bin/env python3
"""Find where Beam Search lost each expected fact: retrieval, context assembly, or the model itself. No GPU needed.

    python3 tools/beamsearch_check.py --first-look     # what beam_search hands its beams, before any model call
    python3 tools/beamsearch_check.py --cover          # what beam_cover puts in front of its beams
    python3 tools/beamsearch_check.py runs/<run_id>    # what a finished run retrieved, assembled and reported

GRADING ONLY. evidence/<task>.json is written from the answer key: it lists the passages each check needs. Nothing
in dealroom_harness/ may read it, or the solver would be told the answers.

  RETRIEVAL  a needed passage never reached any beam
  ASSEMBLY   every passage was retrieved, but never all in one model call
  LOST       a beam had everything, but a timeout or unusable reply ended it
  MODEL      a beam had everything and finished, but the memo still failed the check
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path
import re
import sys
from typing import Any, Dict, List, Set, Tuple

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

DEFAULT_SLUG = "corporate-ma__review-data-room-red-flag-review"
_CHUNK_RE = re.compile(r"^(?:\[\d+\] doc_id=(?P<hit>.+?) \| start_line=|Document (?P<win>.+?) \(lines \d+-\d+ )", re.M)


def chunks(text: str) -> List[Tuple[str, str]]:
    """Split retrieved text into (file, passage) pairs."""
    marks = list(_CHUNK_RE.finditer(text))
    ends = [m.start() for m in marks[1:]] + [len(text)]
    return [(m.group("hit") or m.group("win"), text[m.start():e]) for m, e in zip(marks, ends)]


def facts_in(passages: List[Tuple[str, str]], facts: Dict[str, Any]) -> Set[str]:
    return {
        k for k, f in facts.items()
        if any(doc in f["files"] and re.search(f["pattern"], text) for doc, text in passages)
    }


def beam_facts(messages: List[Dict[str, str]], facts: Dict[str, Any]) -> Set[str]:
    # Only text returned by tools counts: not the instructions, the fact sheet or the model's own words.
    return facts_in([c for m in messages if m["role"] == "user" for c in chunks(m["content"])], facts)


def review_facts(transcript: List[Dict[str, Any]], facts: Dict[str, Any]) -> Set[str]:
    found: Set[str] = set()
    doc = ""
    for e in transcript:
        if e.get("event") == "tool_call":
            doc = str((e.get("args") or {}).get("doc_id") or "")
        elif e.get("event") == "tool_result":
            text = str(e.get("content") or "")
            try:
                text = json.dumps(json.loads(text), ensure_ascii=False).replace("\\n", "\n")
            except ValueError:
                pass
            named = [doc] if doc else [d for f in facts.values() for d in f["files"] if d in text]
            found |= facts_in([(d, text) for d in named], facts)
    return found


def classify(
    need: List[str], per_beam: Dict[str, Set[str]], failed: Set[str] = frozenset()  # type: ignore[assignment]
) -> Tuple[str, List[str], List[str]]:
    """Return (where it stands, facts never retrieved, beams that held everything)."""
    seen = set().union(*per_beam.values()) if per_beam else set()
    missing = [n for n in need if n not in seen]
    together = [b for b, got in per_beam.items() if set(need) <= got]
    if missing:
        return "RETRIEVAL", missing, together
    if not together:
        return "ASSEMBLY", missing, together
    return ("LOST" if set(together) <= failed else "MODEL"), missing, together


def first_look_facts(slug: str, facts: Dict[str, Any], width: int) -> Dict[str, Set[str]]:
    from dealroom_harness import adapters
    from dealroom_harness.data import load_vdr_corpus
    from dealroom_harness.pipelines.beam_explorer import BeamConfig, BeamExplorer
    from dealroom_harness.pipelines.beamsearch_qa import first_look
    from dealroom_harness.types import DealBaselineCard

    tasks = ROOT / "dealroom_data" / "harvey-labs" / "tasks"
    docs, _ = load_vdr_corpus(tasks / slug.replace("__", "/") / "documents")
    index = adapters.run_build_room_index(docs)

    def search(q: str, k: int = 8, folder: Any = None) -> Any:
        return adapters.run_search_room(index, q, k=k, folder=folder)

    def read(d: str, start_line: int = 1) -> Any:
        return adapters.run_read_doc(index, d, start_line=start_line)

    explorer = BeamExplorer(
        baseline=DealBaselineCard(), docs_by_id={d.doc_id: d for d in docs}, search_fn=search, read_fn=read,
        lm=lambda m: "", config=BeamConfig(beam_width=width),
    )
    out: Dict[str, Set[str]] = {}
    for i, b in enumerate(explorer.seed_initial_beams(), 1):
        text, _ = first_look(b.question, search, read, query=b.query, doc_id=b.doc_id, start_line=b.start_line)
        out[f"beam {i}"] = facts_in(chunks(text), facts)
    return out


def load_spec(slug: str) -> Dict[str, Any]:
    path = ROOT / "evidence" / f"{Path(slug).name}.json"
    return json.loads(path.read_text(encoding="utf-8")) if path.is_file() else {}


def diagnose(folder: Path) -> Dict[str, Any]:
    """Say where each check of a finished Beam Search run stands. Returns {} if the run or task cannot be checked."""
    spec = load_spec(folder.name)
    files = {n: folder / "deliverables" / f"{n}.json" for n in ("beamsearch_qa", "beam_trace", "beamsearch_review")}
    if not spec or not files["beamsearch_qa"].is_file() or not (folder / "record.json").is_file():
        return {}
    facts, needs = spec["facts"], spec["needs"]
    per_beam = {c["beam_id"]: beam_facts(c["messages"], facts) for c in json.loads(files["beamsearch_qa"].read_text(encoding="utf-8"))}
    trace = json.loads(files["beam_trace"].read_text(encoding="utf-8"))
    # Older runs have no "error" field; there, an unproven follow-up kept its question as its title.
    failed = {
        b["beam_id"] for level in trace["frontier_history"] for b in level
        if b.get("error") or ("error" not in b and b["status"] == "unsubstantiated" and b["finding_title"] == b["question"][:100])
    }
    if files["beamsearch_review"].is_file():
        per_beam["review"] = review_facts(json.loads(files["beamsearch_review"].read_text(encoding="utf-8"))["transcript"], facts)
    verdicts = {v["id"]: v for v in json.loads((folder / "record.json").read_text(encoding="utf-8"))["verdicts"]}
    checks: Dict[str, Any] = {}
    counts: Dict[str, int] = {}
    for cid, need in needs.items():
        if cid not in verdicts:
            continue
        where, missing, together = classify(need, per_beam, failed)
        passed = bool(verdicts[cid]["passed"])
        state = "PASS" if passed else where
        counts[state] = counts.get(state, 0) + 1
        checks[cid] = {
            "state": state,
            "lucky": passed and where not in ("MODEL", "LOST"),
            "title": verdicts[cid]["title"],
            "facts": [{"fact": facts[n]["fact"], "files": facts[n]["files"], "beams": [b for b, g in per_beam.items() if n in g]} for n in need],
            "together": together,
        }
    seen = set().union(*per_beam.values()) if per_beam else set()
    return {"checks": checks, "counts": counts, "facts_seen": len(seen), "facts_total": len(facts), "coverage": trace.get("coverage") or {}}


def explain(check: Dict[str, Any]) -> str:
    missing = [f["fact"] for f in check["facts"] if not f["beams"]]
    if missing:
        return "never retrieved: " + "; ".join(missing)
    if not check["together"]:
        return "never in one call: " + "; ".join(f"{f['fact']} ({', '.join(f['beams'])})" for f in check["facts"])
    return "all in: " + ", ".join(check["together"])


def cover_facts(slug: str, facts: Dict[str, Any]) -> Dict[str, Set[str]]:
    """What beam_cover puts in front of its beams, without the look-ups the model would ask for."""
    from dealroom_harness import adapters
    from dealroom_harness.data import load_vdr_corpus

    docs, _ = load_vdr_corpus(ROOT / "dealroom_data" / "harvey-labs" / "tasks" / slug.replace("__", "/") / "documents")
    res = adapters.run_beamsearch_cover({d.doc_id: d for d in docs}, lambda q, k=8: [], lambda m: '{"findings": [], "look_up": []}')
    return {c["beam_id"]: beam_facts(c["messages"], facts) for c in res.contexts}


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("run", nargs="?", help="run folder, for example runs/run-20261222-195145")
    ap.add_argument("--first-look", action="store_true", help="what beam_search starts with; needs no run")
    ap.add_argument("--cover", action="store_true", help="what beam_cover puts in front of its beams; needs no run")
    ap.add_argument("--width", type=int, default=8, help="beam width for --first-look")
    ap.add_argument("--slug", default=DEFAULT_SLUG)
    args = ap.parse_args()
    if sum((bool(args.run), args.first_look, args.cover)) != 1:
        ap.error("give a run folder, --first-look or --cover")

    if args.run:
        res = diagnose(Path(args.run) / args.slug)
        if not res:
            ap.error("this run cannot be checked: it needs beamsearch_qa.json, record.json and an evidence file for the task")
        for cid, c in res["checks"].items():
            why = "" if c["state"] == "PASS" and not c["lucky"] else ("[passed anyway] " if c["lucky"] else "") + explain(c)
            print(f"{cid}  {c['state']:<9}  {c['title'][:62]:<62}  {why}")
        print(f"\nFacts retrieved: {res['facts_seen']} of {res['facts_total']}.  " + ", ".join(f"{k}: {v}" for k, v in sorted(res["counts"].items())))
        return 0

    spec = load_spec(args.slug)
    if not spec:
        ap.error(f"no evidence file for {args.slug}")
    facts = spec["facts"]
    per_beam = cover_facts(args.slug, facts) if args.cover else first_look_facts(args.slug, facts, args.width)
    counts: Dict[str, int] = {}
    for cid, need in spec["needs"].items():
        where, missing, together = classify(need, per_beam)
        state = "READY" if where == "MODEL" else where
        counts[state] = counts.get(state, 0) + 1
        check = {"facts": [{"fact": facts[n]["fact"], "beams": [b for b, g in per_beam.items() if n in g]} for n in need], "together": together}
        print(f"{cid}  {state:<9}  {explain(check)}")
    seen = set().union(*per_beam.values())
    print(f"\nFacts retrieved: {len(seen)} of {len(facts)}.  " + ", ".join(f"{k}: {v}" for k, v in sorted(counts.items())))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
