"""Every question in one table, for the page 'All questions': its hops, whether it is solved now, and what a query rewrite does. Free: saved results plus BM25 on this computer."""
import json
from pathlib import Path
import boxes, failures, lab, lost, mix, search, walks

FILE = Path(__file__).resolve().parent / "rewrites.txt"; BACK = FILE.with_name("expansions.json"); HELD = {}


def rewrites(): return {"C-" + a: (int(h), t) for a, h, t in (l.split("|", 2) for l in FILE.read_text().splitlines() if l and l[0] != "#")}


def page():
    s = next((x for x in boxes.sets() if x["source"] == "Colab" and x["scores"]), None)
    if not s: return None
    stamp = (s["id"], *(f.stat().st_mtime if f.exists() else 0 for f in (FILE, BACK, lab.LABELS, lab.FIXES)))
    if stamp in HELD: return HELD[stamp]
    saved = json.loads(walks.OUT.read_text()); room = search.Room(); marks = lab.labels(); new = rewrites(); back = json.loads(BACK.read_text()) if BACK.exists() else {}; rows = []
    for q in lab.QUESTIONS:
        i = q["id"]; good = lab.truth(q, marks); at = lambda hits: next((n for n, p in enumerate(hits, 1) if p in good), None)
        now = at(mix.passages(s, failures.KEY, {**q, "hits": saved["bm25"][i]})); ok = bool(now and now <= 10); hops, text = new.get(i, (1, "")); full = lab.ASKED.get(i, {}).get("full") or q["question"]
        r = {"id": i, "title": q["question"], "full": full, "known": q["answer"], "hops": 1 if ok else hops, "now": now, "why": "", "rewrite": "", "by_rewrite": None, "by_full": None}
        if not ok: r.update(why="low" if now else (lost.why(room, q, good) or {"cause": "wording"})["cause"], rewrite=text, by_rewrite=at(lab.words(room, text)) if text else None, by_full=at(lab.words(room, full)))
        if not now and i in back: r["back"] = back[i]
        rows.append(r)
    HELD.clear(); HELD[stamp] = {"rows": rows}; return HELD[stamp]
