"""The search site.   python3 search_app/server.py   then open http://127.0.0.1:8771
Only this computer can open it. 'Rules only' runs are free. A Fireworks run starts only when you press its button, and stops at its spending cap."""
import json, mimetypes, os, re, sys, threading, time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, quote, unquote, urlparse
import boxes, excel, explain, extraction, failures, guide, lab, mix, rooms, search, sheets, table, tryout, walks

sys.path.append(str(Path(__file__).resolve().parents[1]))
from harness import run as agent  # noqa: E402  the agent harness, in ../harness

HERE = Path(__file__).resolve().parent; UI = HERE / "ui/dist"; RUNS = HERE / "runs"
DOCS = HERE.parent / "dealroom_data/harvey-labs/tasks/diligence/media-recap/documents"
PORT = int(os.environ.get("PORT", 8771)); METHODS = ("greedy", "beam", "mcts")
KEY = json.loads((HERE / "evidence.json").read_text()) if (HERE / "evidence.json").exists() else []  # for marking results afterwards, never given to a search
NOW = {"run": None, "stop": False}; LOCK = threading.Lock()


def preview(q):
    """The prompts a Fireworks run would send for this question, on its best BM25 passage. Sends nothing."""
    room = search.Room(); hits = room.look_up(search.tokens(q), 2); page = lambda p: room.db.execute("select d.path, p.text from passages p join docs d on d.id=p.doc where p.id=?", (p,)).fetchone()
    out = [{"step": "plan", "times": "Once per question", "system": guide.PLAN, "prompt": "Question: " + q, "back": '{"look_up": ["4 short searches"]}', "use": "The 4 searches go to BM25. Their results are mixed with those of the question's own words, as starting passages."}]
    if hits:
        name, text = page(hits[0]); out.append({"step": "read", "times": "Once per opened passage", "system": guide.READ, "prompt": f"Question: {q}\n\nFile: {name}\n\nPassage:\n{text}", "back": '{"relevance": 0 to 10, "finding": "one sentence", "look_up": ["up to 3 searches"]}',
            "use": "The rating is 85% of the passage's score, my rules the other 15%. Greedy, beam search and MCTS use that score to choose. Each search in look_up goes to BM25 and leads to the next passages."})
        out.append({"step": "answer", "times": "Once per method, at the end", "system": guide.ANSWER, "prompt": f"Question: {q}\n\n" + "\n\n".join(f"[{i}] {page(p)[0].split('/')[-1]}\n{page(p)[1]}" for i, p in enumerate(hits, 1)) + "\n\n(and so on, up to the 12 passages with the best rating)", "back": "Up to 150 words, with passage numbers like [2]", "use": "Shown on the page. The numbers become links to the passages."})
    return out


def clean(t): return re.sub(r" ?\((?:text|number|date|currency|integer|boolean|percent|formula|long text)[^)]*\)", "", t)


def start(body):
    q = " ".join(str(body.get("question") or "").split())[:300]; mode = "fireworks" if body.get("mode") == "fireworks" else "rules"
    try: budget = max(5, min(100, int(body.get("budget") or 40))); model = str(body.get("model") or guide.MODEL.split("/")[-1]); cap = max(.01, min(1.0, float(body.get("cap") or .1)))
    except (TypeError, ValueError): return 400, {"error": "The numbers aren't valid."}
    if model not in guide.PRICES: return 400, {"error": "Choose a model from the list."}
    if not search.tokens(q): return 400, {"error": "Type a question first."}
    if mode == "fireworks" and not guide.key(): return 400, {"error": "There is no Fireworks key yet. Add it to search_app/.env first."}
    with LOCK:
        if NOW["run"] and NOW["run"]["status"] == "running": return 409, {"error": "A run is still going. Stop it or wait."}
        run = {"id": time.strftime("%Y%m%d-%H%M%S-") + os.urandom(2).hex(), "question": q, "mode": mode, "model": guide.full(model) if mode == "fireworks" else "", "budget": budget, "cap": cap, "status": "running", "error": "", "spent": 0, "calls": 0, "cached": 0,
               "started": time.time(), "seconds": 0, "facts": [], "methods": {}, "pages": {}}
        NOW.update(run=run, stop=False)
    marks = {}
    for e in KEY:
        if e["question"].lower() == q.lower():
            run["facts"] = [f["title"] for f in e["facts"]]
            for f in e["facts"]:
                for p in f["passages"]: marks.setdefault(p, []).append(f["title"])
    threading.Thread(target=work, args=(run, marks), daemon=True).start()
    return 200, {"id": run["id"]}


