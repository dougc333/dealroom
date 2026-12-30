"""Beam search and MCTS, by the rules only, on all questions with a known answer. Free. Saves walks.json for the two animated pages.
    python3 search_app/walks.py        takes about 10 minutes
Also works out why a right passage was never opened: a path that led to it was dropped, the search ran out of passages before opening it, or no clue led there."""
import json, time
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
import search

try: import lab
except ImportError: lab = None  # in the Colab notebook

HERE = Path(__file__).resolve().parent; OUT = HERE / "walks.json"; BUDGET, WIDTH, BRANCH, DEPTH = 100, 4, 3, 4


def paths_of(method, log):
    """Every path in the order it was tried, with the round (beam) or walk (MCTS) it belongs to."""
    if method == "beam":
        r = 0
        for at in log:
            r += at["level"] == 0
            for _, p in at["tried"]: yield p, r
    else:
        for i, at in enumerate(log, 1):
            for j in range(len(at["played"]) + 1): yield at["path"] + at["played"][:j], i


def missed(room, method, log, seen):
    """Passages that a clue led to but that were never opened, with the path to them. Looking up is free, so this opens nothing new."""
    dropped, waiting, starts = {}, {}, 0
    if method == "mcts":
        nodes = {tuple(p): p for p, _ in paths_of(method, log) if p}; have = {p[0] for p in nodes.values()}
        for p in room.first(len(have) + 8): waiting.setdefault(p, [p])
        for p in nodes.values():
            if len(p) < 5:
                for n in search.next_passages(room, p, 4): waiting.setdefault(n, p + [n])
        return {"stopped": waiting}
    for i, at in enumerate(log):
        starts += WIDTH * BRANCH if at["level"] == 0 else 0
        if at["kept"] is None:  # the last passage was opened here: what was still to come?
            for p in [[p] for p in room.first(starts)[starts - WIDTH * BRANCH:]] if not at["level"] else [p + [n] for p in log[i - 1]["kept"] for n in search.next_passages(room, p, BRANCH)]: waiting.setdefault(p[-1], p)
            continue
        kept = {tuple(p) for p in at["kept"]}
        for _, p in at["tried"]:
            into = dropped if tuple(p) not in kept else waiting if at["level"] + 1 == DEPTH else None
            if into is not None:
                for n in search.next_passages(room, p, BRANCH): into.setdefault(n, p + [n])
    return {"dropped": dropped, "stopped": waiting}


def one(room, method, q, helper=None):
    room.guide = helper; room.start(q["question"], BUDGET); log = []; good = set(q["passages"])
    try: search.METHODS[method](room, log, **({"width": WIDTH, "branch": BRANCH, "depth": DEPTH} if method == "beam" else {}))
    except StopIteration: pass
    opened = list(room.opened); first = next((p for p in opened if p in good), None); row = {"opened": opened, "trail": [], "turn": 0, "cause": ""}
    if first: row["trail"], row["turn"] = next(((p, r) for p, r in paths_of(method, log) if p and p[-1] == first), ([first], 0))
    else:
        for cause, m in missed(room, method, log, set(opened)).items():
            hit = next((m[p] for p in m if p in good), None)
            if hit: row.update(cause=cause, trail=hit); break
        else: row["cause"] = "nolead"
    row["clues"] = [room.why.get(f"{a}>{b}", "") for a, b in zip(row["trail"], row["trail"][1:])]
    return row


def batch(job):
    method, ids = job; room = search.Room(); out = {}
    for i in ids: out[i] = one(room, method, lab.BY_ID[i]); room.pages.clear(); room.clue.clear()
    return method, out


def with_meaning(job):
    """For the notebook: tree searches that also start from passages found by meaning. No model is needed any more."""
    import mix
    index, method, qs = job; room = search.Room(index); out = {}
    for q, near in qs: out[q["id"]] = one(room, method, q, mix.Helper(near)); room.pages.clear(); room.clue.clear()
    return method, out


def parts():
    """The questions that need several facts: at which place each fact was opened, from the saved benchmark."""
    out = {"bm25": [], "beam": [], "mcts": []}; room = search.Room()
    for e in json.loads((HERE / "evidence.json").read_text()):
        run = json.loads((HERE / "benchmark" / (e["issue"] + ".json")).read_text())["methods"]
        for m in out:
            got = room.look_up(search.tokens(e["question"]), 100) if m == "bm25" else run[m]["opened"][:100]
            out[m].append([next((i for i, p in enumerate(got, 1) if p in set(f["passages"])), None) for f in e["facts"]])
    return out


def main():
    t = time.time(); ids = [q["id"] for q in lab.QUESTIONS]; jobs = [(m, ids[i:i + 10]) for m in ("beam", "mcts") for i in range(0, len(ids), 10)]; rows = {"beam": {}, "mcts": {}}
    with ProcessPoolExecutor(2) as pool:
        for i, (m, out) in enumerate(pool.map(batch, jobs), 1): rows[m].update(out); print(f"\r{i} of {len(jobs)}, {time.time() - t:.0f} s", end="", flush=True)
    print(); room = search.Room(); OUT.write_text(json.dumps({"budget": BUDGET, "rows": rows, "bm25": {q["id"]: lab.words(room, q["question"]) for q in lab.QUESTIONS}, "parts": parts()}))


def page(method):
    """What the animated page needs. Places are worked out here, so that your marks count."""
    d = json.loads(OUT.read_text()); room = search.Room(); marks = lab.labels(); rows = []
    def show(p): path, text = room.db.execute("select d.path, p.text from passages p join docs d on d.id=p.doc where p.id=?", (p,)).fetchone(); return {"file": path.split("/")[-1], "text": text[:220]}
    for q in lab.QUESTIONS:
        r = d["rows"][method].get(q["id"]); good = lab.truth(q, marks)
        if not r: continue
        place = next((i for i, p in enumerate(r["opened"], 1) if p in good), None); plain = next((i for i, p in enumerate(d["bm25"][q["id"]], 1) if p in good), None)
        rows.append({"id": q["id"], "question": q["question"], "answer": q["answer"], "place": place, "bm25": plain, "cause": r["cause"] or "nolead", "turn": r["turn"], "clues": r["clues"], "trail": [show(p) for p in r["trail"]]})
    return {"method": method, "budget": d["budget"], "rows": rows, "parts": d["parts"]}


if __name__ == "__main__": main()
