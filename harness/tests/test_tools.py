"""A check of the tools on the full media-recap index, without Claude and without cost. The unit tests are in tests/test_harness.py.   python3 harness/tests/test_tools.py"""
import json, sys, time
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from harness import room


def main():
    c = room.db(); book = next(i for i, p in c.execute("select id, path from docs where path like '%.xlsx'")); doc, part, text, path = c.execute("select p.doc, p.part, p.text, d.path from passages p join docs d on d.id=p.doc where d.path like '%.docx' and length(p.text) > 600 limit 1").fetchone(); long = " ".join(text.split()[15:40])

    def t(name, good, **a):
        s = time.time(); ok, got = room.call(name, a); print("ok " if ok == good else "BAD", name, json.dumps(a)[:70], f"{time.time() - s:.2f}s", room.as_text(got)[:110].replace("\n", " ")); assert ok == good; return got
    m = t("room_map", True); assert m["files"] == c.execute("select count(*) from docs").fetchone()[0]
    t("folder_files", True, folder="11.0 Tax"); t("folder_files", False, folder="99 Nothing")
    assert all(x["folder"].startswith("12.0") for x in t("search", True, query="landlord consent change of control", folder="12.0")["found"])
    assert t("find_exact", True, pattern=long[20:80])["passages"] >= 1; assert t("find_exact", True, pattern="zzqq nothing")["passages"] == 0
    t("read", True, file=doc, part=part); t("read", True, file=path); t("read", False, file="../../task.json"); t("read", False, file="/etc/passwd"); t("read", False, file=doc, other=1)
    t("list_sheets", True, file=book); t("query_sql", True, file=book, sql="select 1 as one"); t("query_sql", False, file=book, sql="attach database '/etc/passwd' as x"); t("formula_audit", True, file=book); t("list_sheets", False, file=doc); t("word_tables", True, file=doc)
    assert room.prove("fact", doc, long, None)["file"] == doc
    for bad in (dict(kind="fact", file=doc, quote="These words are certainly not in this file at all", phrases=None), dict(kind="fact", file=doc, quote="the", phrases=None), dict(kind="missing", file=doc, quote=long, phrases=[])):
        try: room.prove(**bad); raise SystemExit("BAD: this proof should have been refused")
        except room.Bad as e: print("ok  refused:", str(e)[:80])
    assert "run_analysis" not in room.TOOLS; print("All fine.")


if __name__ == "__main__": main()
