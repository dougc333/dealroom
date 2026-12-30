"""Make the trajectories behind the table 'All 75 test questions'.   python3 search_app/benchmark.py     free, about 2 minutes
Every question is searched by plain search, greedy and beam search once, and by MCTS five times because it uses chance.
Each search opens up to 100 passages. The numbers for 5, 10, 20, 30 and 60 are the first passages of that same search.
A number in the table is: facts found, added over all questions, divided by all facts. For MCTS it is the average of its five runs."""
import json, time
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
import search

HERE = Path(__file__).resolve().parent; OUT = HERE / "benchmark"
BUDGETS = (5, 10, 20, 30, 60, 100); SEEDS = 5
ROOM = None


def one(e):
    global ROOM
    ROOM = ROOM or search.Room(); t = time.time(); found = {}

    def trip(m, **settings):
        s = time.time(); opened, log = search.run(ROOM, m, e["question"], max(BUDGETS), **settings)
        return {"state": "done", "opened": opened, "log": log if m != "bm25" else [], "why": dict(ROOM.why), "parts": dict(ROOM.parts), "reads": {}, "answer": None, "error": "", "unread": 0, "seconds": round(time.time() - s, 1)}

    def facts(trips): return [sum(sum(bool(set(x["opened"][:b]) & set(f["passages"])) for f in e["facts"]) for x in trips) / len(trips) for b in BUDGETS]
    methods = {m: trip(m) for m in ("bm25", "greedy", "beam")}; seeds = [trip("mcts", seed=s) for s in range(SEEDS)]
    for m, x in methods.items(): found[m] = facts([x])
    found["mcts"] = facts(seeds); methods["mcts"] = seeds[0]
    run = {"id": "bench-" + e["issue"], "question": e["question"], "mode": "rules", "model": "", "budget": max(BUDGETS), "cap": 0, "status": "done", "error": "", "spent": 0, "calls": 0, "cached": 0, "seconds": round(time.time() - t, 1), "facts": [f["title"] for f in e["facts"]], "methods": methods, "seeds": seeds}
    (OUT / (e["issue"] + ".json")).write_text(json.dumps(run))
    return {"id": run["id"], "question": e["question"], "facts": len(e["facts"]), "files": e["files"], "found": found}


def main():
    OUT.mkdir(exist_ok=True); t = time.time()
    with ProcessPoolExecutor() as pool: rows = list(pool.map(one, json.loads((HERE / "evidence.json").read_text())))
    total = sum(r["facts"] for r in rows); (OUT / "index.json").write_text(json.dumps({"budgets": BUDGETS, "seeds": SEEDS, "facts": total, "rows": rows}))
    print(f"{len(rows)} questions, {total} facts, {time.time() - t:.0f} s")
    old = json.loads((HERE / "results.json").read_text())["result"]["all"]; same = True
    for m in ("bm25", "greedy", "beam", "mcts"):
        share = [sum(r["found"][m][i] for r in rows) / total for i in range(len(BUDGETS))]; same &= all(abs(s - old[m][str(b)]) < 1e-9 for s, b in zip(share, BUDGETS))
        print(f"{m:7}" + "".join(f"{100 * s:6.0f}%" for s in share))
    print("Same as the first measurement (results.json):", same)


if __name__ == "__main__": main()
