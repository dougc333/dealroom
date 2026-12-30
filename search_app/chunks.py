"""Different ways to cut the files into passages, compared with BM25.   python3 search_app/chunks.py <lines.pkl> [name ...]     free, no model
Bigger passages contain more text, so every way gets the same amount to read: 12,000 characters (as much as the first 10 passages now) and 120,000 (the first 100)."""
import json, pickle, re, sqlite3, sys, time
from pathlib import Path
import asked, lab, search

OUT = Path(__file__).resolve().parent / "chunks.json"; NEAR, FAR = 12000, 120000
WAYS = {  # size, overlap, new passage at a heading or sheet, context in the index, neighbors given to the model
    "now": (1200, 0, False, False, 0), "small": (600, 0, False, False, 0), "large": (2400, 0, False, False, 0), "overlap": (1200, 300, False, False, 0), "sections": (1200, 0, True, False, 0),
    "context": (1200, 0, False, True, 0), "sections_context": (1200, 0, True, True, 0), "small_context": (600, 0, False, True, 0), "large_context": (2400, 0, False, True, 0), "overlap_context": (1200, 300, False, True, 0),
    "neighbors": (600, 0, False, False, 1), "neighbors_context": (600, 0, False, True, 1)}


def cut(lines, size, overlap, sections):
    """Passages as (first character, one after the last, context). With size 1200 and nothing else it is exactly build.passages."""
    units, at = [], 0
    for t, ctx, new in lines:
        a, rest, first = at, t, True
        while len(rest) > size * 1.5:
            c = rest.rfind(" ", 0, size); c = c if c > 0 else size; units.append((a, a + c, ctx, new and first, True)); tail = rest[c:]; a += c + len(tail) - len(tail.lstrip()); rest = tail.strip(); first = False
        units.append((a, a + len(rest), ctx, new and first, False)); at += len(t) + 1
    out, cur = [], []
    def close():
        if cur: out.append((cur[0][0], cur[-1][1], cur[0][2] or cur[-1][2]))
    for u in units:
        if u[4]: close(); cur = []; out.append((u[0], u[1], u[2])); continue
        if cur and (cur[-1][1] - cur[0][0] + u[1] - u[0] > size or (sections and u[3] and cur[-1][1] - cur[0][0] > 200)):
            close(); keep = []
            if overlap and not (sections and u[3]):
                for v in reversed(cur):
                    if u[0] - v[0] > overlap: break
                    keep.insert(0, v)
            cur = keep
        cur.append(u)
    close(); return out


def main():
    data = pickle.loads(Path(sys.argv[1]).read_bytes()); names = sys.argv[2:] or list(WAYS); room = search.Room(); marks = lab.labels(); res = json.loads(OUT.read_text()) if OUT.exists() else {}
    files = [(d, p) for d, p in room.db.execute("select id, path from docs order by id")]; full = {d: "\n".join(x[0] for x in data[p]) for d, p in files}; info = {p: (d, n) for p, d, n in room.db.execute("select id, doc, part from passages")}
    base = {d: cut(data[p], 1200, 0, False) for d, p in files}; count = {}
    for d, n in info.values(): count[d] = count.get(d, 0) + 1
    odd = {d for d, _ in files if len(base[d]) != count.get(d, 0)}
    keys = {}
    for q in lab.QUESTIONS:
        i = q["id"]; must = lab.ASKED.get(i, {}).get("must") or []; ks = []
        for p in lab.truth(q, marks):
            d, n = info[p]
            if d in odd: continue
            a, b, _ = base[d][n]; ks.append((d, a, b, bool(must) and asked.right(must, full[d][a:b])))
        keys[i] = (must, ks)
    print("files whose passages differ from the index:", len(odd), "| questions without a key:", sum(not k for _, k in keys.values()))

    def right(i, d, a, b):
        must, ks = keys[i]
        for kd, ka, kb, holds in ks:
            if kd == d and min(b, kb) - max(a, ka) >= .5 * min(b - a, kb - ka) and (not holds or asked.right(must, full[d][a:b])): return True
        return False

    for name in names:
        size, over, sect, ctx, near = WAYS[name]; t0 = time.time(); db = sqlite3.connect(":memory:"); db.execute("create virtual table w using fts5(title, body, ctx, tokenize='unicode61 remove_diacritics 2', content='')"); spans = []
        for d, p in files:
            title = re.sub(r"[-_/.]", " ", Path(p).stem); own = cut(data[p], size, over, sect)
            for n, (a, b, c) in enumerate(own):
                spans.append((d, a, b, n, len(own), c)); db.execute("insert into w(rowid,title,body,ctx) values(?,?,?,?)", (len(spans), title, full[d][a:b], c if ctx else ""))
        r = {"passages": len(spans), "size": round(sum(s[2] - s[1] for s in spans) / len(spans))}
        for kind, ask in (("title", lambda q: q["question"]), ("full", lambda q: lab.ASKED.get(q["id"], {}).get("full") or q["question"])):
            got = {}
            for q in lab.QUESTIONS:
                i = q["id"]; read = 0; place = None; seen = set(); docs = {k[0] for k in keys[i][1]}; must = keys[i][0]; loose = None
                for (x,) in db.execute("select rowid from w where w match ? order by bm25(w, 2.0, 1.0, 1.0) limit 700", (" OR ".join(f'"{w}"' for w in search.tokens(ask(q))),)):
                    if x in seen: continue
                    d, a, b, n, m, c = spans[x - 1]
                    if near:
                        l, h = x - min(near, n), x + min(near, m - 1 - n); seen.update(range(l, h + 1)); a, b = spans[l - 1][1], spans[h - 1][2]
                    read += b - a + (len(c) + 1 if ctx else 0)
                    if read > FAR: break
                    if place is None and right(i, d, a, b): place = read
                    if loose is None and must and d in docs and asked.right(must, full[d][a:b]): loose = read
                    if place is not None and (loose is not None or not must): break
                got[i] = (place, loose)
            r[kind] = got; z = lambda j, lim: sum(bool(v[j] and v[j] <= lim) for v in got.values()); print(f"{name:18}{kind:6} passages {len(spans):7}  first 12k {z(0, NEAR)}  first 120k {z(0, FAR)} | with the figure, same file: {z(1, NEAR)} {z(1, FAR)}", flush=True)
        res[name] = r; OUT.write_text(json.dumps(res)); db.close(); print("  ", round(time.time() - t0), "s", flush=True)


if __name__ == "__main__": main()
