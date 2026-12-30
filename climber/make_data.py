#!/usr/bin/env python3
"""Makes climber/data/ again: for every question, the numbers of about 3,000 passages that share words with it. Free, no model.
    python3 -m pip install numpy snowballstemmer
    python3 climber/make_data.py                              all ten rooms, about 25 minutes, 3 GB of memory
    python3 climber/make_data.py oil-gas-horizontal-merger    only this one
It builds the search index of a room in a temporary folder with search_app/build.py. The questions come from search_app/rooms/."""
import hashlib, json, re, sqlite3, subprocess, sys, tempfile, time
from collections import Counter, defaultdict
from pathlib import Path
import numpy as np, snowballstemmer

HERE = Path(__file__).resolve().parent; ROOT = HERE.parent; OUT = HERE / "data"; sys.dont_write_bytecode = True; sys.path.insert(0, str(ROOT / "search_app"))
from search import tokens  # noqa: E402  the search app's own way to cut a question into words
ROOMS = ["media-recap", "oil-gas-horizontal-merger", "aerospace-vertical-integration", "restaurant-pe-buyout", "cybersecurity-tuck-in", "sports-media-consolidation",
         "grocery-horizontal-merger", "enterprise-software-diversification", "pharma-pipeline-acquisition", "rail-horizontal-merger"]   # gaming-strategic-acquisition stays out, for a last test
DEV = sorted(ROOMS, key=lambda r: hashlib.sha256(r.encode()).hexdigest())[:5]   # picked by a fixed rule, not by hand
TYPES = re.compile(r"(?:\|\s*|:\s*)(?:text|number|integer|date|currency|formula|string|boolean|percentage)\s*(?=[|:]|$)", re.I)   # "| text: number |": a passage that describes columns
CAPS = re.compile(r"[A-Z][\w’'&-]*(?:,?\s+(?:(?:of|and|for|the|to|in|&)\s+)?[A-Z][\w’'&-]*){2,}"); WORD = re.compile(r"[^\W_]+"); stemmer = snowballstemmer.stemmer("english"); known = {}


def stem(w):
    if w not in known: known[w] = stemmer.stemWord(w)
    return known[w]


def short_words(question, have):
    """UK, EU, IP, 75: the search app drops words of two letters. Only capitals and numbers come back, not "of" or "to"."""
    return [w.lower() for w in dict.fromkeys(re.findall(r"[A-Za-z0-9]+", question)) if len(w) == 2 and (w.isupper() or w.isdigit()) and w.lower() not in have]


def long_names(con, questions):
    """MFH -> marchetti family holdings. The names whose first letters spell a short form of a question, taken from the room itself."""
    shorts = {w for q in questions for w in re.findall(r"\b[A-Z]{3,6}\b", q)}; found = defaultdict(Counter)
    for text, in con.execute("select text from passages"):
        for run in CAPS.findall(text):
            words = [w for w in re.findall(r"[\w’'&-]+", run) if w[0].isupper()]; first = "".join(w[0] for w in words)
            for s in shorts:
                at = first.find(s)
                if at >= 0 and not any(w.isupper() for w in words[at:at + len(s)]):
                    m = re.search(r"\W+(?:(?:of|and|for|the|to|in)\W+)?".join(map(re.escape, words[at:at + len(s)])), run)
                    if m: found[s.lower()][" ".join(WORD.findall(m[0].lower()))] += 1
    return {s: [name for name, n in c.most_common(2) if n >= 3 and n >= c.most_common(1)[0][1] / 3] for s, c in found.items()}


