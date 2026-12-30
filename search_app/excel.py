"""Does the 5-tool Excel pipeline help? BM25 only: no reranker, no semantic search.
    python3 search_app/excel.py        measures what is within reach, without a model. Free, about 2 minutes
The answers need a model: colab/excel_experiment.ipynb. Its results land in search_app/experiments/."""
import importlib.util, json, math, multiprocessing, os, re, sys, time
from collections import defaultdict
from pathlib import Path

HERE = Path(__file__).resolve().parent; OUT = HERE / "excel_reach.json"; DONE = HERE / "experiments"
TOP, SHEETS = 10, 5


def load_tools(path=None):
    """The user's own tools (dealroom/tools/xlsx_tools.py), unchanged. Only parsing is remembered, because every tool parses the file again."""
    path = path or next(p for p in (HERE.parent / "tools/xlsx_tools.py", HERE / "tools_copy/xlsx_tools.py") if p.exists())
    spec = importlib.util.spec_from_file_location("xlsx_tools", path); m = importlib.util.module_from_spec(spec); sys.modules["xlsx_tools"] = m; spec.loader.exec_module(m)
    plain, seen = m.parse_workbook, {}

    def parse(p):
        k = str(Path(p).resolve())
        if k not in seen: seen[k] = plain(p)
        return seen[k]
    m.parse_workbook = parse; return m


class SheetIndex:
    """search_sheets (S5), with the counting done once for all workbooks instead of once per question. Same scores."""

    def __init__(self, tools, files):
        self.t, self.docs, self.post, self.len = tools, [], defaultdict(list), []
        for f in sorted(files):
            try: sheets = tools.parse_workbook(f)
            except Exception: continue
            for s in sheets:
                hr = s.detect_header_row(); head = s.headers(hr); tf = defaultdict(float); rows = []
                for w in tools._tokenize(s.name): tf[w] += 10
                for h in head.values():
                    for w in tools._tokenize(h): tf[w] += 5
                for r in range(1, s.maxr + 1):
                    parts = []
                    for c in range(1, s.maxc + 1):
                        v = s.get(r, c)
                        if v is None or v == "": continue
                        h = head.get(c); parts.append(f"{h}: {v}" if h and r != hr else str(v))
                    if parts:
                        line = " | ".join(parts); rows.append((r, line))
                        for w in tools._tokenize(line): tf[w] += 1
                i = len(self.docs); self.len.append(sum(tf.values())); self.docs.append((str(f), s.name, s.maxr, rows))
                for w, x in tf.items(): self.post[w].append((i, x))
        self.mean = sum(self.len) / max(1, len(self.docs))

    def search(self, query, k=8):
        words = list(dict.fromkeys(self.t._tokenize(query))); n = len(self.docs); score = defaultdict(float)
        for w in words:
            hits = self.post.get(w)
            if not hits: continue
            idf = math.log((n - len(hits) + .5) / (len(hits) + .5) + 1)
            for i, x in hits: score[i] += idf * (x * 2.5) / (x + 1.5 * (.25 + .75 * (self.len[i] / self.mean)))
        out = []
        for i, s in sorted(score.items(), key=lambda x: (-x[1], x[0]))[:k]:
            f, name, size, rows = self.docs[i]; best = sorted(((len(set(words) & set(self.t._tokenize(line))), r, line) for r, line in rows), key=lambda x: (-x[0], x[1]))
            out.append({"workbook": f, "workbook_name": os.path.basename(f), "sheet": name, "score": round(s, 4), "rows": size, "matching_rows": [{"row": r, "text": line[:300]} for o, r, line in best[:5] if o]})
        return out


def work(pipe, code, root):
    """Runs the tools in their own process, so that a query that never ends can be stopped."""
    tools = load_tools(code); names = {}
    for f in sorted(Path(root).rglob("*.xlsx")): names.setdefault(f.name.lower(), str(f))
    pipe.send("ready")
    while True:
        name, args = pipe.recv()
        try:
            book = names.get(os.path.basename(str(args.get("workbook", ""))).lower())
            if not book: raise ValueError("There is no workbook with that name. Use a name from the lists above.")
            out = getattr(tools, name)(**{**args, "workbook": book}); out.pop("workbook", None)
            if name == "query_sql": out.pop("tables", None)
            if name == "formula_audit": out["sheets"] = [s for s in out["sheets"] if s["mismatches"] or s["excel_errors"] or s["notes_and_flags"]]
            pipe.send((True, json.dumps(out, ensure_ascii=False, default=str)))
        except BaseException as e: pipe.send((False, f"{type(e).__name__}: {e}"))


