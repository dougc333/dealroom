"""The tools Claude gets for the data room. All of them only read, are free, and see nothing outside the room.
The one that writes is save_finding, and it only keeps a finding whose proof is really in the file."""
import json, re, shutil, sqlite3, subprocess, sys, threading, zipfile
from collections import Counter
from pathlib import Path
from xml.etree import ElementTree

HERE = Path(__file__).resolve().parent
sys.path += [str(HERE.parent / "search_app"), str(HERE.parent)]
from tools import file_numbers  # noqa: E402
import build, search, sheets  # noqa: E402  the search app's own index and Excel tools

TEXT = HERE / "runs/cache/room.txt"; LOCK = threading.Lock()
W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"


class Bad(Exception):
    """A mistake Claude can correct. The text goes back to Claude."""


def db(): return sqlite3.connect(f"file:{search.INDEX}?mode=ro", uri=True)
def norm(t): return " ".join(x.replace(",", "") for x in re.findall(r"\d[\d,]*(?:\.\d+)?|[^\W\d_]+", str(t).lower())) + " "  # words and numbers; $1.5M and $15M stay different
def number(v, low, high, start):
    try: return max(low, min(high, int(start if v in (None, "") else v)))
    except (TypeError, ValueError): raise Bad("That must be a whole number.")
def words(v, what="words"):
    v = " ".join(str(v or "").split())
    if not v: raise Bad(f"'{what}' is empty.")
    return v[:400]


NUMBERS = {}
def numbers():
    """The file numbers, the same as in dealroom_harness and its manifest."""
    key = (str(search.INDEX), search.INDEX.stat().st_mtime_ns)
    if key not in NUMBERS: NUMBERS.clear(); NUMBERS[key] = file_numbers.FileNumbers(p for p, in db().execute("select path from docs"))
    return NUMBERS[key]
def no(path): return numbers().number(path)


def the_file(c, f):
    """A file by its number, its path or its name. Returns its id in the index and its path."""
    try: f = numbers().name(f)
    except FileNotFoundError as e: raise Bad(str(e))
    got = c.execute("select id, path from docs where path=?", (f,)).fetchall() or [r for r in c.execute("select id, path from docs") if r[1].split("/")[-1].lower() == f.split("/")[-1].lower()]
    if not got: raise Bad("There is no such file. Use the file number from a search result.")
    if len(got) > 1: raise Bad("Several files have that name. Use one of these numbers: " + ", ".join(f"{no(r[1])} ({r[1].rsplit('/', 1)[0]})" for r in got))
    return got[0]


def inside(path, folder): return not folder or path.lower().startswith(str(folder).strip().strip("/").lower())


def room_map():
    """The folders of the room, with the number of files."""
    with_kind = {}
    for p, in db().execute("select path from docs"):
        a = p.split("/"); with_kind.setdefault(a[0], {}).setdefault(a[1] if len(a) > 2 else "(files here)", Counter())[p.rsplit(".", 1)[-1].lower()] += 1
    key = lambda x: [int(n) if n.isdigit() else 0 for n in x.split(" ")[0].split(".")]
    return {"files": sum(sum(c.values()) for f in with_kind.values() for c in f.values()), "folders": [{"folder": a, "inside": {b: dict(c) for b, c in sorted(s.items(), key=lambda x: key(x[0]))}} for a, s in sorted(with_kind.items(), key=lambda x: key(x[0]))]}


def folder_files(folder, start=1):
    rows = [(i, p) for i, p in db().execute("select id, path from docs order by path") if inside(p, words(folder, "folder"))]
    if not rows: raise Bad("There is no such folder. Copy the name from room_map.")
    n = number(start, 1, len(rows), 1)
    return {"files": len(rows), "from": n, "list": [{"file": no(p), "name": p.split("/")[-1], "folder": p.rsplit("/", 1)[0]} for i, p in rows[n - 1:n + 79]]}