def make(room, db):
    t0 = time.time(); D = json.loads((ROOT / f"search_app/rooms/{room}.json").read_text()); Q = D["questions"]; B = [tokens(q["question"]) for q in Q]; T = [t + short_words(q["question"], t) for t, q in zip(B, Q)]
    exact, stems, pairs = {w for t in T for w in t}, {stem(w) for t in T for w in t}, {(stem(a), stem(b)) for t in B for a, b in zip(t, t[1:])}
    con = sqlite3.connect(f"file:{db}?mode=ro", uri=True); n = con.execute("select max(id) from passages").fetchone()[0] + 1; N = con.execute("select count(*) from passages").fetchone()[0]
    if N != D["passages"]: sys.exit(f"{room}: the index has {N} passages, but the questions were made with {D['passages']}.")
    title = {d: WORD.findall(re.sub(r"[-_.]", " ", Path(p).stem).lower()) for d, p in con.execute("select id, path from docs")}
    names = long_names(con, [q["question"] for q in Q]); phrases = {f" {p} ": s for s, ps in names.items() for p in ps}; print(f"  {len(phrases)} long names, such as", dict(list(names.items())[:3]), flush=True)
    opening = {d: {stem(w) for w in WORD.findall(t.lower())} & stems for d, t in con.execute("select doc, text from passages where id in (select min(id) from passages group by doc)")}
    note = np.zeros(n, np.uint8); length, name_length, doc = (np.zeros(n, np.int32) for _ in range(3)); full = defaultdict(dict); body, head, sbody, shead, near = (defaultdict(dict) for _ in range(5))

    def add(m, k, pid): m[k][pid] = m[k].get(pid, 0) + 1
    for pid, d, text in con.execute("select id, doc, text from passages"):
        words = WORD.findall(text.lower()); length[pid], name_length[pid], doc[pid], last = len(words), len(title[d]), d, None
        note[pid] = len(TYPES.findall(text)) >= 3; line = " " + " ".join(words) + " "
        for p, s in phrases.items():
            if p in line: full[s][pid] = full[s].get(pid, 0) + line.count(p)
        for w in words:
            if w in exact: add(body, w, pid)
            s = stem(w)
            if s in stems:
                add(sbody, s, pid)
                if last and (last, s) in pairs: add(near, (last, s), pid)
                last = s
            elif len(w) > 3: last = None
        for w in title[d]:
            if w in exact: add(head, w, pid)
            if stem(w) in stems: add(shead, stem(w), pid)
    total = length + name_length; ln = total / (total.sum() / N); a = defaultdict(list)

    def row(m, k):
        v = np.zeros(n, np.float32); hits = m.get(k)
        if hits: v[np.fromiter(hits, int)] = np.fromiter(hits.values(), float)
        return v
    for q, base, t in zip(Q, B, T):
        tb, tt = np.stack([row(body, w) for w in t]), np.stack([row(head, w) for w in t]); sb, st = np.stack([row(sbody, stem(w)) for w in t]), np.stack([row(shead, stem(w)) for w in t])
        bg = sum((np.minimum(1, row(near, (stem(x), stem(y)))) for x, y in zip(base, base[1:])), np.zeros(n, np.float32))
        dfe = np.array([len({*body.get(w, ()), *head.get(w, ())}) for w in t], float); dfs = np.array([len({*sbody.get(stem(w), ()), *shead.get(stem(w), ())}) for w in t], float); keep = set()
        ab = np.stack([row(full, w) for w in t]); ld = np.stack([np.array([stem(w) in opening.get(d, ()) for d in range(max(opening) + 1)], np.float32)[doc] for w in t]); m = len(base); is_short = np.arange(len(t)) >= m
        for f, df, b in ((tb[:m] + 2 * tt[:m], dfe[:m], .75), (sb[:m] + 2 * st[:m], dfs[:m], .75), (sb[:m] + 2 * st[:m], dfs[:m], .2), (tb[:m] + 2 * tt[:m], dfe[:m], .2), (sb[:m], dfs[:m], .75), (sb + 2 * st + ab, dfs, .75), (sb + 2 * st + ab + ld, dfs, .4)):   # the first 1,200 of seven searches
            rare = np.maximum(1e-6, np.log((N - df + .5) / (df + .5)))[:, None]; s = (rare * f * 2.2 / (f + 1.2 * (1 - b + b * ln))).sum(0); top = np.argpartition(-s, 1200)[:1200]; keep |= set(top[s[top] > 0].tolist())
        k = np.array(sorted(keep)); a["T"].append(len(t)); a["C"].append(len(k)); a["dfe"].append(dfe); a["dfs"].append(dfs)
        for name, m in (("tb", tb), ("tt", tt), ("sb", sb), ("st", st), ("ab", ab), ("ld", ld)): a[name].append(np.minimum(m[:, k], 255).astype(np.uint8).ravel())
        a["short"].append(is_short); a["note"].append(note[k]); a["bg"].append(bg[k].astype(np.uint8)); a["ln"].append(ln[k].astype(np.float32)); a["doc"].append(doc[k]); a["pid"].append(k.astype(np.int32)); a["gold"].append(np.isin(k, q["passages"]))
    OUT.mkdir(exist_ok=True); np.savez_compressed(OUT / f"{room}.npz", N=N, **{k: np.array(v) if k in "TC" else np.concatenate(v) for k, v in a.items()})
    (OUT / f"{room}.json").write_text(json.dumps({**{k: D[k] for k in ("room", "files", "passages", "points")}, "group": "dev" if room in DEV else "test", "questions": [{"id": q["id"], "q": q["question"], "a": q["answer"], "right": len(q["passages"])} for q in Q]}, ensure_ascii=False), encoding="utf-8")
    print(f"{room}: {len(Q)} questions, {time.time() - t0:.0f} s", flush=True)


if __name__ == "__main__":
    for room in sys.argv[1:] or ROOMS:
        if room not in ROOMS: sys.exit(f"Unknown room: {room}. Rooms: {', '.join(ROOMS)}")
        ready = ROOT / f"dealroom_data/search_demo/{room}.db"
        if ready.exists(): make(room, ready); continue
        with tempfile.TemporaryDirectory() as tmp:
            subprocess.run([sys.executable, str(ROOT / "search_app/build.py"), str(ROOT / f"dealroom_data/harvey-labs/tasks/diligence/{room}/documents"), f"{tmp}/index.db"], check=True); make(room, Path(tmp) / "index.db")
