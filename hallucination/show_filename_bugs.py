"""Shows the invented-filename bugs. No model, no cost, no files changed.

    cd dealroom
    python3 hallucination/show_filename_bugs.py

On code without PR #57 every line says BUG. With it, every line says FIXED.
"""
import json
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from dealroom_harness.agent.compaction import compact_messages  # noqa: E402
from dealroom_harness.llm import ScriptedLM  # noqa: E402
from multiagent import agents  # noqa: E402
from multiagent.corpus import VDRRepository  # noqa: E402
from multiagent.llm import ScriptedModel  # noqa: E402
from multiagent.types import DealSpineCharter, DealTeamConfig, SubfolderDigest, WorkstreamSpec  # noqa: E402
from tools.file_numbers import FileNumbers  # noqa: E402

FOLDER = "4.0 Financial/4.1 Audits"
REAL = f"{FOLDER}/audited-financials-2024.txt"
INVENTED = f"{FOLDER}/2023 Audited Financials.xlsx"


def say(title: str, fixed: bool, detail: str) -> None:
    print(f"{'FIXED' if fixed else 'BUG  '}  {title}\n         {detail}")


with tempfile.TemporaryDirectory() as tmp:
    (Path(tmp) / FOLDER).mkdir(parents=True)
    (Path(tmp) / REAL).write_text("Audited financial statements for fiscal year 2024.", encoding="utf-8")
    repo = VDRRepository(tmp)
    lm = ScriptedModel([json.dumps(a) for a in (
        {"action": "read_document", "doc_id": REAL},
        {"action": "inspect_excel", "doc_id": INVENTED},
        {"action": "submit_finding", "title": "Missing 2023 audited financials", "severity": "Critical", "summary": "The file is missing.",
         "support_docs": [INVENTED], "quotes": [{"doc_id": INVENTED, "quote": "Audited financial statements for fiscal year 2023"}]})])
    seat = WorkstreamSpec("fin", "fin", "Finance", "Financial/Valuation", ".*", "Check the audits")
    found, _ = agents.run_workstream_specialist(seat, [SubfolderDigest(FOLDER, "4.0 Financial", 1, 0, 0, 10, "digest", [])],
                                                DealSpineCharter(), repo, lm, DealTeamConfig())
    flags = agents.canonicalize_findings(found)[0]
    error = lm.calls[2][-1]["content"]

print(f"The invented file: {INVENTED}\nThe only real file: {REAL}\n")
say("multiagent: an invented file as a red flag", not flags,
    f"kept as {flags[0].severity}, {len(flags[0].verified_quotes)} quotes, support: {flags[0].support_docs}" if flags else "not recorded")
say("multiagent: a wrong name returns the real ones", REAL in error, error[:150])

names = [f"Real_File_{i:03d}.docx" for i in range(60)]
chat = [{"role": "system", "content": "s"}, {"role": "user", "content": "Brief"}, {"role": "assistant", "content": "search"}, {"role": "user", "content": "\n".join(names)}]
for _ in range(12):
    chat += [{"role": "assistant", "content": "read"}, {"role": "user", "content": "clause text " * 700}]
try:
    after = agents._compact_specialist_messages(chat, doc_ids=names)
except TypeError:  # before PR #57
    after = agents._compact_specialist_messages(chat)
left = sum(n in "\n".join(m["content"] for m in after) for n in names)
say("multiagent: filenames after compaction", left == 60, f"{left} of 60 left")

odd = ["Audited Financials 2019.xlsx", "Lease (final).docx"]
chat = [{"role": "system", "content": "s"}, {"role": "user", "content": "Files: " + "; ".join(odd)}, {"role": "assistant", "content": "I look."},
        {"role": "user", "content": "Clause text. " * 6000}, {"role": "user", "content": "Go on."}]
out = compact_messages(chat, 2_000, ScriptedLM(["A summary that forgot every file name."]), "Go on.", files=FileNumbers(odd))
left = sum(n in "\n".join(m["content"] for m in out) for n in odd)
say("dealroom_harness: names with spaces after compaction", left == 2, f"{left} of 2 left")