def search_text(query, folder="", k=8):
    ws = search.tokens(words(query, "query")); k = number(k, 1, 15, 8); c = db()
    if not ws: raise Bad("Use words of at least 3 letters. For short codes, use find_exact.")
    q = " OR ".join(f'"{w}"' for w in ws); out = []
    hits = c.execute("select rowid from words where words match ? order by bm25(words, 2.0, 1.0) limit ?", (q, 1500 if folder else k)).fetchall()
    for r, in hits:
        doc, part, text, path = c.execute("select p.doc, p.part, p.text, d.path from passages p join docs d on d.id=p.doc where p.id=?", (r,)).fetchone()
        if inside(path, folder): out.append({"file": no(path), "name": path.split("/")[-1], "folder": path.rsplit("/", 1)[0], "part": part, "text": text})
        if len(out) >= k: break
    return {"words_used": ws, "found": out}


def all_text():
    """One line per passage, for rg. Written once."""
    with LOCK:
        if not TEXT.exists() or TEXT.stat().st_mtime < search.INDEX.stat().st_mtime:
            TEXT.parent.mkdir(parents=True, exist_ok=True); new = TEXT.with_suffix(".new")
            with new.open("w", encoding="utf-8") as f:
                for doc, part, text in db().execute("select doc, part, text from passages order by id"): f.write(f"{doc}:{part}\t{' '.join(text.split())}\n")
            new.replace(TEXT)
    return TEXT


def rg_lines(pattern, regex):
    """The lines with the pattern. rg if it's installed; otherwise the same for exact text, in Python."""
    f = all_text(); rg = shutil.which("rg")
    if not rg:
        if regex: raise Bad("rg isn't installed on this computer, so only exact text works. Set regex to false.")
        low = pattern.lower(); return [l.rstrip("\n") for l in f.open(encoding="utf-8") if low in l.split("\t", 1)[-1].lower()]
    # the line number columns are skipped by asking for a tab somewhere before the match; exact text can't hit them by accident because it is checked again
    r = subprocess.run([rg, "--no-config", "-i", "-N", "--no-filename", *([] if regex else ["-F"]), "-e", pattern, "--", str(f)], capture_output=True, text=True, timeout=30, stdin=subprocess.DEVNULL)
    if r.returncode > 1: raise Bad("rg can't read that pattern: " + r.stderr.strip()[:300])
    return [l for l in r.stdout.splitlines() if regex or pattern.lower() in l.split("\t", 1)[-1].lower()]


def find_exact(pattern, regex=False, folder="", limit=15):
    pattern = words(pattern, "pattern"); limit = number(limit, 1, 40, 15); regex = regex in (True, "true"); c = db(); paths = dict(c.execute("select id, path from docs")); out, files, total = [], set(), 0
    if len(pattern) < 2: raise Bad("Use at least 2 characters.")
    try: lines = rg_lines(pattern, regex)
    except subprocess.TimeoutExpired: raise Bad("That pattern takes too long. Use a simpler one.")
    for line in lines:
        where, text = line.split("\t", 1); doc, part = map(int, where.split(":"))
        if not inside(paths[doc], folder): continue
        total += 1; files.add(doc)
        if len(out) < limit:
            at = 0 if regex else max(0, text.lower().find(pattern.lower())); out.append({"file": no(paths[doc]), "name": paths[doc].split("/")[-1], "part": part, "text": text[max(0, at - 160):at + 340] if not regex else text[:500]})
    return {"passages": total, "files": len(files), "found": out}


def read(file, part=0, before=1, after=2):
    c = db(); doc, path = the_file(c, file); last = c.execute("select max(part) from passages where doc=?", (doc,)).fetchone()[0]
    if last is None: raise Bad("No text could be read from this file.")
    p = number(part, 0, last, 0); a, b = max(0, p - number(before, 0, 5, 1)), min(last, p + number(after, 0, 5, 2))
    return {"file": no(path), "name": path.split("/")[-1], "folder": path.rsplit("/", 1)[0], "parts": f"{a} to {b} of {last}", "text": "\n".join(t for t, in c.execute("select text from passages where doc=? and part between ? and ? order by part", (doc, a, b)))}


def on_disk(path):
    f = (build.ROOM / path).resolve()
    if build.ROOM.resolve() not in f.parents or not f.is_file(): raise Bad("That file isn't on this computer.")
    return f


