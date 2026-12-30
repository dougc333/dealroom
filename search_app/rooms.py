"""Does a search setup also work in other data rooms?  Free, no model.
    python3 search_app/rooms.py pharma-pipeline-acquisition     one room (add more names for more rooms, or "all")
For each room it builds the search index, turns the grading points into questions with known answers, and runs BM25 on all of them.
Results go to search_app/rooms/<room>.json. Indexes go to dealroom_data/search_demo/<room>.db, or to the folder in the variable ROOMS_INDEX."""
import hashlib, json, math, os, random, re, sqlite3, subprocess, sys, time
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
import evidence, lost, search

HERE = Path(__file__).resolve().parent; TASKS = HERE.parent / "dealroom_data/harvey-labs/tasks/diligence"; OUT = HERE / "rooms"
INDEXES = Path(os.environ.get("ROOMS_INDEX") or HERE.parent / "dealroom_data/search_demo"); KS = (1, 5, 10, 20, 50, 100)


def questions(room, index):
    """Every grading point whose fact is in the files, as a question. The same rules as evidence.py uses for media-recap."""
    task = json.loads((TASKS / room / "task.json").read_text()); company = re.search(r"attached (.+?) data room", task["instructions"]).group(1).lower().split()[0]; crit = task["criteria"]
    with ProcessPoolExecutor() as pool: bank = [q for part in pool.map(match, [(str(index), company, crit[i:i + 20]) for i in range(0, len(crit), 20)]) for q in part]
    random.Random(7).shuffle(bank); coded = bool(re.match(r"C\d+\s", crit[0]["title"]))
    for q in bank: q["half"] = "practice" if (int(q["issue"][1:]) if coded else hashlib.sha256(q["id"].encode()).digest()[0]) % 2 else "held-out"
    return task, bank


def match(job):
    index, company, crit = job; db = sqlite3.connect(f"file:{index}?mode=ro", uri=True); stop = (evidence.STOP - {"meridian", "meridian's"}) | {company, company + "'s", "report"}
    N = db.execute("select count(*) from passages").fetchone()[0]; df = {}; bank = []
    for c in crit:
        m = re.match(r"(C\d+)\s+(.*)", c["title"]); issue, title = m.groups() if m else (c["id"], c["title"]); body = re.sub(r"^PASS if the (memo|report) (states|identifies|concludes|recommends|flags|notes)\w* ?(that|the)?", "", c["match_criteria"]).split(" FAIL if")[0]
        content = [w for w in dict.fromkeys(re.findall(r"[A-Za-z][A-Za-z'&-]{2,}", title + " " + body)) if w.lower() not in stop and w not in evidence.MONTHS]
        ks = evidence.keys(body); hits = {}; terms = {w.lower() for x in content for w in re.findall(r"\w+", x) if len(w) > 2}
        terms |= {x for x in re.findall(r"\d+\.\d+|\d{2,}", body) if not any(x in sp for k in ks for sp in k)}
        phrase = lambda t: '"' + " ".join(re.findall(r"\w+", t)) + '"'
        for t in terms:
            if t not in df: df[t] = db.execute("select count(*) from words where words match ?", (phrase(t),)).fetchone()[0]
        weight = {t: math.log(N / (df[t] + 1)) for t in terms if df[t]}
        if not weight: continue
        total = sum(weight.values()); rare = sorted(weight, key=lambda t: -weight[t])[:7]; pool = {}
        for q in {" OR ".join(map(phrase, rare))} | {phrase(sp) for k in ks for sp in k if re.search(r"\d", sp)}:
            pool.update(db.execute("select p.id, d.path||' '||p.text from words w join passages p on p.id=w.rowid join docs d on d.id=p.doc where words match ? order by bm25(words) limit 400", (q,)))
        for rid, text in pool.items():
            low = re.sub(r"[-_/]", " ", text.lower()); cover = sum(w for t, w in weight.items() if t in low) / total
            keyed = any(re.search(rf"(?<![\d.,]){re.escape(x)}(?![\d]|[.,]\d)", text) for k in ks for x in k)
            if cover >= (.45 if ks else .62) and (keyed or not ks): hits[rid] = cover
        if hits: top = max(hits.values()); hits = {r for r, v in hits.items() if v >= top - .15}
        if hits and len(hits) <= 60 and search.tokens(title): bank.append({"id": c["id"], "issue": issue, "question": title, "answer": body.strip(), "keys": [sorted(k) for k in ks], "passages": sorted(hits)})
    return bank


def place(hits, good): return next((i for i, p in enumerate(hits, 1) if p in good), None)


def run(name):
    t = time.time(); index = INDEXES / f"{name}.db"
    if not index.exists():
        part = index.with_suffix(".part"); subprocess.run([sys.executable, str(HERE / "build.py"), str(TASKS / name / "documents"), str(part)], check=True); os.replace(part, index)
    room = search.Room(index); task, bank = questions(name, index); rows = {}; lost.DONE.clear()
    for q in bank:
        room.start(q["question"], 10 ** 9); hits = room.look_up(list(room.qwords), 100); at = place(hits, set(q["passages"]))
        rows[q["id"]] = {"hits": hits, "place": at, "cause": "" if at else (lost.why(room, q, set(q["passages"])) or {"cause": "wording"})["cause"]}
    files, unread = room.db.execute("select count(*), sum(error<>'') from docs").fetchone(); OUT.mkdir(exist_ok=True)
    d = {"room": name, "files": files, "unread": unread, "passages": room.size, "points": len(task["criteria"]), "questions": bank, "bm25": rows}; (OUT / f"{name}.json").write_text(json.dumps(d)); show(d, time.time() - t); return d


