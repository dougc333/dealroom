"""One SQL query for every question that asks for a number and has its answer in Excel.   python3 search_app/number_sql.py     free, no model
Worked backwards: it looks for the known number in the right sheets, picks the row that fits the question best, and writes the query that reads this cell.
A query is kept only if it returns the known number when it runs."""
import json, re, sys, time
from pathlib import Path
import asked, build, excel, lab, search

SKIP = {"C-195", "C-196", "C-124", "C-303", "C-236",  # they ask for an address, a clause or a date, not for a number
        "C-279", "C-389", "C-157"}  # read by hand on December 27, 2026: the number is only there by chance
OUT = Path(__file__).resolve().parent / "number_sql.json"
ASK = re.compile(r"(how (much|many|large|deep)|by how (much|many)|at what|above what|what (percentage|share|is the (amount|annual|value))|within how many|for how many)", re.I)


def number(a): return bool(a["must"]) and bool(ASK.match(a["full"]) or all(any(re.search(r"\d", x) for x in s) for s in a["must"])) and not re.search(r"(on what date|by what date|until what date|when did|last day|from what date|what date)", a["full"], re.I)


def forms(v):
    if isinstance(v, bool) or v is None: return []
    if isinstance(v, (int, float)): a = abs(v); return [f"{a:,.10g}" if a < 1e6 and a != int(a) else f"{a:,.0f}", f"{a:.10g}", *([f"{100 * a:.10g}%", f"{100 * a:.1f}%"] if 0 < a <= 1 else [])]
    return [str(v)]


def lit(v): return str(v) if isinstance(v, (int, float)) else "'" + str(v).replace("'", "''") + "'"
def ident(c): return c if re.fullmatch(r"[a-z_][a-z0-9_]*", c) and c not in ("order", "group", "table", "index", "values", "from", "to", "limit", "check", "references", "default") else f'"{c}"'


def one(tools, room, q, a, marks):
    want = [w for w in search.tokens(a["full"] + " " + q["question"])]; best = []
    books = {}
    for path, names in excel.sheets_of(room, lab.truth(q, marks)).values(): books.setdefault(path, set()).update(names)
    for path, names in books.items():
        file = str(build.ROOM / path); parsed = tools.parse_workbook(file); info = {s["name"]: s for s in tools.list_sheets(file)["sheets"]}
        for s in parsed:
            if s.name not in names: continue
            hr = s.detect_header_row(); head = s.headers(hr); table = info[s.name]["sql_table"]
            for r in range(hr + 1, s.maxr + 1):
                row = {c: s.get(r, c) for c in range(1, s.maxc + 1)}; cells = [c for c, v in row.items() if any(asked.right(a["must"], f) for f in forms(v))]
                if not cells: continue
                text = " ".join([path, s.name, *(f"{head.get(c, '')} {v}" for c, v in row.items() if v is not None)]).lower(); fit = sum(room.weight(w) for w in want if w in text)
                for c in cells:
                    v = row[c]; num = isinstance(v, (int, float)); keys = [(k, x) for k, x in row.items() if k != c and isinstance(x, str) and 1 < len(x) < 110 and not any(asked.right(a["must"], f) for f in forms(x))]
                    for k, x in keys[:6]:
                        same = sum(s.get(n, k) == x for n in range(hr + 1, s.maxr + 1)); best.append((fit + 2 * num + .4 * sum(w in x.lower() for w in want) - .6 * (same - 1) - .1 * k, same, path, s.name, table, r, c, k, x))
    for score, same, path, name, table, r, c, k, x in sorted(best, key=lambda t: -t[0])[:40]:
        cols = tools.query_sql(str(build.ROOM / path), f'SELECT * FROM "{table}" LIMIT 1')["columns"]; sql = f"SELECT {ident(cols[c])}\nFROM {ident(table)}\nWHERE {ident(cols[k])} = {lit(x)}"
        try: got = tools.query_sql(str(build.ROOM / path), sql)["rows"]
        except Exception: continue
        vals = [v for g in got for v in g.values()]
        if vals and len(vals) <= 3 and all(any(asked.right(a["must"], f) for f in forms(v)) for v in vals): return {"book": path.split("/")[-1], "sheet": name, "row": r, "sql": sql, "result": vals[0], "number": isinstance(vals[0], (int, float))}
    return None


if __name__ == "__main__":
    tools = excel.load_tools(); room = search.Room(); room.start("", 10 ** 9); marks = lab.labels(); out = json.loads(OUT.read_text()) if OUT.exists() else {}; t0 = time.time()
    for q in lab.QUESTIONS:
        i = q["id"]; a = lab.ASKED.get(i)
        if i in out or i in SKIP or not a or not number(a): continue
        if time.time() - t0 > float(sys.argv[1] if len(sys.argv) > 1 else 1e9): break
        xl = bool(excel.sheets_of(room, lab.truth(q, marks))); out[i] = {"excel": xl, "query": one(tools, room, q, a, marks) if xl else None}
    OUT.write_text(json.dumps(out)); print(len(out), "number questions,", sum(o["excel"] for o in out.values()), "in Excel,", sum(bool(o["query"]) for o in out.values()), "queries that work", round(time.time() - t0), "s")
