"""BM25 taken apart, for the page 'How BM25 works'. The sums are the ones SQLite's own bm25() does; `python3 search_app/explain.py` checks that."""
import json, math, re, unicodedata
import search

K1, B, TITLE = 1.2, .75, 2.0  # SQLite's constants, and our choice that a word in the file name counts double


def split(text): return re.findall(r"[^\W_]+", "".join(c for c in unicodedata.normalize("NFD", text.lower()) if not unicodedata.combining(c)))


def numbers(blob):
    """SQLite's packed whole numbers"""
    out, v = [], 0
    for b in blob:
        v = v << 7 | b & 127
        if not b & 128: out.append(v); v = 0
    return out


def times(part, whole):
    """how often a word or phrase is in a list of words"""
    return sum(whole[i:i + len(part)] == part for i in range(len(whole) - len(part) + 1))


def explain(q, clue="", k=50):
    """One search. With a clue it is a step of a trail: the clue must be there, together with at least one word of the question."""
    room = search.Room(); db = room.db; words = search.tokens(q)[:8]; used = set(words); ask = " OR ".join(f'"{w}"' for w in words)
    clue = " ".join(re.findall(r"\w+", clue))[:120]
    if clue and words: ask = f'"{clue}" AND ({ask})'; words = [clue] + words
    dropped = [w for w in dict.fromkeys(re.findall(r"[a-z0-9]+", q.lower())) if w not in used]
    stat = numbers(db.execute("select block from words_data where id=1").fetchone()[0]); n, average = stat[0], sum(stat[1:]) / stat[0]
    terms = []
    for w in words:
        df = db.execute("select count(*) from words where words match ?", (f'"{w}"',)).fetchone()[0]
        terms.append({"word": w, "in": df, "rare": max(1e-6, math.log((n - df + .5) / (df + .5))), "first": [r[0] for r in db.execute("select rowid from words where words match ? limit 6", (f'"{w}"',))]})
    hits = []
    if words:
        for pid, real, path, text, size in db.execute("""select w.rowid, bm25(words, ?, 1.0), d.path, p.text, z.sz from words w join passages p on p.id=w.rowid join docs d on d.id=p.doc join words_docsize z on z.id=w.rowid
                                                         where words match ? order by bm25(words, ?, 1.0) limit ?""", (TITLE, ask, TITLE, k)):
            name = path.split("/")[-1]; title, body = split(re.sub(r"[-_/.]", " ", name.rsplit(".", 1)[0])), split(text)
            hits.append({"id": pid, "file": name, "path": path, "text": text, "length": sum(numbers(size)), "real": -real, "count": {w: [times(split(w), title), times(split(w), body)] for w in words}})
    return {"query": q, "clue": clue, "ask": ask if words else "", "words": words, "dropped": dropped, "passages": n, "average": average, "k1": K1, "b": B, "title": TITLE, "terms": terms, "hits": hits}


def clues(pid):
    """What an opened passage offers as next searches: the same choice beam search and MCTS make."""
    room = search.Room(); room.start("x", 1); return room.clues(pid, 10)


EXAMPLE = {}


def example(q="WGA settlement amount", fact="guild unreserved amount"):
    """A real trail of beam search from its first search to the passage with the fact."""
    if not EXAMPLE:
        room = search.Room(); goal = next((set(f["passages"]) for e in json.loads((search.HERE / "evidence.json").read_text()) if e["question"] == q for f in e["facts"] if f["title"] == fact), set())
        _, log = search.run(room, "beam", q, 40); path = next((p for x in log for _, p in x["tried"] if p[-1] in goal), [])
        EXAMPLE.update(question=q, fact=fact, steps=[{"clue": room.why.get(f"{a}>{b}", ""), "passage": b} for a, b in zip([None] + path, path)])
    return EXAMPLE


def total(e, h):
    s = 0
    for t in e["terms"]: f = h["count"][t["word"]][0] * e["title"] + h["count"][t["word"]][1]; s += t["rare"] * f * (e["k1"] + 1) / (f + e["k1"] * (1 - e["b"] + e["b"] * h["length"] / e["average"]))
    return s


if __name__ == "__main__":
    worst = seen = 0
    trail = [(example()["question"], s["clue"]) for s in example()["steps"]]; print("Example trail:", trail)
    for q, clue in trail + [(x["question"], "") for x in json.loads((search.HERE / "questions.json").read_text())[:60]]:
        e = explain(q, clue)
        for h in e["hits"]: worst = max(worst, abs(total(e, h) - h["real"])); seen += 1
    print(f"{seen} scores taken apart, largest difference from SQLite's own: {worst:.6f}")
