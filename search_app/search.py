"""Beam search and MCTS over a data room, next to two simpler methods.  Standard Python only.
    python3 search.py "Junior Jam put liability"          all four methods, 30 passages each, rules only

All methods play by the same rules:
  LOOK UP  the index returns passage numbers for some words. Free: nothing is read.
  OPEN     read one passage (about 300 tokens). This is what costs money, so every method gets the same number.
A PATH is a chain of opened passages. The next passage is looked up with the question plus a rare name, date or figure
in the passage just read, one clue per branch; that is how a contract leads to the amendment, and the amendment to the schedule."""
import argparse, json, math, random, re, sqlite3
from dataclasses import dataclass, field
from pathlib import Path

HERE = Path(__file__).resolve().parent
INDEX = HERE.parent / "dealroom_data/search_demo/media-recap.db"
COMMON = set("the and for with from that this are was not any all has have its under per into over between within upon such each other than which been will may shall text date number long currency name type".split())
CLUE = re.compile(r"\$?\d[\d,]*\.?\d*(?:\s?(?:million|billion))?|(?:Section|Schedule|Exhibit|Article)\s\d[\w.()]*|[A-Z][\w&'-]+(?:\s(?:of\s)?[A-Z][\w&'-]+){0,3}")


class Room:
    """The index, plus a record of what was opened."""

    def __init__(self, path=INDEX):
        self.db = sqlite3.connect(f"file:{path}?mode=ro", uri=True); self.guide = None; self.stopped = lambda: False
        self.size = self.db.execute("select count(*) from passages").fetchone()[0]
        self.freq, self.found, self.pages, self.clue = {}, {}, {}, {}

    def start(self, question, budget):
        self.question, self.budget, self.opened, self.why = question, budget, [], {}  # why: which clue led from one passage to the next
        self.parts = {}  # how each score was made up, to show on the page
        self.qwords = {w: self.weight(w) for w in tokens(question)}; self.seen = set()

    def count(self, phrase):
        q = " ".join(re.findall(r"\w+", phrase))
        if q not in self.freq: self.freq[q] = self.db.execute("select count(*) from (select 1 from words where words match ? limit 3000)", (f'"{q}"',)).fetchone()[0] if q else 0
        return self.freq[q]

    def weight(self, w): return math.log(self.size / (self.count(w) + 1))

    def look_up(self, phrases, k):
        q = " OR ".join('"' + " ".join(re.findall(r"\w+", p)) + '"' for p in phrases if re.search(r"\w", p))
        if (q, k) not in self.found:
            self.found[q, k] = [r[0] for r in self.db.execute("select rowid from words where words match ? order by bm25(words, 2.0, 1.0) limit ?", (q, k))] if q else []
        return self.found[q, k]

    def follow(self, clue, k=6):
        """passages with this clue AND some of the question's words, best first"""
        q = '"' + " ".join(re.findall(r"\w+", clue)) + '" AND (' + " OR ".join(f'"{w}"' for w in self.qwords) + ")"
        if (q, k) not in self.found:
            self.found[q, k] = [r[0] for r in self.db.execute("select rowid from words where words match ? order by bm25(words, 2.0, 1.0) limit ?", (q, k))]
        return self.found[q, k]

    def first(self, n):
        """The best starting points for the question."""
        return self.guide.first(self, n) if self.guide else self.look_up(list(self.qwords), n)

    @property
    def left(self): return self.budget - len(self.opened)

    def open(self, pid):
        """Costs 1, but a passage is only paid for once."""
        if pid not in self.seen:
            if self.left <= 0 or self.stopped(): raise StopIteration
            self.seen.add(pid); self.opened.append(pid)
        if pid not in self.pages: self.pages[pid] = self.db.execute("select d.path, p.text, p.doc from passages p join docs d on d.id=p.doc where p.id=?", (pid,)).fetchone()
        return self.pages[pid]

    def clues(self, pid, n=6):
        """The rare names, dates and figures of an opened passage: what to look up next."""
        if pid not in self.clue:
            text = self.open(pid)[1]; c = {m.strip(" .,") for m in CLUE.findall(text)}
            c = [x for x in c if len(x) > 3 and x.lower() not in COMMON]
            c = sorted(c, key=lambda x: (-len(x), x))[:40]; n_ = {x: self.count(x) for x in c}
            self.clue[pid] = sorted((x for x in c if 2 <= n_[x] <= 400), key=lambda x: (n_[x], x))
        return self.clue[pid][:n]


