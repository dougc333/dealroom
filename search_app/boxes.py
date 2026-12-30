"""Saved model results for the grey boxes of the animated pages. They live in search_app/saved/, one file per run of colab/fill_the_boxes.ipynb,
and are never made again: switching a box on or off only reads them. Finished runs of the Compare page count too, for the parts they cover."""
import gzip, json, math, re, time
from pathlib import Path
import lab, lost, mix, search, walks

HERE = Path(__file__).resolve().parent; SAVED = HERE / "saved"; HELD = {}
KEYS = mix.KEYS
LIST = ("BAAI/bge-reranker-v2-m3", "Qwen/Qwen3-Reranker-4B", "cross-encoder/ms-marco-MiniLM-L6-v2")  # the rerankers to choose from: best for its speed, large, fastest


def bundle():
    """Everything the notebook needs in one file: the passages, the questions, the rule-only searches and the search code itself."""
    room = search.Room(); marks = lab.labels()
    return gzip.compress(json.dumps({"index": lab.mark_of(room), "docs": [r[0] for r in room.db.execute("select path from docs order by id")], "passages": room.db.execute("select doc, part, text from passages order by id").fetchall(),
        "questions": [{"id": q["id"], "question": q["question"], "full": lab.ASKED.get(q["id"], {}).get("full", q["question"]), "half": q["half"], "hits": lab.words(room, q["question"]), "passages": q["passages"], "good": sorted(lab.truth(q, marks))} for q in lab.QUESTIONS],
        "walks": json.loads(walks.OUT.read_text())["rows"], "answer": lab.ANSWER, "code": {n: (HERE / n).read_text() for n in ("search.py", "walks.py", "mix.py")}}).encode(), 6)


def clean_sims(s, ids):
    """How similar right and wrong passages are, from the notebooks. Checked, because it comes from a file."""
    num = lambda x: x is None or (isinstance(x, (int, float)) and math.isfinite(x))
    assert len(s["noise"]) == 120 and all(type(x) is int and x >= 0 for x in s["noise"]) and num(s["mean"]) and num(s["sd"]) and set(s["questions"]) <= ids and all(len(x) == 3 and all(map(num, x)) for x in s["questions"].values())
    return {k: s[k] for k in ("noise", "mean", "sd", "questions")}


def take_in(body):
    bad = lambda why: (400, {"error": why}); room = search.Room(); ids = set(lab.BY_ID); size = room.size; pid = lambda p: type(p) is int and 0 < p <= size
    if body.get("index") != lab.mark_of(room): return bad("These results belong to another index. Download the files again and run the notebook again.")
    if body.get("questions") != len(ids): return bad(f"This was a quick check on some questions. In the notebook, set QUESTIONS = {len(ids)} and run it again.")
    try:
        m = {k: str(body["models"].get(k) or "")[:120] for k in ("embed", "rerank", "answer")}
        out = {"source": "colab", "models": m, "made": time.strftime("%Y-%m-%d %H:%M"), "gpu": str(body.get("gpu", ""))[:80], "embed": {}, "scores": {}, "walks": {}, "answers": {}, "more": {}}
        for q, h in body.get("embed", {}).items():
            assert q in ids and len(h) == 100 and all(map(pid, h)); out["embed"][q] = h
        if body.get("sims"): out["sims"] = clean_sims(body["sims"], ids)
        for q, s in body.get("scores", {}).items():
            assert q in ids and all(pid(int(p)) and math.isfinite(x) for p, x in s.items()); out["scores"][q] = s
        for name, by in body.get("more", {}).items():
            assert re.fullmatch(r"[\w.-]+/[\w.-]+", name) and set(by) <= ids and all(pid(int(p)) and math.isfinite(x) for s in by.values() for p, x in s.items())
            told = {k: {q: str(t)[:3000] for q, t in a.items()} for k, a in body.get("more_answers", {}).get(name, {}).items()}; assert all(k in KEYS and set(a) <= ids for k, a in told.items())
            out["more"][name] = {"scores": by, "answers": told}
        for key, rows in body.get("walks", {}).items():
            assert re.fullmatch(r"(beam|mcts)\|[01]\|[01]", key) and set(rows) == ids
            for r in rows.values(): assert 0 < len(r["opened"]) <= 100 and all(map(pid, r["opened"] + r["trail"])) and r["cause"] in ("", "nolead", "dropped", "stopped") and all(isinstance(c, str) for c in r["clues"])
            out["walks"][key] = {q: {k: r[k] for k in ("opened", "trail", "turn", "cause", "clues")} for q, r in rows.items()}
        for key, a in body.get("answers", {}).items():
            assert key in KEYS and set(a) <= ids; out["answers"][key] = {q: str(t)[:3000] for q, t in a.items()}
    except (AssertionError, AttributeError, KeyError, TypeError, ValueError): return bad("The file is damaged.")
    if not (out["embed"] or out["scores"]): return bad("The file holds no results yet. Let the notebook finish first.")
    SAVED.mkdir(exist_ok=True); rid = time.strftime("%Y%m%d-%H%M%S"); (SAVED / (rid + ".json")).write_text(json.dumps(out))
    return 200, {"added": [x.split("/")[-1] for x in [*m.values(), *out["more"]] if x], "id": "colab-" + rid, "boxes": True}


