"""Turn a data room into one small search index.  Standard Python only, no model, no installs.
    python3 build.py [documents folder] [index file]
Every file is cut into passages of about 1,200 characters. Search later returns passages, so nothing ever has to read whole files."""
import email, email.policy, html, re, sqlite3, sys, time, zipfile
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
import xml.etree.ElementTree as ET

HERE = Path(__file__).resolve().parent
ROOM = HERE.parent / "dealroom_data/harvey-labs/tasks/diligence/media-recap/documents"
SIZE = 1200
W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
A = "{http://schemas.openxmlformats.org/drawingml/2006/main}"
S = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"
R = "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}"


def words(p, tag, breaks=()):
    return "".join((e.text or "") if e.tag == tag else " " for e in p.iter() if e.tag == tag or e.tag in breaks).strip()


def docx(z):
    out = []
    names = [n for n in z.namelist() if re.fullmatch(r"word/(document|footnotes|endnotes|comments)\.xml", n)]
    for n in sorted(names):
        def walk(node):
            for c in node:
                if c.tag == W + "p": out.append(words(c, W + "t", (W + "tab", W + "br")))
                elif c.tag == W + "tr": out.append(" | ".join(words(t, W + "t", (W + "p", W + "tab", W + "br")) for t in c.iter(W + "tc")))
                else: walk(c)
        walk(ET.fromstring(z.read(n)))
    return [x for x in out if x]


def pptx(z):
    names = sorted((n for n in z.namelist() if re.fullmatch(r"ppt/(slides|notesSlides)/\w+\.xml", n)), key=lambda n: (int(re.findall(r"\d+", n)[-1]), n))
    return [t for n in names for p in ET.fromstring(z.read(n)).iter(A + "p") if (t := words(p, A + "t"))]


def xlsx(z):
    """Each row as 'heading: value' pairs, so that a row still makes sense by itself."""
    names = z.namelist(); shared = []
    if "xl/sharedStrings.xml" in names:
        shared = ["".join(t.text or "" for t in si.iter(S + "t")) for si in ET.fromstring(z.read("xl/sharedStrings.xml")).iter(S + "si")]
    rel = {r.get("Id"): r.get("Target") for r in ET.fromstring(z.read("xl/_rels/workbook.xml.rels"))}
    out = []
    for sh in ET.fromstring(z.read("xl/workbook.xml")).iter(S + "sheet"):
        path = rel.get(sh.get(R + "id"), ""); path = path.lstrip("/") if path.startswith("/") else "xl/" + path
        if path not in names: continue
        out.append(f"[Sheet {sh.get('name')}]"); head = {}
        for row in ET.fromstring(z.read(path)).iter(S + "row"):
            cells = {}
            for c in row.iter(S + "c"):
                v = c.find(S + "v"); t = c.get("t")
                x = "".join(e.text or "" for e in c.iter(S + "t")) if t == "inlineStr" else (v.text if v is not None else "") or ""
                if t == "s" and x: x = shared[int(x)]
                if x.strip(): cells[re.sub(r"\d", "", c.get("r", ""))] = x.strip()
            if not cells: continue
            text = [k for k, x in cells.items() if not re.fullmatch(r"-?[\d.,E+-]+", x)]
            if len(cells) >= 3 and len(text) == len(cells) and all(len(x) < 60 for x in cells.values()) and (not head or len(cells) >= len(head)) and not any(re.search(r"\d{3}", x) for x in cells.values()):
                head = cells; out.append(" | ".join(cells.values())); continue
            out.append(" | ".join(f"{head[k]}: {x}" if k in head else x for k, x in cells.items()))
    return out


def eml(raw):
    m = email.message_from_bytes(raw, policy=email.policy.default)
    out = [f"{h}: {m[h]}" for h in ("From", "To", "Cc", "Date", "Subject") if m[h]]
    body = m.get_body(("plain", "html"))
    if body:
        t = body.get_content()
        if body.get_content_type() == "text/html": t = html.unescape(re.sub(r"<[^>]+>", " ", t))
        out += [x.strip() for x in t.splitlines() if x.strip()]
    return out + [f"Attachment: {a.get_filename()}" for a in m.iter_attachments() if a.get_filename()]


def read(path):
    ext = path.suffix.lower()
    if ext in (".docx", ".pptx", ".xlsx"):
        with zipfile.ZipFile(path) as z: return {".docx": docx, ".pptx": pptx, ".xlsx": xlsx}[ext](z)
    raw = path.read_bytes()
    return eml(raw) if ext == ".eml" else [x.strip() for x in raw.decode("utf-8", "replace").splitlines() if x.strip()]


def passages(job):
    path, root = job; name = str(Path(path).relative_to(root))
    try: lines = read(Path(path))
    except Exception as e: return name, [], f"{type(e).__name__}: {e}"
    out, cur = [], ""
    for line in lines:
        while len(line) > SIZE * 1.5:  # a very long paragraph: cut at a space
            cut = line.rfind(" ", 0, SIZE); cut = cut if cut > 0 else SIZE
            if cur: out.append(cur); cur = ""
            out.append(line[:cut]); line = line[cut:].strip()
        if cur and len(cur) + len(line) > SIZE: out.append(cur); cur = ""
        cur = f"{cur}\n{line}" if cur else line
    if cur: out.append(cur)
    return name, out, ""


def main():
    root = Path(sys.argv[1] if len(sys.argv) > 1 else ROOM).resolve(); dest = Path(sys.argv[2] if len(sys.argv) > 2 else HERE.parent / "dealroom_data/search_demo/media-recap.db")
    files = sorted(str(p) for p in root.rglob("*") if p.is_file() and not p.name.startswith(".")); t = time.time()
    if not files: sys.exit(f"No files in {root}")
    dest.parent.mkdir(parents=True, exist_ok=True); db = sqlite3.connect(dest)
    db.executescript("""drop table if exists docs; drop table if exists passages; drop table if exists words;
        create table docs(id integer primary key, path text, error text);
        create table passages(id integer primary key, doc int, part int, text text);
        create virtual table words using fts5(title, body, tokenize="unicode61 remove_diacritics 2", content='');""")
    bad = 0
    with ProcessPoolExecutor() as pool:
        for i, (name, parts, err) in enumerate(pool.map(passages, [(f, str(root)) for f in files], chunksize=8), 1):
            bad += bool(err); db.execute("insert into docs values(?,?,?)", (i, name, err)); title = re.sub(r"[-_/.]", " ", Path(name).stem)
            for n, text in enumerate(parts):
                rid = db.execute("insert into passages(doc,part,text) values(?,?,?)", (i, n, text)).lastrowid
                db.execute("insert into words(rowid,title,body) values(?,?,?)", (rid, title, text))
    db.execute("create index by_doc on passages(doc,part)"); db.commit()
    n, c = db.execute("select count(*), sum(length(text)) from passages").fetchone()
    print(f"{len(files):,} files, {n:,} passages, {c / 1e6:.0f} million characters, {bad} unreadable, {time.time() - t:.0f} s, index {dest.stat().st_size / 1e6:.0f} MB")


if __name__ == "__main__": main()
