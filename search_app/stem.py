"""A second keyword index that treats 'consent', 'consents' and 'consented' as the same word (Porter stemming).  python3 search_app/stem.py    free, under a minute"""
import shutil, sqlite3, tempfile, time
from pathlib import Path
import search

INDEX = search.INDEX.with_name("media-recap-stem.db")


def build(tell=lambda done, parts: None):
    home = tempfile.TemporaryDirectory(); tmp = Path(home.name) / "stem.db"; src = sqlite3.connect(f"file:{search.INDEX}?mode=ro", uri=True); n = src.execute("select max(id) from passages").fetchone()[0]
    db = sqlite3.connect(tmp); db.executescript("""create virtual table words using fts5(title, body, tokenize="porter unicode61 remove_diacritics 2", content='');""")
    for i in range(0, n, 20000):
        rows = src.execute("select p.id, d.path, p.text from passages p join docs d on d.id=p.doc where p.id>? and p.id<=?", (i, i + 20000)).fetchall()
        db.executemany("insert into words(rowid,title,body) values(?,?,?)", [(p, Path(path).stem.replace("-", " ").replace("_", " ").replace(".", " "), text) for p, path, text in rows]); tell(min(n, i + 20000), n)
    db.commit(); db.close(); shutil.copyfile(tmp, INDEX); home.cleanup()


if __name__ == "__main__":
    t = time.time(); build(lambda d, n: print(f"\r{d:,} of {n:,}", end="", flush=True)); print(f"  {time.time() - t:.0f} s, {INDEX}")
