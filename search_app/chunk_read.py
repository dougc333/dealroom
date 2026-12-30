"""Reads every file once and keeps the lines, each with its section heading (Word) or sheet name and column headings (Excel). For chunks.py. Free."""
import pickle, re, sys, time, zipfile
from pathlib import Path
import xml.etree.ElementTree as ET
import build as B


def docx(z):
    """The same lines as build.docx, plus the headings above each line."""
    out, names, big = [], [n for n in z.namelist() if re.fullmatch(r"word/(document|footnotes|endnotes|comments)\.xml", n)], {}
    if "word/styles.xml" in z.namelist():
        for s in ET.fromstring(z.read("word/styles.xml")).iter(B.W + "style"):
            n = s.find(B.W + "name"); m = re.fullmatch(r"(?i)heading (\d)", n.get(B.W + "val", "")) if n is not None else None
            if m: big[s.get(B.W + "styleId")] = int(m[1])
    for n in sorted(names):
        path = {}
        def walk(node):
            for c in node:
                if c.tag == B.W + "p":
                    t = B.words(c, B.W + "t", (B.W + "tab", B.W + "br")); st = c.find(f"{B.W}pPr/{B.W}pStyle"); lv = big.get(st.get(B.W + "val")) if st is not None else None
                    if t and lv is None and len(t) < 90 and re.match(r"(Section|Article|Schedule|Exhibit|Annex|Appendix|Part)\s+[\dIVXA-Z]|\d+(\.\d+)*\.?\s+[A-Z]", t) and not t.endswith((".", ";", ",")): lv = 7
                    if t and lv:
                        for k in [k for k in path if k >= lv]: del path[k]
                        path[lv] = t[:120]
                    out.append((t, " > ".join(path[k] for k in sorted(path))[-240:], bool(lv)))
                elif c.tag == B.W + "tr": out.append((" | ".join(B.words(t, B.W + "t", (B.W + "p", B.W + "tab", B.W + "br")) for t in c.iter(B.W + "tc")), " > ".join(path[k] for k in sorted(path))[-240:], False))
                else: walk(c)
        walk(ET.fromstring(z.read(n)))
    return [x for x in out if x[0]]


def read(path):
    if path.suffix.lower() == ".docx":
        with zipfile.ZipFile(path) as z: return docx(z)
    out, sheet = [], ""
    for t in B.read(path):
        new = path.suffix.lower() == ".xlsx" and bool(re.fullmatch(r"\[Sheet .*\]", t))
        if new: sheet = t[1:-1]
        out.append((t, sheet, new))
    return out


if __name__ == "__main__":
    root = B.ROOM; files = sorted(str(p) for p in root.rglob("*") if p.is_file() and not p.name.startswith(".")); dest = Path(sys.argv[1]); t0 = time.time(); got = pickle.loads(dest.read_bytes()) if dest.exists() else {}
    for f in files:
        n = str(Path(f).relative_to(root))
        if n in got: continue
        if time.time() - t0 > 150: break
        try: got[n] = read(Path(f))
        except Exception as e: got[n] = []; print(n, e)
    dest.write_bytes(pickle.dumps(got)); print(len(got), "of", len(files), round(time.time() - t0))
