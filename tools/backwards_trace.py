#!/usr/bin/env python3
"""Write backwards_trace.md: every Ridgeline check, traced from its answer back to the source passages.

    python3 tools/backwards_trace.py

The issues, answers and search patterns are in evidence/<task>.json, written by hand from the answer key. The quotes
and line numbers are copied from the files by this script, which stops if a passage is no longer there. GRADING ONLY.
"""

from __future__ import annotations

import json
from pathlib import Path
import re
import sys
from typing import Any, Dict, List

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from tools.beamsearch_check import DEFAULT_SLUG, beam_facts, chunks, classify  # noqa: E402

RUN = "run-20261222-195145"
FAILED = {"d1_b28", "d1_b32", "d1_b33"}  # follow-ups this run lost to a timeout or an unusable reply
CAUSE = {
    "RETRIEVAL": "Failed: a passage was never found",
    "ASSEMBLY": "Failed: passages were found, but never by the same beam",
    "LOST": "Failed: the beam that had everything was lost to an error",
    "MODEL": "Failed: one beam had everything, but did not report it",
}


def squash(s: str) -> str:
    return re.sub(r"\s+", " ", s).strip()


def main() -> int:
    from dealroom_harness.data import load_vdr_corpus

    spec: Dict[str, Any] = json.loads((ROOT / "evidence" / f"{DEFAULT_SLUG}.json").read_text(encoding="utf-8"))
    folder = ROOT / "dealroom_data/harvey-labs/tasks" / spec["task_id"] / "documents"
    docs = {d.doc_id: d.text for d in load_vdr_corpus(folder)[0]}
    run = ROOT / "runs" / RUN / DEFAULT_SLUG
    contexts = json.loads((run / "deliverables" / "beamsearch_qa.json").read_text(encoding="utf-8"))
    verdicts = {v["id"]: v for v in json.loads((run / "record.json").read_text(encoding="utf-8"))["verdicts"]}
    per_beam = {c["beam_id"]: beam_facts(c["messages"], spec["facts"]) for c in contexts}
    seen_text: Dict[str, List[str]] = {}
    for c in contexts:
        for m in c["messages"]:
            if m["role"] == "user":
                for doc, text in chunks(m["content"]):
                    seen_text.setdefault(doc, []).append(squash(text))

    found = set().union(*per_beam.values())
    body: List[str] = []
    table: List[str] = []
    totals = [0, 0, 0]
    sizes: List[int] = []
    for item in spec["trace"]:
        rows: List[str] = []
        seen_n = 0
        other_n = 0
        for step in item["steps"]:
            name = step["file"]
            m = re.search(step["pattern"], docs[name])
            if not m:
                sys.exit(f"{item['id']}: '{step['fact']}' was not found in {name}")
            quote = squash(m.group(0))
            line = docs[name].count("\n", 0, m.start()) + 1
            seen = any(quote in t for t in seen_text.get(name, []))
            other = not seen and step.get("key") in found
            seen_n += seen
            other_n += other
            shown = quote if len(quote) <= 330 else quote[:330].rsplit(" ", 1)[0] + "…"
            rows.append(f"| {step['fact']} | `{name}`, line {line} | {shown.replace('|', chr(92) + '|')} | {'Yes' if seen else 'Same fact, another passage' if other else '**No**'} |")
        totals[0] += seen_n
        totals[1] += len(rows)
        totals[2] += other_n
        for name, patterns in item["enough"].items():
            for pattern in patterns:
                if not re.search(pattern, docs[name]):
                    sys.exit(f"{item['id']}: {name} does not hold /{pattern}/")
        need = list(item["enough"])
        if item["id"].startswith("Issue"):
            sizes.append(len(need))
        passed = sum(bool(verdicts[c]["passed"]) for c in item["checks"])
        table.append(f"| {item['id']} | {item['title']} | {len(need)} | {item['join']} | {seen_n + other_n} of {len(rows)} | {passed} of {len(item['checks'])} |")
        body += ["", f"## {item['id']}: {item['title']}", "", f"**Answer:** {item['answer']}", "", f"**How the facts combine:** {item['join']}.", "",
                 f"**Fewest files that hold every fact:** {', '.join(f'`{n}`' for n in need)}", "",
                 "| Fact needed | Source | Exact words | Seen by a beam? |", "|---|---|---|---|", *rows, "", "**Checks:**", ""]
        for c in item["checks"]:
            if verdicts[c]["passed"]:
                result = "Passed"
            elif c in spec["needs"]:
                result = CAUSE[classify(spec["needs"][c], per_beam, FAILED)[0]]
            else:
                result = "Failed"
            body.append(f"- {c}, {re.sub(r'^ISSUE_[0-9]+: ', '', verdicts[c]['title'])}: {result}")

    multi = sum(n > 1 for n in sizes)
    head = [
        "# Backwards trace: Project Ridgeline", "",
        f"**{multi} of the 13 issues need two files combined. The other {13 - multi} can be solved from one file, if the right parts of it are read.** Each check below is traced from its answer back to the facts it needs, then to the exact words in the source files.", "",
        "> **Grading only.** The answers come from the answer key. Never give this file to the solver.", "",
        f"- **Scope:** Ridgeline only. It covers 37 of the 50 checks: all 13 issues, plus 5 separate fact checks. The other 13 are about format and false alarms, so they have no source passage.",
        "- **Source:** the line number is from the text our tools extract from the file. It is not a page number. Many facts appear in several files; one good source is shown.",
        f"- **Seen by a beam?** Whether any beam in the recorded Beam Search run (`{RUN}`, 30 of 50) was shown these words, or the same fact in another passage.",
        "- **Written by hand:** the answers and the choice of passages need a lawyer's review. The quotes and line numbers are copied by code.", "",
        "## Summary", "", "| | Question | Fewest files | How the facts combine | Facts seen | Checks passed |", "|---|---|---:|---|---:|---:|", *table, "",
        f"Beams saw {totals[0] + totals[2]} of the {totals[1]} facts: {totals[0]} in these words and {totals[2]} in another passage. A check can pass without every fact, because the grader is sometimes lenient.",
    ]
    tail = ["", "## Found along the way", "", "These are not in the answer key.", "",
            "- **The $1.2M settlement has two different stories.** The workbook (line 56) says it settled the Harper Environmental claim. The litigation summary (lines 29 and 71) says it is unrelated to Harper and came from Clearwater. Someone should ask the seller.",
            "- **The fact sheet given to every beam has the wrong survival period.** It says 36 months for environmental and tax claims. The offer letter (lines 43 and 44) says 6 years.", "",
            "---", "Made by `python3 tools/backwards_trace.py` from `evidence/" + DEFAULT_SLUG + ".json`."]
    out = ROOT / "backwards_trace.md"
    out.write_text("\n".join(head + body + tail) + "\n", encoding="utf-8")
    print(f"Wrote {out.name}: {len(spec['trace'])} items, {totals[1]} passages, {totals[0]}+{totals[2]} seen; files per issue {sizes}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
