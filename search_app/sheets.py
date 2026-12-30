"""The page 'Excel search': the user's 5 Excel tools (tools/xlsx_tools.py), one at a time. Free, no model."""
import json, os, threading, time
from pathlib import Path
import build, excel, lab, search

LOCK = threading.Lock(); RUN = threading.Lock(); HELD = {}


def books():
    return {"books": [{"name": p.name, "folder": str(p.parent.relative_to(build.ROOM))} for p in sorted(build.ROOM.rglob("*.xlsx"), key=lambda p: p.name) if not p.name.startswith((".", "~"))]}


def index():
    with LOCK:  # built once per server start, in memory
        if "index" not in HELD:
            t = time.time(); tools = excel.load_tools(); read = tools.parse_workbook; plain = read.__closure__ and next((c.cell_contents for c in read.__closure__ if callable(c.cell_contents)), None)
            if plain: tools.parse_workbook = plain  # don't keep 893 parsed workbooks in memory
            HELD["index"] = excel.SheetIndex(tools, [p for p in build.ROOM.rglob("*.xlsx") if not p.name.startswith((".", "~"))]); HELD["seconds"] = round(time.time() - t, 1)
        return HELD["index"]


def find(text, qid, k=10):
    room = search.Room(); q = lab.BY_ID.get(qid); right = set()
    if q:
        for path, names in excel.sheets_of(room, lab.truth(q, lab.labels())).values(): right |= {(os.path.basename(path), n) for n in names}
    idx = index(); words = list(dict.fromkeys(idx.t._tokenize(text))); hits = idx.search(text, 200) if words else []
    at = next((n for n, h in enumerate(hits, 1) if (h["workbook_name"], h["sheet"]) in right), None); names = {b for b, _ in right}; book = next((n for n, h in enumerate(hits, 1) if h["workbook_name"] in names), None)
    out = [{"place": n, "book": h["workbook_name"], "folder": str(Path(h["workbook"]).parent.relative_to(build.ROOM)), "sheet": h["sheet"], "score": round(h["score"], 1), "rows": h["rows"], "found": h["matching_rows"][:3], "right": (h["workbook_name"], h["sheet"]) in right, "right_book": h["workbook_name"] in names} for n, h in enumerate(hits[:k], 1)]
    return {"sheets": len(idx.docs), "words": [{"word": w, "sheets": len(idx.post.get(w, []))} for w in words], "hits": out, "place": at, "book_place": book, "in_excel": bool(right), "known": bool(q)}


def tool(body):
    name, args = body.get("tool"), body.get("args")
    if name not in excel.ToolBox.NAMES or not isinstance(args, dict): return 400, {"error": "That tool isn't known."}
    with RUN:
        if "box" not in HELD: HELD["box"] = excel.ToolBox(next(p for p in (excel.HERE.parent / "tools/xlsx_tools.py", excel.HERE / "tools_copy/xlsx_tools.py") if p.exists()), build.ROOM)
        t = time.time(); ok, out = HELD["box"].run(name, args)
    return (200, {"ms": round(1000 * (time.time() - t)), "out": json.loads(out)}) if ok else (400, {"error": out[:3000]})


def queries():
    """The SQL queries of number_sql.py, for the number questions."""
    f = Path(__file__).resolve().parent / "number_sql.json"; d = json.loads(f.read_text()) if f.exists() else {}
    return {"rows": [{"id": i, "title": lab.BY_ID[i]["question"], "full": lab.ASKED[i]["full"], "known": lab.BY_ID[i]["answer"], **x} for i, x in d.items() if i in lab.BY_ID]}
