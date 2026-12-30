"""The search with its nine settings, and how good it is for one room. Used by server.py."""
import json
from pathlib import Path
import numpy as np

DATA = Path(__file__).resolve().parent / "data"
STEPS = {"k1": [.4, .8, 1.2, 1.6, 2.2, 3], "b": [0, .15, .3, .45, .6, .75, .9], "title": [0, .5, 1, 2, 3, 5, 8], "stem": [0, .25, .5, .75, 1], "idf": [.5, .75, 1, 1.25, 1.5, 2],
         "cover": [0, .5, 1, 2, 3], "pairs": [0, .1, .2, .4, .8], "file": [0, .05, .1, .2, .4], "cap": [0, 5, 3, 2, 1],
         "short": [0, .5, 1], "abbr": [0, .5, 1, 2], "lead": [0, .25, .5, 1, 2], "note": [0, .15, .3, .5]}   # the last four came from reading misses
NOW = {"k1": 1.2, "b": .75, "title": 2, "stem": 0, "idf": 1, "cover": 0, "pairs": 0, "file": 0, "cap": 0, "short": 0, "abbr": 0, "lead": 0, "note": 0}   # what the search app uses
MISS = 9999
ROOM_DROP, LOST_PER_WON = .005, .5   # the guardrails: no room may drop by more than half a point, and at most one question lost for two won


def load(room):
    """The passages that could be an answer, per question: about 3,000 that share words with it, found with seven different searches."""
    z = np.load(DATA / f"{room}.npz"); a = {k: z[k] for k in z.files}; out = []; m = w = c = 0
    for t, n in zip(a["T"], a["C"]):
        q = {k: a[k][m:m + t * n].reshape(t, n).astype(np.float32) for k in ("tb", "tt", "sb", "st", "ab", "ld")}
        q |= {k: a[k][c:c + n] for k in ("ln", "doc", "pid", "gold", "note")} | {"bg": a["bg"][c:c + n] / max(1, t - 1 - a["short"][w:w + t].sum()), "short": a["short"][w:w + t], "dfe": a["dfe"][w:w + t], "dfs": a["dfs"][w:w + t]}
        out.append(q); m += t * n; w += t; c += n
    return int(a["N"]), out


def place(q, N, p):
    """The place of the first right passage for one question, or MISS."""
    use = np.where(q["short"], p["short"], 1.); more = p["abbr"] * q["ab"] + p["lead"] * q["ld"] if p["abbr"] or p["lead"] else 0
    s, cov, norm = 0, 0, p["k1"] * (1 - p["b"] + p["b"] * q["ln"])
    for share, body, title, df in ((1 - p["stem"], q["tb"], q["tt"], q["dfe"]), (p["stem"], q["sb"], q["st"], q["dfs"])):
        if not share: continue
        f = body + p["title"] * title + more; rare = np.maximum(1e-6, np.log((N - df + .5) / (df + .5)))
        s = s + share * ((use * rare ** p["idf"] / rare[~q["short"]].mean() ** (p["idf"] - 1))[:, None] * f * (p["k1"] + 1) / (f + norm)).sum(0)
        if p["cover"]: cov = cov + share * ((use * rare) @ (f > 0)) / (use * rare).sum()
    if p["cover"]: s = s * cov ** p["cover"]
    if p["pairs"]: s = s * (1 + p["pairs"] * q["bg"])
    if p["note"]: s = s * (1 - p["note"] * q["note"])
    if p["file"]:   # a passage gets a share of the best other passage of its file
        d = np.unique(q["doc"], return_inverse=True)[1].ravel(); o = np.argsort(-s); rest = np.ones(len(o), bool); rest[np.unique(d[o], return_index=True)[1]] = False
        o = o[rest]; files, at = np.unique(d[o], return_index=True); second = np.zeros(d.max() + 1); second[files] = s[o[at]]; s = s + p["file"] * second[d]
    order = np.lexsort((q["pid"], -s))[:1500]
    if p["cap"]:
        seen, keep = {}, []
        for j in order:
            f = q["doc"][j]; seen[f] = seen.get(f, 0) + 1
            if seen[f] <= p["cap"]: keep.append(j)
            if len(keep) >= 100: break
        order = np.array(keep)
    hit = np.flatnonzero(q["gold"][order]); return int(hit[0]) + 1 if len(hit) else MISS


_rooms = {}
def room_places(job):
    room, p = job
    if room not in _rooms: _rooms[room] = load(room)
    N, qs = _rooms[room]; return [place(q, N, p) for q in qs]


def round_trip(job):
    """Checks the harness: give the right passages every advantage, then rank and score them as usual. The result must equal the maximum."""
    room, p = job; N, qs = load(room); out = []
    for q in qs:
        q = {**q, "tt": q["tt"] * 0, "st": q["st"] * 0, "note": q["note"] * 0, "dfe": np.minimum(q["dfe"], N / 10), "dfs": np.minimum(q["dfs"], N / 10)}
        for k in ("tb", "sb"): q[k] = q[k].copy(); q[k][:, q["gold"]] = 1e6
        out.append(place(q, N, p))
    return out


def change(old, new):
    """Questions won and lost in the first 10."""
    both = [(a, b) for x, y in zip(old, new) for a, b in zip(x, y)]; return sum(a > 10 >= b for a, b in both), sum(b > 10 >= a for a, b in both)


def guard(old, new):
    """Why a change must be refused although the score goes up, or an empty text."""
    if any(share(b, 10) < share(a, 10) - ROOM_DROP for a, b in zip(old, new)): return "room"
    won, lost = change(old, new); return "lost" if lost > won * LOST_PER_WON else ""


def reachable(room):
    """For each question: is a right passage among the 3,000 at all? No order of them can do better than that."""
    z = np.load(DATA / f"{room}.npz"); gold, out, c = z["gold"], [], 0
    for n in z["C"]: out.append(bool(gold[c:c + n].any())); c += n
    return out


def share(places, k): return sum(x <= k for x in places) / len(places)
def mean(rooms, k): return sum(share(x, k) for x in rooms) / len(rooms)       # every room counts the same
def score(rooms): return (mean(rooms, 5) + mean(rooms, 10) + mean(rooms, 20)) / 3
