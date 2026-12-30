#!/usr/bin/env python3
"""Hill climbing on the settings of the data room search.   python3 climber/server.py   then open http://127.0.0.1:8774
Free: no model and no internet. Needs numpy."""
import json, multiprocessing, os, random, re, sys, threading, time
from datetime import datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
import search

HERE = Path(__file__).resolve().parent; RUNS = Path(os.environ.get("CLIMBER_RUNS") or HERE / "runs"); DIST = HERE / "ui/dist"; PORT = int(os.environ.get("PORT", 8774))
GAIN = .001   # a change is kept only if the score goes up by more than this
ORDER = ["media-recap", "grocery-horizontal-merger", "restaurant-pe-buyout", "sports-media-consolidation", "cybersecurity-tuck-in",
         "aerospace-vertical-integration", "enterprise-software-diversification", "oil-gas-horizontal-merger", "pharma-pipeline-acquisition", "rail-horizontal-merger"]
ROOMS = {r: json.loads((search.DATA / f"{r}.json").read_text(encoding="utf-8")) for r in ORDER}; DEV = [r for r in ORDER if ROOMS[r]["group"] == "dev"]; TEST = [r for r in ORDER if ROOMS[r]["group"] == "test"]
lock = threading.Lock(); stop = threading.Event(); run = None; busy = ""; problem = ""; workers = []
rate = lambda x: round(x, 5)


def numbers(places): return {"score": rate(search.score(places)), "top10": rate(search.mean(places, 10)), "top20": rate(search.mean(places, 20))}


def ask(rooms, p, work=search.room_places):
    """Places for all questions of these rooms. Each worker keeps its own rooms in memory."""
    if not workers: workers.extend(multiprocessing.get_context("spawn").Pool(1) for _ in range(min(5, max(2, (os.cpu_count() or 2) - 1))))
    return [j.get(300) for j in [workers[ORDER.index(r) % 5 % len(workers)].apply_async(work, ((r, p),)) for r in rooms]]


def save(r):
    RUNS.mkdir(parents=True, exist_ok=True); f = RUNS / f"{r['id']}.json"; t = f.with_suffix(".tmp"); t.write_text(json.dumps(r), encoding="utf-8"); os.replace(t, f)


def climb(r):
    global busy, problem
    rng = random.Random(r["seed"]); knobs = r["knobs"]; p = dict(r["start"]); seen = {}; hits = None; here = None

    def look(q, knob, old):
        nonlocal hits
        k = json.dumps(q, sort_keys=True)
        if k in seen: return *seen[k], None
        t = time.time(); places = ask(DEV, q); n = numbers(places); seen[k] = n["score"], places; now = [[x <= 10 for x in room] for room in places]
        hits = now if hits is None else [[a or b for a, b in zip(x, y)] for x, y in zip(hits, now)]; time.sleep(max(0, r["pause"] - (time.time() - t)))
        return n["score"], places, line(q, knob, old, n, places)

    def line(q, knob, old, n, places): return {"knob": knob, "from": old, "to": q[knob] if knob else None, **n, "kept": False, "blocked": "", "places": places, "any10": rate(sum(sum(x) / len(x) for x in hits) / len(hits))}

    def tell(step):
        with lock: r["steps"].append(step)
    try:
        trip = numbers(ask(DEV, p, search.round_trip))["score"]; r["ruler"] = trip
        if abs(trip - MAX["dev"]) > .0005: raise RuntimeError(f"the harness check gives {trip:.1%}, not the maximum of {MAX['dev']:.1%}")
        best, here, step = look(p, None, None); step["kept"] = True; tell(step); going = True
        while going and not stop.is_set():
            going = False; moves = [(k, s) for k in knobs for s in (-1, 1, -2, 2)]; rng.shuffle(moves)
            for k, s in moves:
                if stop.is_set(): break
                i = search.STEPS[k].index(p[k]) + s
                if not 0 <= i < len(search.STEPS[k]): continue
                q = {**p, k: search.STEPS[k][i]}; new, places, step = look(q, k, p[k]); better = new > best + GAIN; blocked = search.guard(here, places) if better and r["guard"] else ""; kept = better and not blocked
                if kept and not step: step = line(q, k, p[k], numbers(places), places)   # refused earlier, allowed from here
                if step:
                    step["kept"], step["blocked"] = kept, blocked
                    if not kept: del step["places"]
                    tell(step)
                if kept: best, here, p, going = new, places, q, True
        with lock: r["state"] = "stopped" if stop.is_set() else "done"; r["best"] = p
        save(r)
    except Exception as e:
        with lock: r["state"] = "failed"; problem = f"The climb stopped: {type(e).__name__}: {e}"
    finally: busy = ""


def test(r):
    """The test rooms: the settings of today and the ones this climb found."""
    global busy, problem
    try:
        a, b = ask(TEST, search.NOW), ask(TEST, r["best"])
        with lock: r["test"] = {"now": {**numbers(a), "places": a}, "best": {**numbers(b), "places": b}, "at": datetime.now().isoformat(timespec="seconds")}
        save(r)
    except Exception as e: problem = f"The test stopped: {type(e).__name__}: {e}"
    finally: busy = ""


def saved(): return sorted(RUNS.glob("*.json"), reverse=True) if RUNS.exists() else []
def read(f): r = json.loads(f.read_text(encoding="utf-8")); r["start"] = {**search.NOW, **r["start"]}; r["best"] = r["best"] and {**search.NOW, **r["best"]}; return {"guard": False, "ruler": None, **r}   # older runs know fewer settings