WIDE = ("bm25|1|0|1", 20)


def pack_answers(mixes=("bm25|0|0|0", "bm25|0|0|1", "bm25|1|0|0", "bm25|1|0|1", "beam|0|0|0", "beam|1|1|1", "mcts|0|0|0", "mcts|1|1|1")):
    """For colab/answers.ipynb: the full questions with the first 10 passages of some mixes, from the newest saved Colab run."""
    base = next((s for s in sets() if s["source"] == "Colab"), None)
    if not base: return None
    room = search.Room(); room.start("", 10 ** 9); saved = json.loads(walks.OUT.read_text()); data = {**base, "walks": {**base["walks"], "beam|0|0": saved["rows"]["beam"], "mcts|0|0": saved["rows"]["mcts"]}}; jobs = {}
    for key in mixes:
        for q in lab.QUESTIONS:
            hits = mix.passages(data, key, {**q, "hits": saved["bm25"][q["id"]]})
            if hits: jobs.setdefault((q["id"], tuple(hits[:mix.TOP])), []).append(key)
            if hits and key == WIDE[0]: jobs.setdefault((q["id"], tuple(hits[:WIDE[1]])), []).append(f"{key}@{WIDE[1]}")  # the same search, but the model reads more
    return gzip.compress(json.dumps({"base": base["id"], "index": lab.mark_of(room), "rules": lab.ANSWER, "questions": {i: a["full"] for i, a in lab.ASKED.items()}, "must": {i: a["must"] for i, a in lab.ASKED.items()},
        "texts": {p: lab.short(room, p) for p in {p for _, ps in jobs for p in ps}}, "jobs": [[i, list(ps), ks] for (i, ps), ks in jobs.items()]}).encode(), 6)


def take_answers(body):
    """Every answering model becomes a source of its own, next to the run whose searches it used."""
    base = SAVED / (str(body.get("base", "")).removeprefix("colab-") + ".json"); ids = set(lab.BY_ID)
    if not re.fullmatch(r"[\w-]+\.json", base.name) or not base.exists(): return 400, {"error": "The run these answers belong to isn't here. Load box_results.json first."}
    b = json.loads(base.read_text()); added = []
    try:
        for name, rows in body["answers"].items():
            wide = {k.split("@")[1]: a for k, a in rows.items() if k == f"{WIDE[0]}@{WIDE[1]}"}; rows = {k: a for k, a in rows.items() if "@" not in k}
            assert re.fullmatch(r"[\w./-]{1,120}", name) and rows and all(k in KEYS and set(a) == ids for k, a in rows.items()) and all(set(a) == ids for a in wide.values())
            added.append((name, {**b, "source": "Colab, full questions", "models": {**b["models"], "answer": name}, "made": time.strftime("%Y-%m-%d %H:%M"), "gpu": str(body.get("gpu", ""))[:80], "more": {n: {**m, "answers": {}} for n, m in b.get("more", {}).items()}, "answers": {k: {q: str(t)[:3000] for q, t in a.items()} for k, a in rows.items()}, "wide": {k: {q: str(t)[:3000] for q, t in a.items()} for k, a in wide.items()}}))
        assert added
    except (AssertionError, AttributeError, KeyError, TypeError): return 400, {"error": "The file isn't complete. Let the notebook finish first."}
    for i, (_, out) in enumerate(added): (SAVED / f"{time.strftime('%Y%m%d-%H%M%S')}-a{i}.json").write_text(json.dumps(out))
    return 200, {"added": [n.split("/")[-1] for n, _ in added], "boxes": True}