def word_tables(file, table=None, start_row=1):
    """The tables of a Word file, each row with its headings."""
    doc, path = the_file(db(), file)
    if not path.lower().endswith(".docx"): raise Bad("This tool is for .docx files.")
    root = ElementTree.fromstring(zipfile.ZipFile(on_disk(path)).read("word/document.xml")); found = []
    say = lambda x: " ".join("".join(t.text or "" for t in x.iter(W + "t")).split())
    for t in root.iter(W + "tbl"):
        rows = [[say(c) for c in r.findall(W + "tc")] for r in t.findall(W + "tr")]
        if rows: found.append(rows)
    if table in (None, ""): return {"file": no(path), "tables": [{"table": n, "rows": len(r) - 1, "headings": r[0], "first_row": r[1] if len(r) > 1 else []} for n, r in enumerate(found, 1)][:40]}
    if not found: raise Bad("This file has no tables.")
    rows = found[number(table, 1, len(found), 1) - 1]; a = number(start_row, 1, max(1, len(rows) - 1), 1); name = lambda i: (rows[0][i] if i < len(rows[0]) else "") or f"column {i + 1}"
    return {"file": no(path), "headings": rows[0], "total_rows": len(rows) - 1, "rows": [{"row": n, **{name(i): v for i, v in enumerate(r)}} for n, r in list(enumerate(rows))[a:a + 40]]}


def search_sheets(query, folder="", k=6):
    from tools.xlsx_tools import search_sheets as find  # uses the index stored in indexes/<room>/sheets.sqlite
    root = build.ROOM.resolve(); out = []
    for h in find(words(query, "query"), number(k, 1, 12, 6), str(root), keep=(lambda path: inside(path, folder)) if folder else None)["hits"]:
        path = Path(h["workbook"]).relative_to(root).as_posix()
        out.append({"file": no(path), "name": h["workbook_name"], "folder": path.rsplit("/", 1)[0], "sheet": h["sheet"], "rows": h["rows"], "matching_rows": h["matching_rows"][:3]})
    return {"found": out}


def excel_tool(name, file, **args):
    doc, path = the_file(db(), file)
    if not path.lower().endswith(".xlsx"): raise Bad("This tool is for .xlsx files.")
    if db().execute("select count(*) from docs where path like ?", ("%/" + path.split("/")[-1],)).fetchone()[0] > 1: raise Bad("Two workbooks have this name, so this tool can't tell them apart. Use read instead.")
    code, got = sheets.tool({"tool": name, "args": {"workbook": path.split("/")[-1], **args}})
    if code != 200: raise Bad(got["error"])
    return {"file": no(path), **got["out"]}


def list_sheets(file): return excel_tool("list_sheets", file)
def read_range(file, sheet, start_row=1, end_row=40):
    a = number(start_row, 1, 10**6, 1); return excel_tool("read_range", file, sheet=str(sheet), start_row=a, end_row=min(number(end_row, 1, 10**6, 40), a + 59))
def query_sql(file, sql): return excel_tool("query_sql", file, sql=str(sql), max_rows=60)
def formula_audit(file): return excel_tool("formula_audit", file)


def prove(kind, file, quote, phrases, folder=""):
    """Checks the proof of a finding, without a model. Returns what was checked, or raises Bad with what to do."""
    c = db(); doc, path = the_file(c, file); q = norm(quote)
    if len(q) < 12: raise Bad("The quote is too short. Copy at least a few words from the file.")
    if len(str(quote)) > 1200: raise Bad("The quote is too long. Copy only the sentence or the row that proves it.")
    parts = c.execute("select part, text from passages where doc=? order by part", (doc,)).fetchall()
    whole, starts = " ", []
    for p, t in parts: starts.append((len(whole) - 1, p)); whole += norm(t).lstrip()
    at = whole.find(" " + q)
    if at < 0: raise Bad("NOT SAVED: this quote isn't in that file. Copy the words exactly from a result of read or search, without '...' and without changing anything. For a cell in Excel, use read on the file to see how the row is written.")
    out = {"file": no(path), "name": path.split("/")[-1], "path": path, "part": [p for s, p in starts if s <= at][-1], "looked_for": []}
    if kind == "missing":
        phrases = [words(p) for p in phrases][:8] if isinstance(phrases, list) else []
        if not phrases: raise Bad("NOT SAVED: for something that is missing, give 'phrases': the exact words that would be in the room if it did exist.")
        for p in phrases: r = find_exact(p, folder=folder, limit=5); out["looked_for"].append({"phrase": p, "passages": r["passages"], "files": [{"file": x["file"], "name": x["name"]} for x in r["found"]][:3]})
    return out


