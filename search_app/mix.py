"""The model boxes of the animated pages: which passages reach the model when each box is on or off.
Only standard Python, because the Colab notebook uses this file too. A setting is written method|embedding|rating|reranker, for example beam|1|0|1.
A data set holds what the models gave, once: the 100 closest passages per question (embed), a score per question and passage (scores),
the opened passages of every tree search (walks) and the answers. Any mix of boxes is put together from these, so no model is called again."""
import bisect
import search

METHODS = ("bm25", "beam", "mcts"); TOP = 10
KEYS = [f"{m}|{e}|{t}|{r}" for m in METHODS for e in (0, 1) for t in ((0,) if m == "bm25" else (0, 1)) for r in (0, 1)]


def merge(lists, k):
    """Reciprocal rank fusion: a passage gets 1 / (60 + its place) from every list it is in."""
    s = {}
    for hits in lists:
        for i, p in enumerate(hits): s[p] = s.get(p, 0) + 1 / (60 + i)
    return sorted(s, key=lambda p: -s[p])[:k]


def ranks(scores, hits):
    """Turns raw scores into 0 to 1: the share of BM25's passages for the question that score lower. Works for every reranker, whatever its scale."""
    base = sorted(scores[p] for p in hits if p in scores)
    return lambda s: bisect.bisect_left(base, s) / max(1, len(base))




class Helper:
    """Takes the place of the rules in search.py. near: passages found by meaning. rate(pids): 0 to 1 for each passage."""

    def __init__(self, near=None, rate=None): self.near, self.rate, self.start = near, rate, None

    def first(self, room, n):
        if not self.near: return room.look_up(list(room.qwords), n)
        if self.start is None: self.start = merge([room.look_up(list(room.qwords), 100), self.near], 200)
        return self.start[:n]

    def follow(self, room, pid): return [(c, room.follow(c)) for c in room.clues(pid, 10)]

    def warm(self, room, pids):
        if self.rate: self.rate(list(dict.fromkeys(pids)))

    def score(self, room, path):
        rule = search.rule(room, path)
        return .85 * self.rate([path[-1]])[path[-1]] + .15 * rule if self.rate else rule


def before(data, key, q):
    """The passages in order, before reranking. None if this mix isn't saved."""
    m, e, t, _ = key.split("|"); near = data["embed"].get(q["id"]) if e == "1" else None
    if e == "1" and not near: return None
    if m == "bm25": return merge([q["hits"], near], 100) if near else q["hits"]
    row = data["walks"].get(f"{m}|{e}|{t}", {}).get(q["id"]); return row and row["opened"]


def passages(data, key, q):
    ready = data.get("orders", {}).get(key)
    if ready: return ready.get(q["id"])
    hits = before(data, key, q)
    if not hits or key[-1] == "0": return hits
    s = data["scores"].get(q["id"]) or {}
    return sorted(hits, key=lambda p: -s[str(p)]) if all(str(p) in s for p in hits) else None
