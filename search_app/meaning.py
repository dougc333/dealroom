"""The semantic index: one row of numbers per passage, made by an embedding model on Fireworks. Built once, from the page or with
    python3 search_app/meaning.py [model] [cap in USD]
It can stop and go on later: finished parts are kept in search_app/meaning/. Needs numpy."""
import json, re, sqlite3, sys, threading, time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import guide, search

HERE = Path(__file__).resolve().parent; DIMS, PART, SHOT = 512, 2048, 64
LOADED = {}; LOCK = threading.Lock()


def folder(model): return HERE / "meaning" / re.sub(r"\W+", "-", model.split("/")[-1])
def total(): return sqlite3.connect(f"file:{search.INDEX}?mode=ro", uri=True).execute("select max(id) from passages").fetchone()[0]


def state(model):
    n = total(); parts = -(-n // PART); done = len(list(folder(model).glob("*.npy")))
    chars = 184e6 + 60 * n; return {"model": model, "parts": parts, "done": done, "ready": done == parts, "cost": round(chars / 3.2 * guide.EMBED[model] / 1e6 * (1 - done / parts), 2)}


def prefix(model, kind):  # what each model expects in front of a text
    if "nomic" in model: return "search_query: " if kind == "query" else "search_document: "
    return "Instruct: Given a question about a merger data room, retrieve passages that answer it\nQuery: " if kind == "query" else ""


def build(model, ai, tell=lambda done, parts: None):
    import numpy as np
    n = total(); out = folder(model); out.mkdir(parents=True, exist_ok=True); parts = -(-n // PART); left = [i for i in range(parts) if not (out / f"{i:04d}.npy").exists()]
    db = sqlite3.connect(f"file:{search.INDEX}?mode=ro", uri=True); done = parts - len(left); tell(done, parts)
    with ThreadPoolExecutor(8) as pool:
        for i in left:
            rows = db.execute("select p.id, d.path, p.text from passages p join docs d on d.id=p.doc where p.id>? and p.id<=? order by p.id", (i * PART, (i + 1) * PART)).fetchall()
            texts = [prefix(model, "document") + Path(path).stem.replace("-", " ") + "\n" + text[:4000] for _, path, text in rows]
            shots = [texts[j:j + SHOT] for j in range(0, len(texts), SHOT)]
            got = [v for s in pool.map(lambda s: ai.embed(model, s, DIMS, keep=False), shots) for v in s]
            if len(got) != len(rows): raise guide.Failed("Fireworks returned fewer rows than passages.")
            m = np.asarray(got, "float32")[:, :DIMS]; m /= np.maximum(np.linalg.norm(m, axis=1, keepdims=True), 1e-9)
            tmp = out / f"{i:04d}.tmp"; f = open(tmp, "wb"); np.save(f, m.astype("float16")); f.close(); tmp.replace(out / f"{i:04d}.npy"); done += 1; tell(done, parts)


def find(model, ai, question, k):
    """Passage numbers, closest in meaning first."""
    import numpy as np
    with LOCK:
        if model not in LOADED:
            if not state(model)["ready"]: raise guide.Failed("The semantic index for this model isn't finished yet.")
            LOADED.clear(); LOADED[model] = np.concatenate([np.load(f) for f in sorted(folder(model).glob("*.npy"))]).astype("float32")
    q = np.asarray(ai.embed(model, [prefix(model, "query") + question], DIMS)[0], "float32")[:DIMS]; q /= max(float(np.linalg.norm(q)), 1e-9)
    s = LOADED[model] @ q; top = np.argpartition(-s, k)[:k]; return [int(i) + 1 for i in top[np.argsort(-s[top])]]


if __name__ == "__main__":
    m = sys.argv[1] if len(sys.argv) > 1 else next(iter(guide.EMBED)); ai = guide.Fireworks(float(sys.argv[2]) if len(sys.argv) > 2 else 1.0); t = time.time()
    if m not in guide.EMBED: sys.exit("Choose one of: " + ", ".join(guide.EMBED))
    print(json.dumps(state(m))); build(m, ai, lambda d, p: print(f"\r{d} of {p} parts, ${ai.spent:.3f}, {time.time() - t:.0f} s", end="", flush=True)); print()