F = {"type": ["integer", "string"], "description": "File number from a result"}; S = {"type": "string"}; N = {"type": "integer"}; FOLDER = {"type": "string", "description": "Only in this folder, for example '11.0 Tax'. Optional."}
def tool(run, about, props=None, need=()): return {"run": run, "about": about, "schema": {"type": "object", "properties": props or {}, "required": list(need), "additionalProperties": False}}

TOOLS = {
    "room_map": tool(room_map, "All folders of the data room, with the number and type of files."),
    "folder_files": tool(folder_files, "The files in one folder, 80 at a time.", {"folder": S, "start": N}, ["folder"]),
    "search": tool(search_text, "BM25 word search over all text: Word, Excel, PowerPoint, email. It only finds the words you give, so also try other words for the same thing: write abbreviations out, use the contract's own terms.", {"query": S, "folder": FOLDER, "k": N}, ["query"]),
    "find_exact": tool(find_exact, "Exact text search (rg) over all text, with a count. Best for codes, section numbers, names, amounts, and to check that something is NOT in the room.", {"pattern": S, "regex": {"type": "boolean"}, "folder": FOLDER, "limit": N}, ["pattern"]),
    "read": tool(read, "Read a file from a part number on, with the parts around it. Use it after a search: the answer is often just before or after the passage that was found.", {"file": F, "part": N, "before": N, "after": N}, ["file"]),
    "word_tables": tool(word_tables, "The tables of a Word file, with headings. Without 'table', lists them.", {"file": F, "table": N, "start_row": N}, ["file"]),
    "search_sheets": tool(search_sheets, "Finds the right Excel sheet. The sheet name and the column headings count most. Use this first for amounts and counts.", {"query": S, "folder": FOLDER, "k": N}, ["query"]),
    "list_sheets": tool(list_sheets, "The sheets of a workbook, with column headings and the table names for SQL.", {"file": F}, ["file"]),
    "read_range": tool(read_range, "Cells of a sheet, with formulas. At most 60 rows.", {"file": F, "sheet": S, "start_row": N, "end_row": N}, ["file", "sheet"]),
    "query_sql": tool(query_sql, "Read-only SQL on one workbook. Every sheet is a table. Use it for sums, averages and filters instead of adding up yourself.", {"file": F, "sql": S}, ["file", "sql"]),
    "formula_audit": tool(formula_audit, "Finds totals that don't add up, error cells and warning notes in a workbook.", {"file": F}, ["file"]),
}
SAVE = {"about": "Save one finding with its proof. The quote is checked by code: if it isn't word for word in the file, nothing is saved.", "schema": {"type": "object", "additionalProperties": False, "required": ["kind", "claim", "importance", "file", "quote"], "properties": {
    "kind": {"type": "string", "enum": ["fact", "missing"], "description": "'missing' = something that should be in the room but isn't, such as a consent"}, "claim": {"type": "string", "description": "What you found and why it matters to a buyer, in 1 to 3 plain sentences, with names, dates and amounts"},
    "importance": {"type": "string", "enum": ["high", "medium", "low"]}, "file": F, "quote": {"type": "string", "description": "Copied exactly from the file. For 'missing': the text that shows it should exist"},
    "phrases": {"type": "array", "items": S, "description": "Only for 'missing': exact words that would be in the room if it did exist. The code searches for them again."}, "folder": FOLDER}}}


def call(name, args):
    """Runs one tool. Returns (worked, result)."""
    t = TOOLS.get(name)
    if not t: return False, "There is no such tool."
    if not isinstance(args, dict): return False, "The arguments must be an object."
    extra = set(args) - set(t["schema"]["properties"]); lack = [k for k in t["schema"]["required"] if args.get(k) in (None, "")]
    if extra or lack: return False, ("Unknown: " + ", ".join(sorted(extra)) + ". " if extra else "") + ("Missing: " + ", ".join(lack) + "." if lack else "")
    try: return True, t["run"](**args)
    except Bad as e: return False, str(e)
    except Exception as e: return False, f"{type(e).__name__}: {str(e)[:300]}"


def as_text(x, limit=24000):
    s = x if isinstance(x, str) else json.dumps(x, ensure_ascii=False, default=str)
    return s if len(s) <= limit else s[:limit] + "\n[cut here: ask for less]"