class ToolBox:
    NAMES = {"query_sql": ("workbook", "sql", "max_rows"), "read_range": ("workbook", "sheet", "start_row", "end_row"), "formula_audit": ("workbook",), "run_analysis": ("workbook", "code"), "list_sheets": ("workbook",)}

    def __init__(self, code, root, limit=20): self.at, self.limit, self.p = (str(code), str(root)), limit, None

    def run(self, name, args):
        if name not in self.NAMES: return False, "Unknown tool. Use one of: " + ", ".join(self.NAMES)
        if not isinstance(args, dict): return False, "The arguments must be a JSON object."
        if not self.p or not self.p.is_alive():
            ctx = multiprocessing.get_context("spawn"); self.pipe, far = ctx.Pipe(); self.p = ctx.Process(target=work, args=(far, *self.at), daemon=True); self.p.start()
            if not self.pipe.poll(120): raise RuntimeError("The tools didn't start.")
            self.pipe.recv()
        self.pipe.send((name, {k: v for k, v in args.items() if k in self.NAMES[name]}))
        try:
            if self.pipe.poll(self.limit): return self.pipe.recv()
        except EOFError: pass
        self.p.kill(); self.p.join(); return False, f"Stopped after {self.limit} seconds. Ask for less."


def sheets_of(room, pids):
    """The workbook and sheets that a passage was cut from."""
    out = {}
    for p in pids:
        path, doc, part, text = room.db.execute("select d.path, p.doc, p.part, p.text from passages p join docs d on d.id=p.doc where p.id=?", (p,)).fetchone()
        if not path.lower().endswith(".xlsx"): continue
        names = re.findall(r"^\[Sheet (.+)\]$", text, re.M)
        if not text.startswith("[Sheet "):
            for (t,) in room.db.execute("select text from passages where doc=? and part<? order by part desc", (doc, part)):
                got = re.findall(r"^\[Sheet (.+)\]$", t, re.M)
                if got: names.append(got[-1]); break
        out[p] = (path, set(names))
    return out


def group(room, q):
    kinds = {room.db.execute("select d.path from passages p join docs d on d.id=p.doc where p.id=?", (p,)).fetchone()[0].lower().endswith(".xlsx") for p in q["passages"]}
    return "excel" if kinds == {True} else "both" if True in kinds else "none"


def reach():
    import build, lab, search
    room = search.Room(); root = build.ROOM; files = sorted(root.rglob("*.xlsx")); t = time.time(); tools = load_tools(); index = SheetIndex(tools, files); print(f"{len(files)} workbooks, {len(index.docs)} sheets read in {time.time() - t:.0f} s"); rows = {}
    for q in lab.QUESTIONS:
        good = set(q["passages"]); hits = lab.words(room, q["question"]); where = sheets_of(room, good); right = {(p, s) for p, names in where.values() for s in names}; books = {p for p, _ in where.values()}
        found = [(str(Path(h["workbook"]).relative_to(root)), h["sheet"]) for h in index.search(q["question"], SHEETS)]; opened = {p for p, _ in sheets_of(room, hits[:TOP]).values()}
        rows[q["id"]] = {"group": group(room, q), "top10": bool(good & set(hits[:10])), "top20": bool(good & set(hits[:20])), "sheet": bool(right & set(found)), "book": bool(books & (opened | {p for p, _ in found}))}
    OUT.write_text(json.dumps({"workbooks": len(files), "sheets": len(index.docs), "rows": rows}))


def bundle():
    """Everything the notebook needs: all workbooks, the questions with BM25's first 20 passages, and the tools."""
    import io, zipfile
    import build, lab, search
    room = search.Room(); buf = io.BytesIO(); text = {}; qs = []
    for q in lab.QUESTIONS:
        hits = lab.words(room, q["question"])[:20]; qs.append({"id": q["id"], "question": q["question"], "hits": hits, "keys": q["keys"], "group": group(room, q)})
        room.start(q["question"], 100)
        for p in hits: text[p] = lab.short(room, p)
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        for f in sorted(build.ROOM.rglob("*.xlsx")): z.write(f, "room/" + str(f.relative_to(build.ROOM)))
        z.writestr("questions.json", json.dumps({"index": lab.mark_of(room), "rules": lab.ANSWER, "questions": qs, "passages": text}))
        z.writestr("excel.py", (HERE / "excel.py").read_text()); z.writestr("xlsx_tools.py", next(p for p in (HERE.parent / "tools/xlsx_tools.py", HERE / "tools_copy/xlsx_tools.py") if p.exists()).read_text())
    return buf.getvalue()