def show(d, sec=0):
    n = len(d["questions"]); at = [r["place"] for r in d["bm25"].values()]; got = {k: sum(bool(x and x <= k) for x in at) for k in KS}
    print(f"{d['room']:38} {d['files']:>5} files {d['passages']:>7} passages  {n:>4} of {d['points']} points  first 1: {100 * got[1] / n:.0f}%  10: {100 * got[10] / n:.0f}%  100: {100 * got[100] / n:.0f}%  unread {d['unread']}  {sec:.0f} s", flush=True)


def pack(name):
    """One file for colab/room_test.ipynb: all passages and questions of a room."""
    import gzip, lab
    d = json.loads((OUT / f"{name}.json").read_text()); room = search.Room(INDEXES / f"{name.removesuffix('-full')}.db"); f = HERE / "colab" / f"room-{name}.json.gz"
    f.write_bytes(gzip.compress(json.dumps({"room": name, "index": lab.mark_of(room), "docs": [r[0] for r in room.db.execute("select path from docs order by id")], "passages": room.db.execute("select doc, part, text from passages order by id").fetchall(),
        "questions": [{"id": q["id"], "question": q["question"], "good": q["passages"], "hits": d["bm25"][q["id"]]["hits"]} for q in d["questions"]]}).encode(), 6))
    d["index"] = lab.mark_of(room); (OUT / f"{name}.json").write_text(json.dumps(d)); print(f.name, f"{f.stat().st_size / 1e6:.0f} MB")


def full_questions():
    """media-recap once more, but searched with the full questions of asked.txt. Shown as a room of its own: media-recap-full."""
    import asked
    d = json.loads((OUT / "media-recap.json").read_text()); room = search.Room(INDEXES / "media-recap.db"); full = asked.load(); rows = {}; lost.DONE.clear()
    for q in d["questions"]:
        q["question"] = full[q["id"]]["full"]; room.start(q["question"], 10 ** 9); hits = room.look_up(list(room.qwords), 100); at = place(hits, set(q["passages"]))
        rows[q["id"]] = {"hits": hits, "place": at, "cause": "" if at else (lost.why(room, q, set(q["passages"])) or {"cause": "wording"})["cause"]}
    d.update(room="media-recap-full", bm25=rows); (OUT / "media-recap-full.json").write_text(json.dumps(d)); show(d)


def setups(d, m):
    """The passages for each setup, put together from what the models gave once."""
    import mix
    base = {q["id"]: d["bm25"][q["id"]]["hits"] for q in d["questions"]}; out = {"bm25": base}
    if not m: return out
    both = {i: mix.merge([h, m["embed"][i]], 100) for i, h in base.items()}; order = lambda lists: {i: sorted(h, key=lambda p: -m["scores"][i][str(p)]) for i, h in lists.items()}
    return {**out, "embed": both, "rerank": order(base), "all": order(both)}


def take_in(body):
    bad = lambda why: (400, {"error": why}); name = str(body.get("room")); f = OUT / f"{name}.json"
    if not re.fullmatch(r"[a-z-]+", name) or not f.exists(): return bad("This room isn't known here.")
    d = json.loads(f.read_text()); ids = {q["id"] for q in d["questions"]}; pid = lambda p: type(p) is int and 0 < p <= d["passages"]
    if d.get("index") != body.get("index"): return bad("These results belong to another index. Pack the room again and run the notebook again.")
    try:
        assert set(body["embed"]) == ids and set(body["scores"]) == ids and all(len(h) == 100 and all(map(pid, h)) for h in body["embed"].values()) and all(pid(int(p)) and math.isfinite(x) for s in body["scores"].values() for p, x in s.items())
        m = {"embed": body["embed"], "scores": body["scores"], "models": {k: str(body["models"][k])[:120] for k in ("embed", "rerank")}, "gpu": str(body.get("gpu", ""))[:80], "made": time.strftime("%Y-%m-%d")}; setups(d, m)
    except (AssertionError, AttributeError, KeyError, TypeError, ValueError): return bad("The file isn't complete. Let the notebook finish first.")
    (OUT / f"{name}.models").write_text(json.dumps(m)); return 200, {"added": [name], "room": True}


def page():
    out = []; import boxes
    for f in sorted(OUT.glob("*.json")):
        d = json.loads(f.read_text()); good = {q["id"]: set(q["passages"]) for q in d["questions"]}; got = f.with_suffix(".models"); m = json.loads(got.read_text()) if got.exists() else None; res = {}
        for k, lists in setups(d, m).items(): at = [place(h, good[i]) for i, h in lists.items()]; res[k] = {t: sum(bool(x and x <= t) for x in at) for t in KS}
        if d["room"] == "media-recap" and not m:  # its model results are already on the '+ models' tabs
            t = {x["key"]: x["first"] for x in boxes.page("bm25")["table"]}; res.update({k: t[key] for k, key in (("embed", "bm25|1|0|0"), ("rerank", "bm25|0|0|1"), ("all", "bm25|1|0|1")) if key in t})
        why = {c: sum(r["cause"] == c for r in d["bm25"].values()) for c in ("wording", "context", "crowded")}
        out.append({"room": d["room"], "files": d["files"], "passages": d["passages"], "points": d["points"], "n": len(good), "setups": res, "why": why, "packed": (HERE / "colab" / f"room-{d['room']}.json.gz").exists(), "models": m["models"] if m else None})
    return {"rooms": out}


if __name__ == "__main__":
    if sys.argv[1:] == ["full"]: full_questions(); pack("media-recap-full"); sys.exit()
    if sys.argv[1:2] == ["pack"]: [pack(n) for n in sys.argv[2:]]; sys.exit()
    for name in (sorted(p.name for p in TASKS.iterdir() if (p / "documents").is_dir()) if sys.argv[1:] == ["all"] else sys.argv[1:]): run(name)
