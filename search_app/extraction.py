"""How well do different tools read the Word and PowerPoint files?  Free, no model.
    python3 search_app/extraction.py [files per room]       picks up where it stopped. Needs python-docx, python-pptx, markitdown and pandoc
The truth is every piece of text stored in the file itself, taken with its place: normal text, tables, headers and footers, tracked changes.
Results go to search_app/extraction.json for the page 'Word and PowerPoint'."""
import collections, html, json, os, random, re, subprocess, sys, tempfile, time, zipfile
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
import xml.etree.ElementTree as ET
import build

HERE = Path(__file__).resolve().parent; ROOT = HERE.parent; TASKS = ROOT / "dealroom_data/harvey-labs/tasks/diligence"; OUT = HERE / "extraction.json"
W, A = build.W, build.A
split = lambda t: re.findall(r"[^\W_]+", t.lower())  # underscores are blanks to fill in, not words


def ours(p): return "\n".join(build.read(Path(p)))
def older(p): import bm25_docs; return "\n".join((bm25_docs.extract_docx_lines if p.endswith(".docx") else bm25_docs.extract_pptx_lines)(Path(p)))
def pandoc(p): return re.sub(r"\A\[Parts of .*\n", "", subprocess.run(["pandoc", p, "-t", "gfm", "--wrap=none"], capture_output=True, text=True, timeout=60, check=True).stdout)  # some installs add a note of their own on top
def markitdown(p):
    global MD
    if "MD" not in globals(): from markitdown import MarkItDown; MD = MarkItDown()
    return MD.convert(p).text_content
def simple(p): import docx; return "\n".join(x.text for x in docx.Document(p).paragraphs)
def library(p):
    if p.endswith(".docx"):
        import docx
        return "\n".join(x.text if hasattr(x, "text") else "\n".join(" | ".join(c.text.replace("\n", " ") for c in r.cells) for r in x.rows) for x in docx.Document(p).iter_inner_content())
    import pptx; out = []
    def walk(shapes):
        for s in shapes:
            if s.shape_type == 6: walk(s.shapes)
            elif getattr(s, "has_table", False) and s.has_table: out.extend(" | ".join(c.text.replace("\n", " ") for c in r.cells) for r in s.table.rows)
            elif s.has_text_frame: out.append(s.text_frame.text)
    for s in pptx.Presentation(p).slides:
        walk(s.shapes)
        if s.has_notes_slide: out.append(s.notes_slide.notes_text_frame.text)
    return "\n".join(out)


TOOLS = {".docx": {"ours": ours, "older": older, "library": library, "simple": simple, "pandoc": pandoc, "markitdown": markitdown}, ".pptx": {"ours": ours, "older": older, "library": library, "markitdown": markitdown}}


def truth(p):
    """What is really in the file: words by place, the rows of tables, and words that were deleted with tracked changes."""
    t = {"text": [], "table": [], "edge": [], "ins": []}; rows, gone, numbered = [], [], 0
    with zipfile.ZipFile(p) as z:
        for n in z.namelist():
            if p.endswith(".docx") and re.fullmatch(r"word/(document|footnotes|endnotes|comments|header\d*|footer\d*)\.xml", n):
                root = ET.fromstring(z.read(n)); edge = "header" in n or "footer" in n
                line = lambda e: "".join((x.text or "") if x.tag == W + "t" else " " for x in e.iter() if x.tag in (W + "t", W + "tab", W + "br")).strip()
                inside = {id(x) for tb in root.iter(W + "tbl") for x in tb.iter(W + "p")}
                for x in root.iter(W + "p"):
                    if line(x): t["edge" if edge else "table" if id(x) in inside else "text"].append(line(x))
                    numbered += not edge and x.find(f"{W}pPr/{W}numPr") is not None
                for r in root.iter(W + "tr"):
                    c = [" ".join(filter(None, map(line, x.iter(W + "p")))) for x in r.findall(W + "tc")]; c = [x for x in c if x]
                    if len(c) > 1: rows.append(c)
                t["ins"] += [line(x) for x in root.iter(W + "ins") if line(x)]; gone += ["".join(d.text or "" for d in x.iter(W + "delText")) for x in root.iter(W + "del")]
            if p.endswith(".pptx") and re.fullmatch(r"ppt/(slides|notesSlides)/\w+\.xml", n):
                root = ET.fromstring(z.read(n)); line = lambda e: "".join(x.text or "" for x in e.iter(A + "t")).strip(); inside = {id(x) for tb in root.iter(A + "tbl") for x in tb.iter(A + "p")}
                for x in root.iter(A + "p"):
                    if line(x): t["table" if id(x) in inside else "text"].append(line(x))
                for r in root.iter(A + "tr"):
                    c = [" ".join(filter(None, map(line, x.iter(A + "p")))) for x in r.findall(A + "tc")]; c = [x for x in c if x]
                    if len(c) > 1: rows.append(c)
    return t, rows, [x for x in gone if x.strip()], numbered