def tokens(s): return [w for w in dict.fromkeys(re.findall(r"[a-z0-9]+", s.lower())) if len(w) > 2 and w not in COMMON]


def next_passages(room, path, k):
    """Where a path can go next. Each branch follows ONE clue from the last passage (a name, a section, a date, a figure) to the
    passage in another place that has that clue and most of the question's words."""
    if not path: return room.first(k)
    lists = room.guide.follow(room, path[-1]) if room.guide else [(c, room.follow(c)) for c in room.clues(path[-1], 10)]; out = []
    for rank in range(3):
        for clue, hits in lists:
            if rank < len(hits) and hits[rank] not in path and hits[rank] not in out: out.append(hits[rank]); room.why.setdefault(f"{path[-1]}>{hits[rank]}", clue)
            if len(out) >= k: return out
    return out


def score(room, path):
    return room.guide.score(room, path) if room.guide else rule(room, path)


def rule(room, path):
    """How promising is a path? A rule, not the answer key: does its last passage match the question, add something new,
    and link back to the earlier ones? When a model guides the search (guide.py), its rating is used."""
    pid = path[-1]; name, text, doc = room.open(pid); low = (name + " " + text).lower().replace("-", " ")
    match = sum(w for t, w in room.qwords.items() if t[:7] in low) / (sum(room.qwords.values()) or 1)
    at = room.parts.setdefault("/".join(map(str, path)), {})
    if len(path) == 1: at.update(match=round(match, 3)); return match
    before = [room.open(p) for p in path[:-1]]
    new_file = doc not in {b[2] for b in before}
    links = sum(any(c in b[1] for b in before) for c in room.clues(pid, 12))
    mine = set(tokens(text)); copy = max(len(mine & (o := set(tokens(b[1])))) / (len(mine | o) or 1) for b in before)
    at.update(match=round(match, 3), new=int(new_file), links=min(1, links / 2), copy=int(copy > .6))
    return max(0.0, .6 * match + .2 * new_file + .2 * min(1, links / 2) - (.5 if copy > .6 else 0))


# ---------------------------------------------------------------- the four methods

def bm25(room, log):
    """Ask once, read the best matches from the top down."""
    for p in room.look_up(list(room.qwords), room.budget): room.open(p); log.append({"open": p})


def beam(room, log, width=4, branch=3, depth=4):
    """Keep the best `width` paths. Each round, extend every one by `branch` passages, score them all, and drop the rest for good.
    When the paths reach `depth`, start again from the next best starting points until the budget is gone."""
    offset = 0
    while room.left > 0:
        start = room.first(offset + width * branch)[offset:]; offset += width * branch
        if not start: return
        paths = [[p] for p in start]
        for level in range(depth):
            scored = []
            if room.guide: room.guide.warm(room, [p[-1] for p in paths])
            for path in paths:
                try: room.open(path[-1])
                except StopIteration: log.append({"level": level, "tried": [[round(s, 3), p] for s, p in scored], "kept": None}); raise
                scored.append((score(room, path), path))
            kept, files = [], {}
            for s, path in sorted(scored, key=lambda x: -x[0]):  # at most two kept paths may end in the same file
                f = room.open(path[-1])[2]
                if len(kept) < width and files.get(f, 0) < 2: kept.append((s, path)); files[f] = files.get(f, 0) + 1
            log.append({"level": level, "tried": [[round(s, 3), p] for s, p in scored], "kept": [p for _, p in kept]})
            if level + 1 < depth: paths = unique([path + [n] for _, path in kept for n in next_passages(room, path, branch)])


