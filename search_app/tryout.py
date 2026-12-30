"""The BM25 search box for testing expansion words. Free, no model."""
import json, re
from pathlib import Path
import asked, failures, lab, search

FILE = Path(__file__).resolve().parent / "one_hop.json"; DEEP = 20000


def words(): return json.loads(FILE.read_text()) if FILE.exists() else {}


def page():
    w = words(); return {"rows": [{"id": q["id"], "title": q["question"], "full": lab.ASKED.get(q["id"], {}).get("full") or q["question"], "known": q["answer"], **({"add": w[q["id"]]} if q["id"] in w else {})} for q in lab.QUESTIONS]}


def run(text, qid):
    room = search.Room(); ws = search.tokens(text); q = lab.BY_ID.get(qid); good = lab.truth(q, lab.labels()) if q else set(); must = lab.ASKED.get(qid, {}).get("must") or []; hits = room.look_up(ws, DEEP) if ws else []
    show = lambda p: room.db.execute("select d.path, p.text from passages p join docs d on d.id=p.doc where p.id=?", (p,)).fetchone(); out = []
    for n, p in enumerate(hits[:10], 1): path, t = show(p); out.append({"place": n, "file": path.split("/")[-1], "folder": path.rsplit("/", 1)[0], "text": failures.snippet(t, ws), "right": p in good, "answer": p in good and bool(must) and asked.right(must, t)})
    at = next((n for n, p in enumerate(hits, 1) if p in good), None); best = hits[at - 1] if at else min(good) if good else None; low = ""
    if best: path, t = show(best); low = (re.sub(r"[-_/.]", " ", path.split("/")[-1]) + " " + t).lower()
    have = set(re.findall(r"[a-z0-9]+", low))
    return {"words": [{"word": w, "passages": room.db.execute("select count(*) from words where words match ?", (f'"{w}"',)).fetchone()[0], "in": w in have} for w in ws], "dropped": [w for w in dict.fromkeys(re.findall(r"[A-Za-z0-9]+", text)) if w.lower() not in ws], "place": at, "deep": DEEP, "hits": out, "known": bool(q)}