def work(run, marks):
    ai = guide.Fireworks(run["cap"], run["model"] or guide.MODEL); ai.book = RUNS / (run["id"] + ".calls.jsonl"); ai.stopped = lambda: NOW["stop"]; rooms = {}

    def method(m):
        me = run["methods"][m]; t = time.time()
        try:
            room = rooms[m] = search.Room(); room.stopped = lambda: NOW["stop"]; room.start(run["question"], run["budget"])
            me["opened"], me["why"], me["parts"] = room.opened, room.why, room.parts
            if run["mode"] == "fireworks" and m != "bm25": room.guide = guide.Guide(ai, method=m); me["reads"] = room.guide.reads
            try: search.METHODS[m](room, me["log"])
            except StopIteration: pass
            if room.guide and not NOW["stop"]: me["state"] = "writing"; me["answer"] = room.guide.answer(room); me["unread"] = room.guide.unread
            me["state"] = "stopped" if NOW["stop"] else "done"
        except guide.Failed as e: me["state"] = "stopped" if NOW["stop"] else "failed"; me["error"] = "" if NOW["stop"] else str(e)
        except Exception as e: me["state"] = "failed"; me["error"] = f"{type(e).__name__}: {e}"; print(m, repr(e), file=sys.stderr)
        me["seconds"] = round(time.time() - t, 1)

    for m in ("bm25",) + METHODS: run["methods"][m] = {"state": "searching", "opened": [], "log": [], "why": {}, "parts": {}, "reads": {}, "answer": None, "error": "", "unread": 0, "seconds": 0}
    threads = [threading.Thread(target=method, args=(m,), daemon=True) for m in run["methods"]]
    for t in threads: t.start()

    def sync():
        for m, room in list(rooms.items()):
            for p in list(room.opened):
                if p not in run["pages"] and p in room.pages: name, text, doc = room.pages[p]; run["pages"][p] = {"file": name.split("/")[-1], "folder": name.split("/")[0], "path": name, "text": clean(text), "facts": marks.get(p, [])}
        run.update(spent=round(ai.spent, 5), calls=ai.calls, cached=ai.cached, seconds=round(time.time() - run["started"], 1))
    while any(t.is_alive() for t in threads): sync(); time.sleep(.2)
    sync(); bad = [m for m in run["methods"].values() if m["error"]]
    run["error"] = bad[0]["error"] if bad else ""; status = "stopped" if NOW["stop"] else "failed" if bad else "done"
    try: RUNS.mkdir(exist_ok=True); (RUNS / (run["id"] + ".json")).write_text(json.dumps({**run, "status": status}))
    except OSError as e: run["error"] = run["error"] or f"The run couldn't be saved: {e}"
    run["status"] = status


def dump(o):
    for _ in range(5):
        try: return json.dumps(o)  # the searches may be adding to it right now
        except RuntimeError: time.sleep(.02)
    return json.dumps(o)