def finished(systems):
    """The newest complete runs of the Compare page for some systems."""
    out = []
    for f in sorted(lab.RUNS.glob("*.json"), key=lambda f: -f.stat().st_mtime) if lab.RUNS.exists() else []:
        at = (f, f.stat().st_mtime)
        if at not in HELD:
            try: r = json.loads(f.read_text())
            except ValueError: continue
            HELD[at] = r if r["system"] in ("both", "rerank_bm25", "rerank_both", "colab", "colab_both") and r["status"] == "done" and r["n"] == len(lab.QUESTIONS) else {"system": ""}
        if HELD[at]["system"] in systems: out.append(HELD[at])
    return out


def good_in(run, k):
    marks = HELD.setdefault("marks", lab.labels()); return sum(bool(x["place"] and x["place"] <= k) for x in lab.scored(run, marks).values())


def sets():
    """Every source of saved results: whole Colab runs, the best of the Colab benchmarks, and Fireworks runs."""
    HELD["marks"] = lab.labels(); out = []
    for f in sorted(SAVED.glob("*.json"), reverse=True) if SAVED.exists() else []:
        at = (f, f.stat().st_mtime)
        if at not in HELD: HELD[at] = json.loads(f.read_text())
        out.append({**HELD[at], "id": "colab-" + f.stem, "source": "Colab, full questions" if "full" in HELD[at]["source"] else "Colab"})
    empty = lambda: {"embed": {}, "scores": {}, "walks": {}, "answers": {}, "orders": {}, "models": {"embed": "", "rerank": "", "answer": ""}, "made": ""}
    lists = lambda r: {q: x["hits"] for q, x in r["rows"].items()}
    b = {"id": "bench", "source": "Colab benchmark", **empty()}; e = max(finished(("colab_both",)), key=lambda r: (good_in(r, 10), good_in(r, 100)), default=None); r = max(finished(("colab",)), key=lambda r: (good_in(r, 10), -r["seconds"]), default=None)  # a tie goes to the faster one
    if e: b["orders"]["bm25|1|0|0"] = lists(e); b["models"]["embed"] = e["embed"]; b["sims"] = e.get("sims")
    if r:
        b["orders"]["bm25|0|0|1"] = lists(r); b["models"]["rerank"] = r["rerank"]; b["more"] = {}
        for x in finished(("colab",)):
            if x["rerank"] in LIST and x["rerank"] != r["rerank"]: b["more"].setdefault(x["rerank"], {"orders": {"bm25|0|0|1": lists(x)}, "answers": {}})
    if e or r: out.append(b)
    w = {"id": "fireworks", "source": "Fireworks", **empty()}
    for system, key in (("both", "bm25|1|0|0"), ("rerank_bm25", "bm25|0|0|1"), ("rerank_both", "bm25|1|0|1")):
        for run in finished((system,)):
            w["orders"].setdefault(key, lists(run)); w["models"]["embed"] = w["models"]["embed"] or run["embed"]; w["models"]["rerank"] = w["models"]["rerank"] or run["rerank"]
            if run["answer_k"] == mix.TOP and key not in w["answers"]: w["answers"][key] = {q: x["answer"] for q, x in run["rows"].items()}; w["models"]["answer"] = run["model"]
    if w["orders"]: out.append(w)
    return out


def verdict(won, lost_, n):
    d = (won - lost_) / n; e = 1.96 * math.sqrt(max(won + lost_ - (won - lost_) ** 2 / n, 1)) / n
    return "Better" if d - e > 0 else "Worse" if d + e < 0 else "Can't tell"