def take_in(body):
    import lab, search
    bad = lambda why: (400, {"error": why}); ids = set(lab.BY_ID)
    if body.get("index") != lab.mark_of(search.Room()): return bad("These results belong to another index. Download the files again and run the notebook again.")
    if body.get("questions") != len(ids): return bad(f"This was a quick check on some questions. In the notebook, set QUESTIONS = {len(ids)} and run it again.")
    try:
        a = body["arms"]; assert all(set(a[k]) == ids for k in ("before", "more", "tools"))
        out = {"model": str(body.get("model", ""))[:120], "gpu": str(body.get("gpu", ""))[:80], "made": time.strftime("%Y-%m-%d %H:%M"), "minutes": {str(k)[:40]: float(v) for k, v in body.get("minutes", {}).items()}, "arms": {k: {q: str(t)[:3000] for q, t in a[k].items()} for k in ("before", "more")}}
        out["arms"]["tools"] = {q: {"answer": str(x["answer"])[:3000], "calls": [{"tool": str(c["tool"])[:40], "arguments": json.dumps(c["arguments"])[:900], "ok": bool(c["ok"]), "result": str(c["result"])[:900]} for c in x["calls"][:8]]} for q, x in a["tools"].items()}
    except (AssertionError, KeyError, TypeError, ValueError, AttributeError): return bad("The file is damaged or not finished.")
    DONE.mkdir(exist_ok=True); (DONE / ("excel-" + time.strftime("%Y%m%d-%H%M%S") + ".json")).write_text(json.dumps(out)); return 200, {"added": [out["model"].split("/")[-1]], "excel": True}


def compare(a, b, ids):
    """The same questions with and without the change: how many did it win and lose?"""
    won = sum(a[i] and not b[i] for i in ids); lost = sum(b[i] and not a[i] for i in ids); n = max(1, len(ids)); d = (won - lost) / n; e = 1.96 * math.sqrt(max(won + lost - (won - lost) ** 2 / n, 1)) / n
    return {"won": won, "lost": lost, "verdict": "Better" if d - e > 0 else "Worse" if d + e < 0 else "Can't tell"}


def page():
    import lab
    if not OUT.exists(): return None
    d = json.loads(OUT.read_text()); rows = d["rows"]; groups = {"all": list(rows), **{g: [i for i, r in rows.items() if r["group"] == g] for g in ("excel", "both", "none")}}
    arm = {"before": {i: r["top10"] for i, r in rows.items()}, "more": {i: r["top20"] for i, r in rows.items()}, "tools": {i: r["top10"] or r["sheet"] for i, r in rows.items()}}
    near = {g: {"n": len(ids), **{k: sum(a[i] for i in ids) for k, a in arm.items()}, "vs": compare(arm["tools"], arm["before"], ids), "vs_more": compare(arm["tools"], arm["more"], ids)} for g, ids in groups.items()}
    out = {"workbooks": d["workbooks"], "sheets": d["sheets"], "reach": near, "answers": None, "changed": []}; files = sorted(DONE.glob("excel-*.json"), reverse=True) if DONE.exists() else []
    if files:
        r = json.loads(files[0].read_text()); say = {"before": r["arms"]["before"], "more": r["arms"]["more"], "tools": {q: x["answer"] for q, x in r["arms"]["tools"].items()}}
        ok = {k: {q: lab.right(lab.BY_ID[q], t) for q, t in v.items()} for k, v in say.items()}; judged = {i for i in rows if ok["before"][i] is not None}; calls = [c for x in r["arms"]["tools"].values() for c in x["calls"]]; use = {}
        for c in calls: u = use.setdefault(c["tool"], [0, 0]); u[0] += 1; u[1] += c["ok"]
        res = {g: {"n": len(j := [i for i in ids if i in judged]), **{k: sum(ok[k][i] for i in j) for k in ok}, "vs": compare(ok["tools"], ok["before"], j), "vs_more": compare(ok["tools"], ok["more"], j)} for g, ids in groups.items()}
        out["answers"] = {"model": r["model"], "gpu": r["gpu"], "made": r["made"], "minutes": r["minutes"], "groups": res, "tools": use, "used": sum(bool(x["calls"]) for x in r["arms"]["tools"].values())}
        out["changed"] = [{"id": i, "question": lab.BY_ID[i]["question"], "known": lab.BY_ID[i]["answer"], "group": rows[i]["group"], "won": bool(ok["tools"][i]), "before": say["before"][i], "after": say["tools"][i], "calls": r["arms"]["tools"][i]["calls"]} for i in rows if i in judged and ok["tools"][i] != ok["before"][i]]
    return out


if __name__ == "__main__": reach()