def test_run(name):
    """A trajectory behind the results table: benchmark.py stores the steps, the passages come from the index."""
    f = HERE / "benchmark" / (name + ".json")
    if not f.is_file() or not search.INDEX.exists(): return None
    run = json.loads(f.read_text()); room = search.Room(); marks = {}; run["pages"] = {}
    for e in KEY:
        if e["issue"] == name:
            for x in e["facts"]:
                for p in x["passages"]: marks.setdefault(p, []).append(x["title"])
    pids = sorted({p for t in [*run["methods"].values(), *run["seeds"]] for p in t["opened"]}); room.start(run["question"], len(pids))
    for p in pids: path, text, _ = room.open(p); run["pages"][p] = {"file": path.split("/")[-1], "folder": path.split("/")[0], "path": path, "text": clean(text), "facts": marks.get(p, [])}
    room.db.close(); return run


def saved():
    out = []
    for f in sorted(RUNS.glob("*.json"), key=lambda f: -f.stat().st_mtime)[:30] if RUNS.exists() else []:
        try: r = json.loads(f.read_text()); out.append({**{k: r[k] for k in ("id", "question", "mode", "budget", "spent", "status")}, "model": r.get("model", "").split("/")[-1], "facts": len(r["facts"]), "calls": r["calls"] + r["cached"],
                                                                 "found": {m: sum(any(x in r["pages"][str(p)]["facts"] for p in t["opened"] if str(p) in r["pages"]) for x in r["facts"]) for m, t in r["methods"].items()}})
        except (ValueError, KeyError, OSError): pass
    return out