def with_reranker(s, name):
    """The same source with another reranker. Mixes without the reranker stay as they are."""
    more = (s.get("more") or {}).get(name)
    if not more: return s, s["models"]["rerank"]
    keep = lambda x: {k: v for k, v in (x or {}).items() if k.endswith("|0")}
    return {**s, "scores": more.get("scores", {}), "orders": {**keep(s.get("orders")), **more.get("orders", {})}, "answers": {**keep(s["answers"]), **more["answers"]}}, name


def summary():
    """The one table to remember: BM25 with the boxes added one by one, and the best mix of each tree search."""
    every = sets(); s = next((x for x in every if x["source"].startswith("Colab,") and x["answers"]), None) or next((x for x in every if x["source"] == "Colab"), None) or next(iter(every), None)
    if not s: return None
    saved = json.loads(walks.OUT.read_text()); marks = lab.labels(); data = {**s, "walks": {**s["walks"], "beam|0|0": saved["rows"]["beam"], "mcts|0|0": saved["rows"]["mcts"]}}; qs = [{**q, "hits": saved["bm25"][q["id"]]} for q in lab.QUESTIONS]; good = {q["id"]: lab.truth(q, marks) for q in qs}; before = lab.labels(False); first = {q["id"]: lab.truth(q, before) for q in qs}; at, old = {}, {}
    for k in KEYS:
        got = {q["id"]: mix.passages(data, k, q) for q in qs}
        if all(h is not None for h in got.values()): old[k] = sum(bool(first[i] & set(h[:10])) for i, h in got.items()); at[k] = {i: next((n for n, p in enumerate(h, 1) if p in good[i]), None) for i, h in got.items()}
    hit = lambda k, t=10: {i for i, p in at[k].items() if p and p <= t}; picks = [(k, n) for k, n in (("bm25|0|0|0", "BM25"), ("bm25|1|0|0", "BM25 + embedding"), ("bm25|0|0|1", "BM25 + reranker"), ("bm25|1|0|1", "BM25 + embedding + reranker")) if k in at]
    for m, n in (("beam", "beam search"), ("mcts", "MCTS")):
        own = [k for k in at if k.startswith(m)]; picks.append((max(own, key=lambda k: len(hit(k))), f"Best {n} mix" if len(own) > 1 else n[0].upper() + n[1:]))
    ref = "bm25|1|0|1" if "bm25|1|0|1" in at else "bm25|0|0|0"; rows = []
    for k, n in picks:
        base = "bm25|0|0|0" if k.startswith("bm25") else ref; replies = s["answers"].get(k) or {}; marked = [x for x in (lab.right(lab.BY_ID[i], t) for i, t in replies.items()) if x is not None]
        rows.append({"key": k, "name": n, "first": {t: len(hit(k, t)) for t in (1, 5, 10, 20, 50, 100)}, "before": old[k], "right": sum(marked), "judged": len(marked), "against": base, "verdict": "" if k == base else verdict(len(hit(k) - hit(base)), len(hit(base) - hit(k)), len(qs))})
    replies = []
    for x in every:
        if not x["source"].startswith("Colab") or x["source"] == "Colab benchmark": continue
        for k, a in [(mix.TOP, x["answers"].get(ref)), *((int(k), a) for k, a in (x.get("wide") or {}).items())]:
            marked = [v for v in (lab.right(lab.BY_ID[i], t) for i, t in (a or {}).items()) if v is not None]
            if marked: replies.append({"model": x["models"]["answer"], "full": "full" in x["source"], "k": k, "right": sum(marked), "judged": len(marked)})
    replies = list({(r["model"], r["full"], r["k"]): r for r in reversed(replies)}.values())  # the newest run of each kind
    return {"n": len(qs), "models": s["models"], "made": s["made"], "ref": ref, "replies": replies, "fixes": sum(len(v) for v in marks["passage"].values()), "fixed": len(marks["passage"]), "rows": rows}