REACH = {r: search.reachable(r) for r in ORDER}; MAX = {g: rate(sum(sum(REACH[r]) / len(REACH[r]) for r in rs) / len(rs)) for g, rs in (("dev", DEV), ("test", TEST))}


def info():
    return {"rooms": [{k: ROOMS[r][k] for k in ("room", "group", "files", "passages", "points", "questions")} | {"reach": REACH[r]} for r in ORDER], "steps": search.STEPS, "now": search.NOW, "gain": GAIN,
            "max": MAX, "drop": search.ROOM_DROP}


INFO = json.dumps(info(), ensure_ascii=False).encode()


def start(q):
    global run, busy, problem
    knobs = [k for k in search.STEPS if k in q.get("knobs", [])]
    if not knobs: raise ValueError("Switch on at least one setting.")
    if q.get("from") not in ("now", "random"): raise ValueError("Unknown starting point.")
    seed = int(q["seed"]) if "seed" in q else random.randrange(1000); pause = min(3, max(0, float(q.get("pause", .3))))
    with lock:
        if busy: raise ValueError("Something is still running.")
        busy = "climb"; problem = ""; stop.clear(); first = dict(search.NOW)
        if q["from"] == "random": rng = random.Random(seed); first |= {k: rng.choice(search.STEPS[k]) for k in knobs}
        run = {"id": datetime.now().strftime("%Y%m%d-%H%M%S"), "from": q["from"], "seed": seed, "guard": bool(q.get("guard", True)), "ruler": None, "knobs": knobs, "start": first, "pause": pause, "steps": [], "state": "running", "best": None, "test": None}
    threading.Thread(target=climb, args=(run,), daemon=True).start()


class Site(BaseHTTPRequestHandler):
    def log_message(self, *a): pass

    def send(self, code, body, kind="application/json; charset=utf-8"):
        body = body if isinstance(body, bytes) else json.dumps(body, ensure_ascii=False).encode(); self.send_response(code); self.send_header("Content-Type", kind); self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store"); self.send_header("X-Content-Type-Options", "nosniff"); self.end_headers(); self.wfile.write(body)

    def ours(self): return re.sub(r":\d+$", "", self.headers.get("Host", "")) in ("127.0.0.1", "localhost") and self.headers.get("Origin", "http://" + self.headers.get("Host", "")) == "http://" + self.headers.get("Host", "")

    def do_GET(self):
        if not self.ours(): return self.send(403, {"error": "Only this computer can use this page."})
        path, _, query = self.path.partition("?")
        if path == "/api/info": return self.send(200, INFO)
        if path == "/api/run":
            m = re.fullmatch(r"id=([\d-]*)&since=(\d{1,6})", query); id, since = (m[1], int(m[2])) if m else ("", 0)
            with lock:
                r = run or {"id": "", "steps": [], "state": "none", "test": None}; since = since if id == r["id"] else 0
                return self.send(200, {**r, "steps": r["steps"][since:], "since": since, "busy": busy, "problem": problem})
        if path == "/api/runs":
            rows = [read(f) for f in saved()[:30]]
            return self.send(200, [{"id": r["id"], "from": r["from"], "state": r["state"], "tried": len(r["steps"]), "knobs": len(r["knobs"]), "guard": r["guard"], "first": r["steps"][0]["score"], "score": max(s["score"] for s in r["steps"] if s["kept"]), "test": r["test"] and {k: {"top10": r["test"][k]["top10"], "top20": r["test"][k]["top20"]} for k in ("now", "best")}} for r in rows if r["steps"]])
        f = (DIST / path.lstrip("/")).resolve() if path != "/" else DIST / "index.html"
        if not f.is_relative_to(DIST) or not f.is_file(): return self.send(404, {"error": "Not found."})
        self.send(200, f.read_bytes(), {".html": "text/html; charset=utf-8", ".js": "text/javascript", ".css": "text/css", ".svg": "image/svg+xml"}.get(f.suffix, "application/octet-stream"))

    def do_POST(self):
        global run, busy, problem
        if not self.ours() or self.headers.get("Content-Type") != "application/json": return self.send(403, {"error": "Only this page can do that."})
        try:
            q = json.loads(self.rfile.read(min(20000, int(self.headers.get("Content-Length", 0)))) or b"{}")
            if self.path == "/api/start": start(q)
            elif self.path == "/api/stop": stop.set()
            elif self.path == "/api/test":
                with lock:
                    if busy or not run or not run["best"]: raise ValueError("Finish a climb first.")
                    busy = "test"; problem = ""
                threading.Thread(target=test, args=(run,), daemon=True).start()
            elif self.path == "/api/open":
                f = next((f for f in saved() if f.stem == q.get("id")), None)
                if not f: raise ValueError("That run is not there.")
                r = read(f)
                with lock:
                    if busy: raise ValueError("Something is still running.")
                    run = r; problem = ""
            else: return self.send(404, {"error": "Not found."})
            self.send(200, {"ok": True})
        except (ValueError, TypeError, KeyError, AttributeError) as e: self.send(400, {"error": str(e) or "That didn't work."})


if __name__ == "__main__":
    if saved(): run = read(saved()[0])
    try: site = ThreadingHTTPServer(("127.0.0.1", PORT), Site)
    except OSError: sys.exit(f"Port {PORT} is in use. Maybe the page is already running: http://127.0.0.1:{PORT}")
    print(f"Hill climber: http://127.0.0.1:{PORT}", flush=True)
    try: site.serve_forever()
    except KeyboardInterrupt: pass