def greedy(room, log, branch=3, depth=4):
    """Beam search that keeps only one path."""
    beam(room, log, width=1, branch=branch, depth=depth)


def unique(paths): return list({p[-1]: p for p in reversed(paths)}.values())[::-1]


@dataclass
class Node:
    path: list
    parent: "Node" = None
    children: list = field(default_factory=list)
    untried: list = None
    visits: int = 0
    total: float = 0.0


def mcts(room, log, explore=.3, branch=4, depth=5, playout=1, seed=0):
    """A tree of paths. Repeat until the budget is gone:
    1 SELECT  walk down from the top, at each step taking the child with the best (average result + bonus for being visited rarely)
    2 EXPAND  add one new passage there
    3 PLAY    go on for `playout` quick random steps to see where it leads
    4 UPDATE  add the result to every node above, so later walks prefer good branches but can still come back to others"""
    rng = random.Random(seed); root = Node([]); idle = 0
    while room.left > 0 and idle < 200:
        node = root; before = len(room.opened)
        while True:
            if node.untried is None:
                node.untried = next_passages(room, node.path, branch) if len(node.path) < depth else []
            limit = 3 + int(1.5 * math.sqrt(node.visits)) if node is root else branch  # the top may keep adding starting points
            if node is root and not node.untried and len(node.children) < limit:
                have = {c.path[-1] for c in node.children}
                node.untried = [p for p in room.first(len(have) + 8) if p not in have]
            if node.untried and len(node.children) < limit: break
            if not node.children: break
            node = max(node.children, key=lambda c: c.total / c.visits + explore * math.sqrt(math.log(node.visits + 1) / c.visits))
        if node.untried: child = Node(node.path + [node.untried.pop(0)], node); node.children.append(child); node = child
        value = score(room, node.path) if node.path else 0
        path = list(node.path); values = [value]
        for _ in range(playout):
            options = next_passages(room, path, 3) if len(path) < depth else []
            if not options: break
            path.append(rng.choice(options)); values.append(score(room, path))
        result = .7 * values[0] + .3 * (sum(values[1:]) / len(values[1:]) if len(values) > 1 else values[0])
        log.append({"path": node.path, "played": path[len(node.path):], "value": round(values[0], 3), "look": [round(v, 3) for v in values[1:]], "result": round(result, 3)})
        while node: node.visits += 1; node.total += result; node = node.parent
        idle = idle + 1 if len(room.opened) == before else 0


METHODS = {"bm25": bm25, "greedy": greedy, "beam": beam, "mcts": mcts}


def run(room, method, question, budget, **settings):
    room.start(question, budget); log = []
    try: METHODS[method](room, log, **settings)
    except StopIteration: pass  # budget used up
    return list(room.opened), log


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("question"); ap.add_argument("--method", choices=list(METHODS)); ap.add_argument("--budget", type=int, default=30); ap.add_argument("--index", default=INDEX); ap.add_argument("--trace")
    a = ap.parse_args(); room = Room(a.index); trace = {}
    for m in [a.method] if a.method else METHODS:
        opened, log = run(room, m, a.question, a.budget); trace[m] = {"opened": opened, "log": log}
        files = list(dict.fromkeys(room.pages[p][0] for p in opened))
        print(f"\n{m}: opened {len(opened)} passages in {len(files)} files")
        for f in files[:8]: print("   ", f.split("/")[-1])
        if len(files) > 8: print(f"    and {len(files) - 8} more")
    if a.trace: Path(a.trace).write_text(json.dumps({"question": a.question, "runs": trace, "passages": {str(p): room.pages[p][:2] for t in trace.values() for p in t["opened"]}}))


if __name__ == "__main__": main()