def page(method, sid="", key="", ask=False, rerank=""):
    """One tab: which boxes can be switched on, what each saved mix gives, and the questions one by one for the chosen mix."""
    saved = json.loads(walks.OUT.read_text()); room = search.Room(); marks = lab.labels(); all_sets = sets(); off = f"{method}|0|0|0"; key = key if key in KEYS and key.startswith(method + "|") else off
    cur = next((s for s in all_sets if s["id"] == sid), all_sets[0] if all_sets else None)
    used = ""; own = cur["models"]["rerank"] if cur else ""; ready = [x for x in [own, *(cur.get("more") or {})] if x] if cur else []
    if cur: cur, used = with_reranker(cur, rerank)
    data = cur or {"embed": {}, "scores": {}, "walks": {}, "answers": {}, "orders": {}, "models": {}}; data = {**data, "walks": {**data["walks"], "beam|0|0": saved["rows"]["beam"], "mcts|0|0": saved["rows"]["mcts"]}}
    qs = [{**q, "hits": saved["bm25"][q["id"]], "good": lab.truth(q, marks)} for q in lab.QUESTIONS]; n = len(qs); table, lists = [], {}
    place = lambda hits, good: next((i for i, p in enumerate(hits, 1) if p in good), None)
    for k in KEYS:
        if not k.startswith(method + "|"): continue
        got = {q["id"]: mix.passages(data, k, q) for q in qs}
        if any(h is None for h in got.values()): continue
        lists[k] = got; at = {q["id"]: place(got[q["id"]], q["good"]) for q in qs}
        if k == off: base = at
        inside = lambda a, q, top: bool(a[q["id"]] and a[q["id"]] <= top)
        won = sum(inside(at, q, 10) and not inside(base, q, 10) for q in qs); gone = sum(inside(base, q, 10) and not inside(at, q, 10) for q in qs)
        replies = data["answers"].get(k) or {}; marked = [lab.right(q, replies[q["id"]]) for q in qs if q["id"] in replies]; judged = [x for x in marked if x is not None]; every = [x for x in (lab.strict(q, replies[q["id"]]) for q in qs if q["id"] in replies) if x is not None]
        table.append({"key": k, "first": {t: sum(inside(at, q, t) for q in qs) for t in (1, 5, 10, 20, 50, 100)}, "won": won, "lost": gone, "verdict": "" if k == off else verdict(won, gone, n), "answers": len(replies), "right": sum(judged), "judged": len(judged), "every": sum(every), "every_of": len(every)})
    if key not in lists: key = off
    ask = ask and bool(data["answers"].get(key)); rows = []; e, t = key.split("|")[1:3]; walk = data["walks"].get(f"{method}|{e}|{t}", {}); replies = data["answers"].get(key) or {}
    def show(p): path, text = room.db.execute("select d.path, p.text from passages p join docs d on d.id=p.doc where p.id=?", (p,)).fetchone(); return {"file": path.split("/")[-1], "text": text[:220]}
    for q in qs:
        i = q["id"]; hits = lists[key][i]; at = place(hits, q["good"]); row = {"id": i, "question": q["question"], "full": lab.ASKED.get(i, {}).get("full", ""), "every": lab.strict(q, replies[i]) if ask and i in replies else None, "answer": q["answer"], "place": at, "bm25": place(q["hits"], q["good"]), "plain": base[i], "n": len(hits), "reply": replies.get(i) if ask else None, "right": lab.right(q, replies[i]) if ask and i in replies else None}
        if method == "bm25":
            w = lost.why(room, lab.BY_ID[i], q["good"]) or {"cause": "wording", "missing": [], "near": []}; row.update(cause=w["cause"], missing=w["missing"], near=w["near"])
        else:
            r = walk[i]; row.update(cause=r["cause"] or "nolead", turn=r["turn"], clues=r["clues"], trail=[show(p) for p in r["trail"]])
        rows.append(row)
    return {"method": method, "budget": saved["budget"], "parts": saved["parts"], "key": key, "ask": ask, "rerank": used, "rerankers": [{"name": x, "ready": x in ready} for x in dict.fromkeys([*LIST, *ready])], "set": cur["id"] if cur else "", "sets": [{k: s[k] for k in ("id", "source", "models", "made")} for s in all_sets], "table": table, "rows": rows, "sims": (cur or {}).get("sims")}