def one(job):
    room, p = job; out = {"room": room, "file": os.path.basename(p), "ext": os.path.splitext(p)[1], "size": os.path.getsize(p), "tools": {}}
    t, rows, gone, numbered = truth(p); want = {k: collections.Counter(w for x in v for w in split(x)) for k, v in t.items()}; body = want["text"] + want["table"]
    out.update(words={k: sum(c.values()) for k, c in want.items()}, rows=len(rows), deleted=len(gone), numbered=numbered, edge_new=sorted(set(want["edge"]) - set(body) - {"page", "of"})[:12], edge="; ".join(dict.fromkeys(t["edge"]))[:200])
    everything = "\n".join(" ".join(split(x)) for k in ("text", "table") for x in t[k]); gone = [x for x in gone if len(split(x)) > 1 and " ".join(split(x)) not in everything]; out["deleted"] = len(gone)
    pairs = collections.Counter(pq for k in ("text", "table") for x in t[k] for pq in zip(split(x), split(x)[1:]))
    for name, f in TOOLS[out["ext"]].items():
        start = time.time()
        try: text = f(p)
        except Exception as e: out["tools"][name] = {"error": f"{type(e).__name__}: {e}"[:200]}; continue
        sec = time.time() - start
        text = re.sub(r"<tr[ >].*?</tr>", lambda m: re.sub(r"\s+", " ", m.group(0)), text, flags=re.S); text = html.unescape(re.sub(r"</?[a-z][a-z0-9]*(?: [^<>\n]*)?/?>", " ", text))  # tables written as HTML: one row is one line
        text = re.sub(r"\\([^\w\s])", r"\1", re.sub(r"<!--.*?-->", " ", text, flags=re.S)); got = collections.Counter(split(text)); lines = [" ".join(split(x)) for x in text.splitlines()]; joined = "\n".join(lines); r = {"seconds": sec}
        spare = got - want["text"]; r["text"] = sum((want["text"] & got).values()); r["table"] = sum((want["table"] & spare).values()); spare = got - body; r["edge"] = sum((want["edge"] & spare).values())
        words = split(text); r["pairs"] = sum((pairs & collections.Counter(zip(words, words[1:]))).values()); r["all_pairs"] = sum(pairs.values())
        r["rows"] = sum(any(all(" ".join(split(c)) in ln for c in row) for ln in lines) for row in rows)
        r["ins"] = sum(" ".join(split(x)) in joined for x in t["ins"]); r["ins_all"] = len(t["ins"]); r["gone"] = sum(" ".join(split(x)) in joined for x in gone); r["extra"] = sum((spare - want["edge"]).values()); out["tools"][name] = r
    return out


def files(n):
    out = []
    for room in sorted(p for p in TASKS.iterdir() if (p / "documents").is_dir()):
        for ext in (".docx", ".pptx"):
            all_ = sorted(str(p) for p in (room / "documents").rglob("*" + ext) if not p.name.startswith("~")); random.Random(11).shuffle(all_); out += [(room.name, p) for p in all_[:n]]
    return out


def main():
    sys.path.insert(0, str(ROOT / "tools")); n = int(sys.argv[1]) if len(sys.argv) > 1 else 60; limit = float(os.environ.get("SECONDS_MAX") or 1e9); t = time.time()
    rows = json.loads(OUT.read_text())["rows"] if OUT.exists() else []; have = {(r["room"], r["file"]) for r in rows}; todo = [j for j in files(n) if (j[0], os.path.basename(j[1])) not in have]
    with ProcessPoolExecutor(4) as pool:
        for a in range(0, len(todo), 80):
            if time.time() - t > limit: break
            rows += pool.map(one, todo[a:a + 80], chunksize=4)
            tmp = OUT.with_suffix(".tmp"); tmp.write_text(json.dumps({"per_room": n, "made": time.strftime("%Y-%m-%d"), "rows": rows})); os.replace(tmp, OUT)
    print(len(rows), "files done,", len(files(n)) - len(rows), "to go,", round(time.time() - t), "s")


def page():
    """What the page needs: per kind of file, how much each tool kept."""
    d = json.loads(OUT.read_text()); rows = d["rows"]; out = {"made": d["made"], "per_room": d["per_room"], "rooms": len({r["room"] for r in rows}), "kinds": {}}
    for ext in (".docx", ".pptx"):
        rs = [r for r in rows if r["ext"] == ext]; all_ = {k: sum(r["words"][k] for r in rs) for k in ("text", "table", "edge", "ins")}; tools = {}
        for name in TOOLS[ext]:
            ok = [r for r in rs if "error" not in r["tools"][name]]; s = lambda k: sum(r["tools"][name][k] for r in ok); body = sum(r["words"]["text"] + r["words"]["table"] for r in ok); share = lambda a, b: a / b if b else None
            tools[name] = {"failed": len(rs) - len(ok), "body": share(s("text") + s("table"), body), "text": share(s("text"), sum(r["words"]["text"] for r in ok)), "table": share(s("table"), sum(r["words"]["table"] for r in ok)), "edge": share(s("edge"), sum(r["words"]["edge"] for r in ok)),
                           "rows": share(s("rows"), sum(r["rows"] for r in ok)), "pairs": share(s("pairs"), s("all_pairs")), "ins": [s("ins"), s("ins_all")], "ms": 1000 * s("seconds") / max(1, len(ok)), "extra": s("extra"), "worst": min((r["tools"][name]["text"] + r["tools"][name]["table"]) / max(1, r["words"]["text"] + r["words"]["table"]) for r in ok)}
        rooms = [{"room": room, "files": len(x), "words": sum(r["words"]["text"] + r["words"]["table"] for r in x), "kept": sum(r["tools"]["ours"]["text"] + r["tools"]["ours"]["table"] for r in x)} for room in sorted({r["room"] for r in rs}) for x in [[r for r in rs if r["room"] == room]]]
        out["kinds"][ext] = {"files": len(rs), "words": all_, "table_rows": sum(r["rows"] for r in rs), "edge_new": sum(bool(set(r["edge_new"]) - {"x", "y", "1", "numpages", "confidential"}) for r in rs), "tools": tools, "rooms": rooms}
    return out


if __name__ == "__main__": main()
