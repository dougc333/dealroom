"""Why a right passage wasn't found.  python3 search_app/lost.py     free
For every question, the right passage that has most of the question's words is compared with the text around it:
  context   a word of the question is missing in the passage, but is close by in the same file: cutting the file into passages lost it
  wording   a word is missing and isn't close by either: the documents use other words
  crowded   the passage has all the words, but others scored higher"""
import json, re
from pathlib import Path
import search

HERE = Path(__file__).resolve().parent; NEAR = 3; DONE = {}


def has(word, text): return re.search(rf"(?<![a-z0-9]){re.escape(word)}(?![a-z0-9])", text) is not None


def why(room, q, good):
    key = (q["id"], tuple(sorted(good)))
    if key in DONE: return DONE[key]
    words = search.tokens(q["question"]); best = None
    for p in sorted(good)[:60]:
        path, text, doc, part = room.db.execute("select d.path, p.text, p.doc, p.part from passages p join docs d on d.id=p.doc where p.id=?", (p,)).fetchone()
        low = (re.sub(r"[-_/.]", " ", path.split("/")[-1]) + "\n" + text).lower(); gone = [w for w in words if not has(w, low)]
        if best is None or len(gone) < len(best[1]): best = (p, gone, doc, part)
    if best is None: return None
    p, gone, doc, part = best; around = " ".join(t.lower() for t, in room.db.execute("select text from passages where doc=? and part between ? and ? and part<>?", (doc, part - NEAR, part + NEAR, part)))
    near = [w for w in gone if has(w, around)]
    DONE[key] = {"cause": "crowded" if not gone else "context" if near else "wording", "passage": p, "missing": gone, "near": near, "words": words}; return DONE[key]


if __name__ == "__main__":
    import collections, lab
    room = search.Room(); marks = lab.labels(); run = json.loads(max(lab.RUNS.glob("*.json"), key=lambda f: (json.loads(f.read_text())["system"] == "bm25", f.stat().st_mtime)).read_text()); s = lab.scored(run, marks)
    for name, pick in (("found in the top 10", lambda x: x and x <= 10), ("only in the top 100", lambda x: x and x > 10), ("not in the top 100", lambda x: not x)):
        c = collections.Counter(why(room, lab.BY_ID[i], lab.truth(lab.BY_ID[i], marks))["cause"] for i, x in s.items() if pick(x["place"])); print(name, sum(c.values()), dict(c))
