"""Why questions fail, for the page 'Failures and fixes'. The causes in failures.txt were read by hand. Everything else is worked out here from the saved results. Free."""
import json
from collections import Counter
from pathlib import Path
import boxes, lab, lost, mix, search, walks

FILE = Path(__file__).resolve().parent / "failures.txt"; KEY = "bm25|1|0|1"; HELD = {}


def causes(): return {"C-" + i: (c, note) for i, c, note in (l.split("|", 2) for l in FILE.read_text().splitlines() if l and l[0] != "#")}


def snippet(text, words, n=330):
    """The part of a passage around the first of these words."""
    low = text.lower(); at = min((a for a in (low.find(w.lower()) for w in words if len(w) > 1) if a >= 0), default=0); a = max(0, at - 110); return ("…" if a else "") + text[a:a + n].strip() + ("…" if len(text) > a + n else "")


def cap(hits, doc, most):
    """At most so many passages per file."""
    seen, out = Counter(), []
    for p in hits:
        if seen[doc[p][0]] < most: seen[doc[p][0]] += 1; out.append(p)
    return out


def page():
    s = next((x for x in boxes.sets() if x["source"] == "Colab" and x["scores"]), None)
    if not s: return None
    if s["id"] in HELD: return HELD[s["id"]]
    saved = json.loads(walks.OUT.read_text()); room = search.Room(); marks = lab.labels(); why = causes(); doc = {p: (d, n) for p, d, n in room.db.execute("select id, doc, part from passages")}; back = {v: k for k, v in doc.items()}; path = dict(room.db.execute("select id, path from docs"))
    text = lambda p: room.db.execute("select text from passages where id=?", (p,)).fetchone()[0]; show = lambda p, words: {"file": path[doc[p][0]].split("/")[-1], "text": snippet(text(p), words)}
    before = lab.labels(False); fixed = []; rows, found, won, gone, near, checked, tried = [], 0, 0, 0, 0, 0, Counter()
    for q in lab.QUESTIONS:
        i = q["id"]; good = lab.truth(q, marks); hits = mix.passages(s, KEY, {**q, "hits": saved["bm25"][i]}); at = next((n for n, p in enumerate(hits, 1) if p in good), None); ok = bool(at and at <= 10)
        a = lab.ASKED.get(i, {"full": "", "must": []}); reply = (s["answers"].get(KEY) or {}).get(i); right = lab.right(q, reply) if reply else None; hit = {m: bool(set(cap(hits, doc, m)[:10]) & good) for m in (1, 2, 3)}
        for m in hit: tried[m] += hit[m]
        beside = not ok and any(back.get((doc[p][0], doc[p][1] + o)) in good for p in hits[:10] for o in (-1, 1)); found += ok; won += hit[2] and not ok; gone += ok and not hit[2]; near += beside; checked += ok and right is not None
        if ok and not set(hits[:10]) & lab.truth(q, before):
            must = [w for m in a["must"] for w in m]; fixed.append({"id": i, "question": q["question"], "known": q["answer"], "search": True, "cause": "key", "note": a["full"], "place": at, "reply": reply, "same_file": False, "cap": False, "beside": False, "good": show(hits[at - 1], must or search.tokens(q["question"])), "first": show(hits[0], search.tokens(q["question"]))})
        if ok and right is not False: continue
        cause, note = why.get(i, ("", ""))
        if (cause in ("title", "number", "blind")) != ok: cause = note = ""  # the results changed since the reading
        words = search.tokens(q["question"]); must = [w for m in a["must"] for w in m]; best = hits[at - 1] if at else (lost.why(room, q, good) or {}).get("passage") or min(good)
        rows.append({"id": i, "question": q["question"], "known": q["answer"], "search": not ok, "cause": cause, "note": note, "place": at, "reply": reply, "same_file": not ok and any(doc[p][0] == doc[g][0] for p in hits[:10] for g in good), "cap": hit[2] and not ok, "beside": beside, "good": show(best, must or words), "first": show(hits[0], words)})
    HELD[s["id"]] = {"n": len(lab.QUESTIONS), "found": found, "checked": checked, "rows": rows, "fixed": fixed, "cap": {"won": won, "lost": gone, "verdict": boxes.verdict(won, gone, len(lab.QUESTIONS)), "tried": dict(tried)}, "beside": near, "models": s["models"]}; return HELD[s["id"]]
