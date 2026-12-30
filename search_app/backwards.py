"""Query expansion in two ways, for every question.   python3 search_app/backwards.py     free, no model
  backwards    looks at the right passage and finds the fewest words that would have found it (never a word of the answer). Not a method, but the most that added words can do.
  systematic   never sees the right passage: takes words from the first passages of the first search (RM3 style), and adds them to the question."""
import json, math, re, sys, time
from collections import Counter
from pathlib import Path
import numpy as np
import asked, boxes, failures, lab, mix, search, walks

OUT = Path(__file__).resolve().parent / "backwards.json"; ADD = 5; WORDS = 20
room = search.Room(); DOC = dict(room.db.execute("select id, doc from passages")); SIZE = max(DOC) + 1; DOCS = np.zeros(SIZE, int)
for p, d in DOC.items(): DOCS[p] = d
CACHE = {}; TEXT = {}


def score(w):
    """The BM25 points of one word for every passage. Points of several words simply add up."""
    if w not in CACHE:
        a = np.zeros(SIZE, np.float32); r = room.db.execute('select rowid, bm25(words, 2.0, 1.0) from words where words match ?', (f'"{w}"',)).fetchall()
        if r: i = np.array([x[0] for x in r]); a[i] = [-x[1] for x in r]
        CACHE[w] = (a, len(r), len(set(DOCS[[x[0] for x in r]].tolist())) if r else 0)
        if len(CACHE) > 2500: CACHE.pop(next(iter(CACHE)))
    return CACHE[w]


def total(ws, extra=(), part=1.0):
    s = np.zeros(SIZE, np.float32)
    for w in ws: s = s + score(w)[0]
    for w, x in extra: s = s + part * x * score(w)[0]
    return s


def place(s, good): b = max(s[g] for g in good); return int((s > b).sum()) + 1 if b > 0 else None
def top(s, k): i = np.argpartition(-s, k)[:k]; return i[np.argsort(-s[i])].tolist()


def words(p):
    if p not in TEXT:
        path, t = room.db.execute("select d.path, p.text from passages p join docs d on d.id=p.doc where p.id=?", (int(p),)).fetchone(); TEXT[p] = Counter(w for w in re.findall(r"[a-z0-9]+", (re.sub(r"[-_/.]", " ", path.split("/")[-1]) + " " + t).lower()) if len(w) > 2 and w not in search.COMMON)
    return TEXT[p]


def usable(w, own, ban): return w.isalpha() and w not in own and w not in ban and score(w)[2] >= 3


def back(own, good, ban):
    """Add one word at a time, always the one that lifts a right passage most."""
    s = total(own); now = place(s, good); near = sorted(good, key=lambda g: -s[g])[:6]; pool = Counter()
    for g in near:
        for w, n in words(g).items():
            if usable(w, own, ban): pool[w] = max(pool[w], (1 + math.log(n)) * math.log(SIZE / (1 + score(w)[1])))
    pool = [w for w, _ in pool.most_common(60)]; got = []
    while len(got) < ADD and (now is None or now > 10):
        best = min(((place(s + score(w)[0], good) or 10 ** 9, w) for w in pool if w not in got), default=None)
        if not best or (now and best[0] >= now): break
        now, w = best; got.append(w); s = s + score(w)[0]
    return got, now


def feedback(own, first):
    """RM3: the words that stand out in the first passages, weighted."""
    c = Counter()
    for n, p in enumerate(first, 1):
        ws = words(p); size = sum(ws.values()) or 1
        for w, k in ws.items():
            if w.isalpha() and w not in own: c[w] += k / size / (n + 1)
    c = {w: v * math.log(SIZE / (1 + score(w)[1])) for w, v in c.most_common(80) if score(w)[2] >= 3}; best = sorted(c.items(), key=lambda x: -x[1])[:WORDS]; m = best[0][1] if best else 1; return [(w, v / m) for w, v in best]


if __name__ == "__main__":
    s0 = next(x for x in boxes.sets() if x["source"] == "Colab" and x["scores"]); saved = json.loads(walks.OUT.read_text()); marks = lab.labels(); half = int(sys.argv[1]) if len(sys.argv) > 1 else None; t0 = time.time(); out = json.loads(OUT.read_text()) if OUT.exists() else {}
    for q in lab.QUESTIONS:
        i = q["id"]
        if i in out: continue
        if time.time() - t0 > (half or 10 ** 9): break
        good = sorted(lab.truth(q, marks)); own = search.tokens(q["question"]); hits = mix.passages(s0, failures.KEY, {**q, "hits": saved["bm25"][i]}); now = next((n for n, p in enumerate(hits, 1) if p in good), None); base = total(own); r = {"now": now, "short": place(base, good)}
        a = lab.ASKED.get(i, {"must": [], "full": ""}); ban = {w for m in a["must"] for x in m for w in re.findall(r"[a-z]+", x.lower())} - set(own)
        a1 = feedback(own, top(base, 10)); a2 = feedback(own, hits[:10])
        r["prf"] = {"words": [w for w, _ in a1], "place": place(total(own, a1, .5), good)}; r["prf_best"] = {"words": [w for w, _ in a2], "place": place(total(own, a2, .5), good)}
        wide = top(base, 100); seen = set(); spread = [p for p in wide if not (DOC[p] in seen or seen.add(DOC[p]))][:10]; a3 = feedback(own, spread); r["prf_files"] = {"words": [w for w, _ in a3], "place": place(total(own, a3, .5), good)}
        if not now or now > 10: r["back"] = dict(zip(("words", "place"), back(own, good, ban)))
        out[i] = r
    OUT.write_text(json.dumps(out)); print(len(out), "of", len(lab.QUESTIONS), round(time.time() - t0))