class Site(BaseHTTPRequestHandler):
    def log_message(self, *a): pass

    def reply(self, code, body, kind="application/json", extra=()):
        body = body if isinstance(body, bytes) else (body if isinstance(body, str) else dump(body)).encode()
        self.send_response(code); self.send_header("Content-Type", kind); self.send_header("Content-Length", str(len(body))); self.send_header("Cache-Control", "no-store"); self.send_header("X-Content-Type-Options", "nosniff")
        for k, v in extra: self.send_header(k, v)
        self.end_headers(); self.wfile.write(body)

    def ours(self): return self.headers.get("Host", "").split(":")[0] in ("127.0.0.1", "localhost")

    def do_GET(self):
        path = unquote(urlparse(self.path).path)
        if not self.ours(): return self.reply(403, {"error": "Open the site at 127.0.0.1."})
        if path == "/api/state":
            res = HERE / "results.json"
            return self.reply(200, {"ready": search.INDEX.exists(), "key": bool(guide.key()), "model": guide.MODEL.split("/")[-1], "models": {m: {"in": p[0], "out": p[1], "each": round((700 * p[0] + 130 * p[1]) / 1e6, 6)} for m, p in guide.PRICES.items()}, "folder": str(RUNS), "questions": [{"question": e["question"], "facts": len(e["facts"])} for e in KEY],
                                    "current": NOW["run"]["id"] if NOW["run"] else None, "runs": saved(), "results": json.loads(res.read_text())["result"]["all"] if res.exists() else None})
        if path == "/api/agent" or path.startswith("/api/agent/"):
            code, body, name = agent.get(path[10:]); return self.reply(code, body, "application/octet-stream" if name else "application/json", [("Content-Disposition", f"attachment; filename={name}")] if name else ())
        if path.startswith("/api/bm25"):
            if not search.INDEX.exists(): return self.reply(409, {"error": "The index is missing. Run: python3 search_app/build.py"})
            ask = {k: x[0][:300] for k, x in parse_qs(urlparse(self.path).query).items()}
            if path == "/api/bm25": return self.reply(200, explain.explain(ask.get("q", ""), ask.get("clue", "")))
            if path == "/api/bm25/example": return self.reply(200, explain.example())
            if path == "/api/bm25/clues" and ask.get("p", "").isdigit() and 0 < int(ask["p"]) <= search.Room().size: return self.reply(200, explain.clues(int(ask["p"])))
            return self.reply(404, {"error": "Not found."})
        if path == "/api/preview":
            q = parse_qs(urlparse(self.path).query).get("q", [""])[0][:300]
            return self.reply(200, preview(q)) if search.INDEX.exists() and search.tokens(q) else self.reply(400, {"error": "Type a question first."})
        if path == "/api/pipeline":
            rid = parse_qs(urlparse(self.path).query).get("run", [""])[0]
            return self.reply(200, lab.pipeline(rid if re.fullmatch(r"[\w-]*", rid) else "")) if search.INDEX.exists() else self.reply(409, {"error": "The index is missing. Run: python3 search_app/build.py"})
        if path == "/api/lab/candidates": return self.reply(200, lab.candidates(), "application/octet-stream", [("Content-Disposition", "attachment; filename=candidates.json.gz")]) if search.INDEX.exists() else self.reply(409, "The index is missing.", "text/plain")
        if path == "/api/lab/passages": return self.reply(200, lab.all_passages(), "application/octet-stream", [("Content-Disposition", "attachment; filename=passages.json.gz")]) if search.INDEX.exists() else self.reply(409, "The index is missing.", "text/plain")
        if path == "/api/lab/notebook2": return self.reply(200, (HERE / "colab/compare_embeddings.ipynb").read_bytes(), "application/octet-stream", [("Content-Disposition", "attachment; filename=compare_embeddings.ipynb")])
        if path == "/api/lab/notebook": return self.reply(200, (HERE / "colab/compare_rerankers.ipynb").read_bytes(), "application/octet-stream", [("Content-Disposition", "attachment; filename=compare_rerankers.ipynb")])
        if path == "/api/walks":
            m = parse_qs(urlparse(self.path).query).get("method", [""])[0]
            if m not in ("beam", "mcts") or not search.INDEX.exists() or not walks.OUT.exists(): return self.reply(409, {"error": "Run first: python3 search_app/walks.py"})
            return self.reply(200, walks.page(m))
        if path == "/api/extraction": return self.reply(200, extraction.page()) if extraction.OUT.exists() else self.reply(409, {"error": "Run first: python3 search_app/extraction.py"})
        if path == "/api/rooms": return self.reply(200, rooms.page())
        if path == "/api/rooms/notebook": return self.reply(200, (HERE / "colab/room_test.ipynb").read_bytes(), "application/octet-stream", [("Content-Disposition", "attachment; filename=room_test.ipynb")])
        if m := re.fullmatch(r"/api/rooms/([a-z-]+)", path):
            f = HERE / "colab" / f"room-{m[1]}.json.gz"; return self.reply(200, f.read_bytes(), "application/octet-stream", [("Content-Disposition", f"attachment; filename={f.name}")]) if f.exists() else self.reply(404, {"error": "This room isn't packed yet."})
        if path == "/api/excel":
            d = excel.page() if search.INDEX.exists() else None; return self.reply(200, d) if d else self.reply(409, {"error": "Run first: python3 search_app/excel.py"})
        if path == "/api/excel/files": return self.reply(200, excel.bundle(), "application/octet-stream", [("Content-Disposition", "attachment; filename=excel_experiment.zip")])
        if path == "/api/excel/notebook": return self.reply(200, (HERE / "colab/excel_experiment.ipynb").read_bytes(), "application/octet-stream", [("Content-Disposition", "attachment; filename=excel_experiment.ipynb")])
        if path == "/api/failures":
            d = failures.page() if search.INDEX.exists() and walks.OUT.exists() else None; return self.reply(200, d) if d else self.reply(409, {"error": "There are no model results yet. Load box_results.json on the Compare page."})
        if path == "/api/xlsx/books": return self.reply(200, sheets.books())
        if path == "/api/xlsx/queries": return self.reply(200, sheets.queries())
        if path == "/api/xlsx/search":
            if not search.INDEX.exists(): return self.reply(409, {"error": "The index is missing. Run: python3 search_app/build.py"})
            ask = {k: x[0][:500] for k, x in parse_qs(urlparse(self.path).query).items()}; return self.reply(200, sheets.find(ask.get("q", ""), ask.get("id", "")))
        if path in ("/api/try", "/api/try/questions"):
            if not search.INDEX.exists(): return self.reply(409, {"error": "The index is missing. Run: python3 search_app/build.py"})
            if path == "/api/try/questions": return self.reply(200, tryout.page())
            ask = {k: x[0][:500] for k, x in parse_qs(urlparse(self.path).query).items()}; return self.reply(200, tryout.run(ask.get("q", ""), ask.get("id", "")))
        if path == "/api/questions":
            d = table.page() if search.INDEX.exists() and walks.OUT.exists() else None; return self.reply(200, d) if d else self.reply(409, {"error": "There are no model results yet. Load box_results.json on the Compare page."})
        if path == "/api/summary":
            d = boxes.summary() if search.INDEX.exists() and walks.OUT.exists() else None; f = failures.page() if d else None
            if f: d["causes"] = {c: sum(r["cause"] == c for r in f["rows"]) for c in {r["cause"] for r in f["rows"]}}
            return self.reply(200, d) if d else self.reply(409, {"error": "There are no model results yet. Load box_results.json on the Compare page."})
        if path == "/api/boxes":
            ask = {k: x[0] for k, x in parse_qs(urlparse(self.path).query).items()}
            if ask.get("method") not in mix.METHODS or not search.INDEX.exists() or not walks.OUT.exists(): return self.reply(409, {"error": "Run first: python3 search_app/walks.py"})
            return self.reply(200, boxes.page(ask["method"], ask.get("set", ""), ask.get("key", ""), ask.get("answers") == "1", ask.get("rerank", "")))
        if path == "/api/lab/everything": return self.reply(200, boxes.bundle(), "application/octet-stream", [("Content-Disposition", "attachment; filename=everything.json.gz")]) if search.INDEX.exists() else self.reply(409, "The index is missing.", "text/plain")
        if path == "/api/lab/answers":
            f = boxes.pack_answers() if search.INDEX.exists() else None; return self.reply(200, f, "application/octet-stream", [("Content-Disposition", "attachment; filename=answers_in.json.gz")]) if f else self.reply(409, "Load box_results.json first.", "text/plain")
        if path == "/api/lab/notebook4": return self.reply(200, (HERE / "colab/answers.ipynb").read_bytes(), "application/octet-stream", [("Content-Disposition", "attachment; filename=answers.ipynb")])
        if path == "/api/lab/notebook3": return self.reply(200, (HERE / "colab/fill_the_boxes.ipynb").read_bytes(), "application/octet-stream", [("Content-Disposition", "attachment; filename=fill_the_boxes.ipynb")])
        if path == "/api/lab": return self.reply(200, lab.overview())
        if m := re.fullmatch(r"/api/calls/(runs|lab_runs)/([\w-]+)", path):
            ask = {k: x[0] for k, x in parse_qs(urlparse(self.path).query).items()}; want = {k: ask[k] for k in ("method", "question", "step") if ask.get(k)}
            if ask.get("passage", "").isdigit(): want["passage"] = int(ask["passage"])
            book = HERE / m.group(1) / (m.group(2) + ".calls.jsonl")
            if "save" in ask: return self.reply(200, book.read_bytes(), "application/octet-stream", [("Content-Disposition", f"attachment; filename={book.name}")]) if book.exists() else self.reply(404, "Not found", "text/plain")
            return self.reply(200, guide.calls(book, **want))
        if m := re.fullmatch(r"/api/lab/([\w-]+)/(C-\d+)", path):
            d = lab.detail(*m.groups()); return self.reply(200, d) if d else self.reply(404, {"error": "That question isn't in this run."})
        if path == "/api/benchmark":
            f = HERE / "benchmark/index.json"; return self.reply(200, f.read_bytes() if f.exists() else {"rows": []})
        if m := re.fullmatch(r"/api/run/bench-(C\d+)", path):
            run = test_run(m.group(1)); return self.reply(200, run) if run else self.reply(404, {"error": "That test question isn't saved. Run: python3 search_app/benchmark.py"})
        if m := re.fullmatch(r"/api/run/([\w-]+)", path):
            if NOW["run"] and NOW["run"]["id"] == m.group(1): return self.reply(200, NOW["run"])
            f = RUNS / (m.group(1) + ".json"); return self.reply(200, f.read_bytes()) if f.exists() else self.reply(404, {"error": "That run isn't saved."})
        if path.startswith("/file/"):
            f = (DOCS / path[6:]).resolve()
            if DOCS.resolve() not in f.parents or not f.is_file(): return self.reply(404, "Not found", "text/plain")
            return self.reply(200, f.read_bytes(), "application/octet-stream", [("Content-Disposition", "attachment; filename*=UTF-8''" + quote(f.name))])
        f = (UI / (path.lstrip("/") or "index.html")).resolve()
        if UI.resolve() not in f.parents or not f.is_file(): f = UI / "index.html"
        if not f.is_file(): return self.reply(404, "The site isn't built yet: cd search_app/ui && npm install && npm run build", "text/plain")
        self.reply(200, f.read_bytes(), mimetypes.guess_type(f.name)[0] or "application/octet-stream")

    def do_POST(self):
        origin = self.headers.get("Origin")
        if not self.ours() or (origin and urlparse(origin).hostname not in ("127.0.0.1", "localhost")) or "json" not in self.headers.get("Content-Type", ""): return self.reply(403, {"error": "Refused."})
        try: body = json.loads(self.rfile.read(min(int(self.headers.get("Content-Length") or 0), 60_000_000 if self.path == "/api/lab/import" else 10000)) or b"{}")
        except ValueError: return self.reply(400, {"error": "Not JSON."})
        if self.path.startswith("/api/lab/") and isinstance(body, dict) and search.INDEX.exists():
            do = {"/api/lab/run": lab.start, "/api/lab/meaning": lab.build_meaning, "/api/lab/mark": lab.mark, "/api/lab/import": lambda b: rooms.take_in(b) if b.get("kind") == "room" else excel.take_in(b) if b.get("kind") == "excel" else boxes.take_answers(b) if b.get("kind") == "answers" else boxes.take_in(b) if b.get("kind") == "boxes" else lab.take_in(b)}.get(self.path)
            if do: return self.reply(*do(body))
            if self.path == "/api/lab/estimate":
                try: return self.reply(200, {"usd": round(lab.estimate(body["system"], body["model"], {"open": int(body["open"]), "answer": int(body["answer"]), "rerank": next(iter(guide.RERANK))}, int(body["questions"])), 4)})
                except (KeyError, TypeError, ValueError): return self.reply(400, {"error": "The choices aren't valid."})
            if self.path == "/api/lab/stop": lab.JOB["stop"] = True; return self.reply(200, {"ok": True})
        if self.path.startswith("/api/agent/"): return self.reply(*agent.post(self.path[10:], body if isinstance(body, dict) else {}))
        if self.path == "/api/xlsx/tool": return self.reply(*sheets.tool(body if isinstance(body, dict) else {}))
        if self.path == "/api/run":
            if not search.INDEX.exists(): return self.reply(409, {"error": "The index is missing. Run: python3 search_app/build.py"})
            return self.reply(*start(body if isinstance(body, dict) else {}))
        if self.path == "/api/stop": NOW["stop"] = True; return self.reply(200, {"ok": True})
        self.reply(404, {"error": "Not found."})


if __name__ == "__main__":
    try: server = ThreadingHTTPServer(("127.0.0.1", PORT), Site)
    except OSError: sys.exit(f"Port {PORT} is in use. The site may already be running: open http://127.0.0.1:{PORT}")
    print(f"Open http://127.0.0.1:{PORT}" + ("" if search.INDEX.exists() else "\nThe index is missing. Run first: python3 search_app/build.py")); server.serve_forever()
