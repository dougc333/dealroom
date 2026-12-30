"""GRADING ONLY. Finds which passages hold the facts of the answer key.  python3 evidence.py [task.json] [index]
search.py never reads the answer key or the output of this file (evidence.json) while it searches.

A passage holds a fact when it has the fact's figure, date or code (if the fact has one) and most of the fact's words, rare words counting more.
Facts where no passage does (sums the files don't state, legal conclusions, missing documents) are left out. Matched by rule, not by a lawyer."""
import json, math, random, re, sqlite3, sys
from collections import defaultdict
from pathlib import Path

HERE = Path(__file__).resolve().parent
STOP = set("""a an the that this and or of for to in on at by with from as is are was were be been has have had not no its it which under including states state memo identifies concludes pass
if than per any all total totaled amount fiscal year million billion thousand approximately least before after would will does do did list lists listed section schedule agreement meridian meridian's company
inc llc ltd plc corp group between within through each their there into over only must requires require required provides providing permits documents document executed written""".split())
MONTHS = "January February March April May June July August September October November December".split()


def money(x):
    """1.234 million -> the ways a file may write it"""
    s = f"{x:,.0f}"; out = {s, s.replace(",", "")}
    for unit, names in ((1e9, ("billion", "bn", "B")), (1e6, ("million", "mm", "M", "m"))):
        v = x / unit
        if v >= .1:
            for d in range(4):
                if abs(round(v, d) - v) < 1e-9:
                    out |= {f"{v:.{d}f} {n}" for n in names} | {f"{v:.{d}f}{n}" for n in names}
    if x >= 1e6 and x % 1e3 == 0: out.add(f"{x / 1e3:,.0f}")
    return out


def keys(text):
    """the distinctive things in a fact: each is a set of spellings"""
    out = []; t = text
    for m in re.finditer(r"\$?(\d[\d,]*(?:\.\d+)?)\s*(billion|million)?", t):
        raw, unit = m.group(1).rstrip(","), m.group(2); v = float(raw.replace(",", ""))
        after = t[m.end():m.end() + 9]
        if unit: out.append(money(v * (1e9 if unit == "billion" else 1e6)))
        elif after.startswith("%"): out.append({raw + "%", raw + " %", f"{v / 100:g}", raw + " percent"} if v < 100 and "." in raw else {raw + "%", raw + " percent"})
        elif "," in raw: out.append({raw, raw.replace(",", "")} | (money(v) if v >= 1e5 else set()))
    for m in re.finditer(rf"({'|'.join(MONTHS)}) (\d{{1,2}}), (\d{{4}})", t):
        mo = MONTHS.index(m.group(1)) + 1; out.append({m.group(0), f"{m.group(3)}-{mo:02d}-{int(m.group(2)):02d}"})
    for m in re.finditer(r"\b\d{4}-\d{2}-\d{2}\b", t): out.append({m.group(0)})
    for m in re.finditer(r"\b[A-Z]{2,}[-A-Z]*-\d[\w-]*\b", t): out.append({m.group(0)})
    return out


def main():
    task = Path(sys.argv[1]) if len(sys.argv) > 1 else HERE.parent / "dealroom_data/harvey-labs/tasks/diligence/media-recap/task.json"
    db = sqlite3.connect(sys.argv[2] if len(sys.argv) > 2 else HERE.parent / "dealroom_data/search_demo/media-recap.db")
    N = db.execute("select count(*) from passages").fetchone()[0]; df = {}
    issues = defaultdict(list); findable = 0; bank = []; crit = json.loads(task.read_text())["criteria"]
    for c in crit:
        m = re.match(r"(C\d+)\s+(.*)", c["title"]); body = re.sub(r"^PASS if the memo (states|identifies|concludes|recommends|flags|notes)\w* ?(that|the)?", "", c["match_criteria"])
        content = [w for w in dict.fromkeys(re.findall(r"[A-Za-z][A-Za-z'&-]{2,}", m.group(2) + " " + body)) if w.lower() not in STOP and w not in MONTHS]
        ks = keys(body); hits = {}
        terms = {w.lower() for x in content for w in re.findall(r"\w+", x) if len(w) > 2}
        terms |= {x for x in re.findall(r"\d+\.\d+|\d{2,}", body) if not any(x in sp for k in ks for sp in k)}
        for t in terms:
            if t not in df:
                q = '"' + " ".join(re.findall(r"\w+", t)) + '"'; df[t] = db.execute("select count(*) from words where words match ?", (q,)).fetchone()[0]
        weight = {t: math.log(N / (df[t] + 1)) for t in terms if df[t]}
        if not weight: continue
        total = sum(weight.values()); rare = sorted(weight, key=lambda t: -weight[t])[:7]
        pool = {}
        for q in {" OR ".join('"' + " ".join(re.findall(r"\w+", t)) + '"' for t in rare)} | {'"' + " ".join(re.findall(r"\w+", sp)) + '"' for k in ks for sp in k if re.search(r"\d", sp)}:
            pool.update(db.execute("select p.id, d.path||' '||p.text from words w join passages p on p.id=w.rowid join docs d on d.id=p.doc where words match ? order by bm25(words) limit 400", (q,)))
        for rid, text in pool.items():
            low = re.sub(r"[-_/]", " ", text.lower()); cover = sum(w for t, w in weight.items() if t in low) / total
            keyed = any(re.search(rf"(?<![\d.,]){re.escape(x)}(?![\d]|[.,]\d)", text) for k in ks for x in k)
            if cover >= (.45 if ks else .62) and (keyed or not ks): hits[rid] = cover
        if hits:  # the clearest ones
            top = max(hits.values()); hits = {r for r, v in hits.items() if v >= top - .15}
        if hits and len(hits) <= 60:
            findable += 1; issues[m.group(1)].append({"id": c["id"], "title": m.group(2), "figure": bool(ks), "passages": sorted(hits)})
            bank.append({"id": c["id"], "issue": m.group(1), "question": m.group(2), "answer": body.strip(), "keys": [sorted(k) for k in ks], "passages": sorted(hits)})
    doc = dict(db.execute("select id,doc from passages")); out = []
    first = {}
    for c in crit:
        m = re.match(r"(C\d+)\s+(.*)", c["title"]); first.setdefault(m.group(1), m.group(2))
    for k, facts in issues.items():
        if len(facts) < 2 or set.intersection(*(set(f["passages"]) for f in facts)): continue  # one passage answers it all: no search needed
        docs = [{doc[p] for p in f["passages"]} for f in facts]
        out.append({"issue": k, "question": first[k], "files": 1 if set.intersection(*docs) else 2, "facts": facts})
    # questions.json: every findable fact as one question with its known answer, for compare.html. Shuffled once, so the first 25 or 75 are a fair sample.
    random.Random(7).shuffle(bank)
    for q in bank: q["half"] = "practice" if int(q["issue"][1:]) % 2 else "held-out"
    (HERE / "questions.json").write_text(json.dumps(bank))
    (HERE / "evidence.json").write_text(json.dumps(out))
    print(f"{len(crit)} graded points; {findable} have a fact that can be found in the files; {len(out)} issues need two or more passages ({sum(len(o['facts']) for o in out)} facts), {sum(o['files'] == 2 for o in out)} of them two or more files")
    for o in out[:6]: print(o["issue"], o["question"], [(f["id"], len(f["passages"])) for f in o["facts"]])


if __name__ == "__main__": main()
