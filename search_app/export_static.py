#!/usr/bin/env python3
"""Export static JSON snapshots for search_app/ui so it runs cleanly on Vercel without server.py."""
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parent))

import boxes, excel, explain, extraction, failures, guide, lab, mix, rooms, search, sheets, table, tryout, walks  # noqa: E402

try:
    from harness import run as agent  # noqa: E402
except Exception:
    agent = None

OUT = HERE / "ui" / "public" / "static"
RUNS = HERE / "runs"
KEY = json.loads((HERE / "evidence.json").read_text()) if (HERE / "evidence.json").exists() else []


def saved_runs():
    out = []
    for f in sorted(RUNS.glob("*.json"), key=lambda f: -f.stat().st_mtime)[:30] if RUNS.exists() else []:
        try:
            r = json.loads(f.read_text())
            out.append({
                **{k: r[k] for k in ("id", "question", "mode", "budget", "spent", "status")},
                "model": r.get("model", "").split("/")[-1],
                "facts": len(r["facts"]),
                "calls": r["calls"] + r["cached"],
                "found": {
                    m: sum(
                        any(x in r["pages"][str(p)]["facts"] for p in t["opened"] if str(p) in r["pages"])
                        for x in r["facts"]
                    )
                    for m, t in r["methods"].items()
                },
            })
        except (ValueError, KeyError, OSError):
            pass
    return out


def dump_json(path: Path, data) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    if isinstance(data, (bytes, bytearray)):
        path.write_bytes(data)
    else:
        path.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)

    # 1. /api/state
    res = HERE / "results.json"
    state = {
        "ready": True,
        "key": False,
        "model": guide.MODEL.split("/")[-1],
        "models": {
            m: {"in": p[0], "out": p[1], "each": round((700 * p[0] + 130 * p[1]) / 1e6, 6)}
            for m, p in guide.PRICES.items()
        },
        "folder": "search_app/runs (static snapshot)",
        "questions": [{"question": e["question"], "facts": len(e["facts"])} for e in KEY],
        "current": None,
        "runs": saved_runs(),
        "results": json.loads(res.read_text())["result"]["all"] if res.exists() else None,
    }
    dump_json(OUT / "state.json", state)

    # 2. /api/benchmark + saved runs
    bench_file = HERE / "benchmark/index.json"
    dump_json(OUT / "benchmark.json", bench_file.read_bytes() if bench_file.exists() else {"rows": []})
    for r in state["runs"]:
        rf = RUNS / f"{r['id']}.json"
        if rf.exists():
            dump_json(OUT / "runs" / f"{r['id']}.json", rf.read_bytes())

    # 3. /api/agent
    if agent is not None:
        code, body, _ = agent.get("")
        if code == 200:
            dump_json(OUT / "agent.json", body)
    else:
        dump_json(OUT / "agent.json", {"ready": False, "current": None, "runs": [], "tools": [], "models": [], "defaults": {}})

    # 4. /api/bm25/example + its steps & clues
    if search.INDEX.exists():
        ex = explain.example()
        dump_json(OUT / "bm25_example.json", ex)
        steps_map = {}
        clues_map = {}
        for s in ex.get("steps", []):
            clue = s.get("clue", "")
            steps_map[f"{ex['question']}|{clue}"] = explain.explain(ex["question"], clue)
            p = s.get("passage")
            if isinstance(p, int) and p > 0:
                clues_map[str(p)] = explain.clues(p)
        dump_json(OUT / "bm25_steps.json", steps_map)
        dump_json(OUT / "bm25_clues.json", clues_map)

    # 5. Core read-only pages
    if search.INDEX.exists() and walks.OUT.exists():
        summary = boxes.summary()
        fail_data = failures.page()
        if summary and fail_data:
            summary["causes"] = {
                c: sum(r["cause"] == c for r in fail_data["rows"])
                for c in {r["cause"] for r in fail_data["rows"]}
            }
        if summary:
            dump_json(OUT / "summary.json", summary)
        if fail_data:
            dump_json(OUT / "failures.json", fail_data)
        q_data = table.page()
        if q_data:
            dump_json(OUT / "questions.json", q_data)

    if extraction.OUT.exists():
        dump_json(OUT / "extraction.json", extraction.page())
    dump_json(OUT / "rooms.json", rooms.page())
    if search.INDEX.exists():
        ex_data = excel.page()
        if ex_data:
            dump_json(OUT / "excel.json", ex_data)
        dump_json(OUT / "try_questions.json", tryout.page())
    dump_json(OUT / "lab.json", lab.overview())
    dump_json(OUT / "xlsx_books.json", sheets.books())
    xlsx_queries = sheets.queries()
    dump_json(OUT / "xlsx_queries.json", xlsx_queries)

    # 5b. Pre-compute /api/xlsx/search for all known questions + default query
    if search.INDEX.exists():
        try_qs = tryout.page().get("rows", [])
        xlsx_search_map = {}
        xlsx_search_map["RSU grant exceeded plan reserve|"] = sheets.find("RSU grant exceeded plan reserve", "", k=10)
        for row in try_qs:
            title = row["title"]
            qid = row["id"]
            xlsx_search_map[f"{title}|{qid}"] = sheets.find(title, qid, k=10)
        dump_json(OUT / "xlsx_search.json", xlsx_search_map)

        # Pre-compute /api/xlsx/tool for all ready S1 SQL queries (list_sheets, query_sql, read_range)
        xlsx_tool_map = {}
        def cache_tool(name, args):
            key = f"{name}::{json.dumps(args, sort_keys=True, ensure_ascii=False)}"
            if key not in xlsx_tool_map:
                code, out = sheets.tool({"tool": name, "args": args})
                if code == 200:
                    xlsx_tool_map[key] = out
        for r in xlsx_queries.get("rows", []):
            qobj = r.get("query")
            if not qobj:
                continue
            b, s, sql_str = qobj["book"], qobj["sheet"], qobj["sql"]
            cache_tool("list_sheets", {"workbook": b})
            cache_tool("query_sql", {"workbook": b, "sql": sql_str})
            cache_tool("read_range", {"workbook": b, "sheet": s, "start_row": 1, "end_row": 50})
        dump_json(OUT / "xlsx_tools.json", xlsx_tool_map)

    # 6. /api/boxes for bm25, beam, mcts (all table combinations for default set)
    boxes_index = {}
    if search.INDEX.exists() and walks.OUT.exists():
        for method in mix.METHODS:
            base = boxes.page(method, "", "", False, "")
            default_set = base.get("set", "")
            default_rerank = base.get("rerank", "")
            boxes_index[method] = {"default_set": default_set, "default_rerank": default_rerank, "keys": []}
            for row in base.get("table", []):
                k = row["key"]
                for ans in (False, True):
                    if ans and not row.get("answers", 0):
                        continue
                    fname = f"{k.replace('|', '_')}_a{int(ans)}.json"
                    data = boxes.page(method, default_set, k, ans, default_rerank)
                    dump_json(OUT / "boxes" / fname, data)
                    boxes_index[method]["keys"].append({"key": k, "answers": ans, "file": fname})
    dump_json(OUT / "boxes" / "index.json", boxes_index)

    files = list(OUT.rglob("*.json"))
    total_mb = sum(f.stat().st_size for f in files) / (1024 * 1024)
    print(f"Exported {len(files)} static files to {OUT} ({total_mb:.2f} MB)")


if __name__ == "__main__":
    main()
