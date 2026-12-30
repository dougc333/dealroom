#!/usr/bin/env python3
"""Writes task_folders.json: for each task, its data room and which folders to read for which part of the work.

    python3 tools/task_folders.py            write the file
    python3 tools/task_folders.py --check    also measure it on the 370 questions of media-recap

The tasks only say "review the attached data room". They name no folder. Here the work is split into the areas of
dealroom_harness/checklists/deal.txt, and every area gets the folders whose NAMES fit. No answer key is read for that.
A folder is where to start, not a border: problems often lie between two folders."""
import json, re, sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
FIT = {
    "Ownership and authority": r"corporate|governance|capitali[sz]ation|equity|subsidiar|organi[sz]ation",
    "Transaction terms": r"transaction|merger agreement|signing|sale process|consents",
    "Earnings quality": r"financial (?:info|state|report|result)|finance|accounting|reporting",
    "Revenue and receivables": r"financial (?:info|state|report|result)|finance|accounting|commercial|revenue|contracts",
    "Forecast": r"financial (?:info|state|report|result)|finance|forecast|transaction|capital expenditure",
    "Debt and cash": r"debt|treasury|financing|liens|hedging|capital markets|financial (?:info|state|report|result)|finance",
    "Reserves and contingent liabilities": r"financial (?:info|state|report|result)|finance|accounting|litigation|legacy liabilities",
    "Material contracts": r"contract|commercial|supply|franchise|beverage|consents",
    "Litigation": r"litigation|claims|dispute|investigation",
    "Regulation and government": r"regulat|antitrust|government|permit|trade|sanction|export|safety|grants|pharmacy|clinical",
    "Tax": r"\btax\b",
    "Employees and benefits": r"employ|labou?r|benefits|human|compensation|talent|retention",
    "Intellectual property": r"intellectual|content rights|software|product technology|r&d",
    "Technology, privacy and security": r"privacy|cyber|\bdata\b|technology|\bit\b|security",
    "Property and environment": r"real estate|real property|facilities|environment|\behs\b|\bhse\b|right-of-way",
    "Insurance": r"insurance|risk management",
}
LISTS = r"transaction|merger agreement|signing"     # the disclosure schedules and the merger agreement
OTHER = "The business itself"


def areas(folders):
    names = [f["folder"] for f in folders]; out = {}
    if names == ["(root)"]: return {a: names for a in FIT}
    for area, rx in FIT.items(): out[area] = [n for n in names if re.search(rx, n, re.I)]
    used = {n for v in out.values() for n in v}; rest = [n for n in names if n not in used]
    if rest: out[OTHER] = rest
    return out


def questions():
    out, now = {}, None
    for line in (ROOT / "dealroom_harness/checklists/deal.txt").read_text(encoding="utf-8").split("\n"):
        if line.startswith("## "): now = line[3:].strip(); out[now] = []
        elif now and line.strip() and not line.startswith("#"): out[now].append(line.strip())
    return out


def build():
    ask, tasks = questions(), []
    for f in sorted((ROOT / "dealroom_data/harvey-labs/tasks").glob("*/*/task.json")):
        group, name = f.parent.parent.name, f.parent.name; t = json.loads(f.read_text(encoding="utf-8"))
        m = json.loads((ROOT / "manifests" / f"{group}__{name}" / "manifest.json").read_text(encoding="utf-8")); size = {x["folder"]: x["file_count"] for x in m["folders"]}
        lists = [n for n in size if re.search(LISTS, n, re.I)] or (["(root)"] if "(root)" in size else [])
        parts = [{"area": a, "folders": v, "files": sum(size[n] for n in v), "compare_with": [n for n in lists if n not in v], "questions": len(ask.get(a, []))} for a, v in areas(m["folders"]).items()]
        tasks.append({"task": f"{group}/{name}", "title": t["title"], "instructions": t["instructions"], "names_a_folder": False, "room": m["documents_dir"].split("/dealroom/")[-1], "files": m["file_count"], "types": m["by_extension"],
                      "tags": t["tags"], "deliver": sorted(t["deliverables"]), "schedules_in": lists, "parts": parts,
                      "whole_room": {"area": "Conflicts between documents", "questions": len(ask.get("Conflicts between documents", [])), "why": "The same fact can differ between any two folders."}})
    return tasks


def words(s): return {re.sub(r"(ies|es|s|ing|ed)$", "", w) for w in re.findall(r"[a-z]{4,}", s.lower())} - {"what", "which", "that", "with", "from", "does", "have", "were", "this", "there", "company"}


def check(tasks):
    """For every known question of media-recap: is the file with the answer in the folders of the areas that fit the question best?"""
    import sqlite3
    db = ROOT / "dealroom_data/search_demo/media-recap.db"
    con = sqlite3.connect(f"file:{db}?mode=ro&immutable=1", uri=True); top = lambda p: next((x for x in p.split("/") if re.match(r"\d+\.0[ _-]", x)), "?")
    part = {p["area"]: p for p in next(t for t in tasks if t["task"].endswith("media-recap"))["parts"]}; total = sum(json.loads((ROOT / "manifests/diligence__media-recap/manifest.json").read_text())["by_extension"].values())
    size = {x["folder"]: x["file_count"] for x in json.loads((ROOT / "manifests/diligence__media-recap/manifest.json").read_text())["folders"]}
    bag = {a: [words(q) for q in qs] + [words(a)] for a, qs in questions().items() if a in part}
    df = {}
    for qs in bag.values():
        for w in set().union(*qs): df[w] = df.get(w, 0) + 1
    qs = json.loads((ROOT / "search_app/questions.json").read_text(encoding="utf-8")); hits = {1: 0, 2: 0, 3: 0}; read = {1: 0, 2: 0, 3: 0}; spread = []; n = 0
    for q in qs:
        marks = ",".join(map(str, q["passages"][:900])); where = {top(r[0]) for r in con.execute(f"select distinct d.path from passages p join docs d on d.id=p.doc where p.id in ({marks})")} if marks else set()
        if not where: continue
        n += 1; spread.append(len(where)); w = words(q["question"])
        rank = sorted(bag, key=lambda a: -max(sum(1 / df[x] for x in w & b) for b in bag[a]))
        for k in hits:
            chosen = {f for a in rank[:k] for f in part[a]["folders"]}; hits[k] += bool(chosen & where); read[k] += sum(size[f] for f in chosen) / total
    print(f"{n} questions. The answer is in 1 folder: {sum(s == 1 for s in spread)}, in 2 or 3: {sum(2 <= s <= 3 for s in spread)}, in more: {sum(s > 3 for s in spread)}")
    for k in hits: print(f"best {k} area(s): answer inside {100 * hits[k] / n:.0f}%, files to read {100 * read[k] / n:.0f}% of the room")


if __name__ == "__main__":
    tasks = build(); (ROOT / "task_folders.json").write_text(json.dumps(tasks, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"{len(tasks)} tasks written to task_folders.json")
    for t in tasks:
        empty = [p["area"] for p in t["parts"] if not p["folders"]]; other = next((p["folders"] for p in t["parts"] if p["area"] == OTHER), [])
        print(f"- {t['task']}: {len(t['parts'])} parts" + (f"; no folder for {', '.join(empty)}" if empty else "") + (f"; {OTHER.lower()}: {', '.join(other)}" if other else ""))
    if "--check" in sys.argv: check(tasks)
