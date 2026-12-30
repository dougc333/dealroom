#!/usr/bin/env python3
"""Build the knowledge graph of a deal from kg_schema.yaml and the saved scan (no model calls).

  python3 pipeline/kg.py --deal gaming-strategic-acquisition
  python3 pipeline/kg.py --all          # writes data/kg/<deal>.json for every deal
"""
import argparse, collections, json, os, re, sqlite3, sys, zlib
import yaml
from rapidfuzz import fuzz, process
from common import APP, DB, DATA
import compare_docs as cd
import consent_rules as cr
import sheets as sheetsmod

SCHEMA = os.path.join(APP, "kg_schema.yaml")
OUT = os.path.join(DATA, "kg")

HEADING = re.compile(r"^(?:Disclosure )?(?:Schedule|Section)\s+\d+\.\d+")
CONSENT_WORDS = re.compile(r"(?i)consent|no conflict|change[- ]of[- ]control")
PROSE_LIST = re.compile(r"(?i)schedule\s+\d+\.\d+(?:\([a-z]\))?\s+(?:lists|sets forth|identifies)")

# "Schedule 4.4(b) does not list Acme, Inc." names companies that are NOT on the list
NOT_LISTED = re.compile(r"(?i)\b(?:(?:does|do|did) not (?:list|include|identify|set forth|contain|reference|disclose|schedule)|(?:is|are|was|were) not (?:listed|included|identified|scheduled|set forth|disclosed)|omits?|contains? no (?:row|entry|entries|listing|reference)|not listed|not referenced|not included)\b")

def without_not_listed(text):
    """The text without the sentences and lists that say what is not on a schedule."""
    keep, skip = [], False
    for line in text.split("\n"):
        if skip and (HEADING.match(line.strip()) or "|" in line or not line.strip()): skip = False
        if skip: continue
        if NOT_LISTED.search(line):
            if line.strip().endswith(":") or len(line.strip()) < 80: skip = True; continue      # a title or "contains no row for:", then names
            line = " ".join(x for x in re.split(r"(?<=[.])\s+(?=[A-Z\u201c(])", line) if not NOT_LISTED.search(x))
        keep.append(line)
    return "\n".join(keep)

def consent_text(text):
    """The parts of a deal's schedules that list required consents: headed sections (title on the same line or
    the next three), table rows under them, and prose sentences of the form 'Schedule 4.4(a) lists X'."""
    lines = text.split("\n")
    keep, inside = [], False
    for i, line in enumerate(lines):
        if HEADING.match(line.strip()) and len(line) < 200:
            inside = bool(CONSENT_WORDS.search(" ".join(lines[i:i + 4])))
        if inside: keep.append(line)
    for sentence in re.split(r"(?<=[.;])\s+", text):
        if PROSE_LIST.search(sentence) and CONSENT_WORDS.search(sentence): keep.append(sentence)
    return without_not_listed("\n".join(keep))

def initials(name):
    return "".join(w[0] for w in re.findall(r"[A-Z][a-z]+", name)).lower()

def load_schema():
    s = yaml.safe_load(open(SCHEMA))
    for name, e in s["edges"].items():
        for end in ("from", "to"):
            if e[end] not in s["nodes"]: sys.exit(f"schema: edge {name} uses unknown node type {e[end]}")
    return s

class Graph:
    def __init__(self, schema):
        self.schema, self.nodes, self.edges, self.consent_list_found = schema, {}, [], False
    def node(self, ntype, key, label, **props):
        assert ntype in self.schema["nodes"], ntype
        self.nodes.setdefault(f"{ntype}:{key}", {"id": f"{ntype}:{key}", "type": ntype, "label": label, **props})
        return f"{ntype}:{key}"
    def edge(self, rel, s, t, **props):
        spec = self.schema["edges"][rel]
        assert s.split(":")[0] == spec["from"] and t.split(":")[0] == spec["to"], (rel, s, t)
        for need in spec.get("required", []): assert props.get(need), f"{rel} edge needs {need}"
        self.edges.append({"s": s, "t": t, "rel": rel, **props})

def add_workbooks(g, db, deal, companies, usable, canonical, deal_side, matter_rx, fold, sheets_path):
    """Workbooks as Documents of kind workbook: the companies and matter numbers their text names, and the Sheet nodes
    and REFERS_TO links from data/sheets.db. Runs after the deal's parties are decided, so it moves nothing already decided."""
    rows = db.execute("select id, path, text from docs where deal=? and type='xlsx' order by path", (deal,)).fetchall()
    for i, path, blob in rows:
        text = cd.plain(zlib.decompress(blob).decode("utf-8", "replace").replace("*", "")) if blob else ""
        doc = g.node("Document", i, path.split("/")[-1].lower(), kind="workbook", doc=i)
        found = collections.Counter()
        for name, c in collections.Counter(n for n in companies(text) if usable(n)).items(): found[(fold.get(name, name))] += c
        merged = {}
        for name, c in found.items(): merged.setdefault(canonical(name), [name, 0])[1] += c
        for key, (name, c) in merged.items():
            node = g.node("Company", key, name, role="deal_party" if key in deal_side else "counterparty", documents=0)
            g.nodes[node]["documents"] = g.nodes[node].get("documents", 0) + 1
            g.edge("MENTIONS", doc, node, count=c)
        for number in {n.rstrip(".,;:)\"'") for n in matter_rx.findall(text)}:
            g.edge("HAS_MATTER", doc, g.node("Matter", number, number, number=number))
    if not (sheets_path and os.path.exists(sheets_path) and rows): return len(rows)
    ids = {i for i, _, _ in rows}
    sdb = sqlite3.connect(f"file:{sheets_path}?mode=ro", uri=True)
    info = {(d, k): (name, nrows, nf, nd) for d, k, name, nrows, nf, nd in sdb.execute("select doc, idx, name, rows, formulas, differs from sheet where deal=?", (deal,))}
    links = [(d, a, b, kind, n) for d, a, b, kind, n in sdb.execute("select doc, src, dst, kind, n from edge") if d in ids]
    wanted = {(d, a) for d, a, b, _, _ in links} | {(d, b) for d, a, b, _, _ in links} | {k for k, v in info.items() if v[3] > 0}
    for d, k in sorted(wanted):
        if (d, k) not in info: continue
        name, nrows, nf, nd = info[(d, k)]
        sheet = g.node("Sheet", f"{d}:{k}", name, doc=d, rows=nrows, formulas=nf, differs=nd)
        g.edge("HAS_SHEET", f"Document:{d}", sheet)
    for d, a, b, kind, n in links:
        if (d, a) in info and (d, b) in info: g.edge("REFERS_TO", f"Sheet:{d}:{a}", f"Sheet:{d}:{b}", via=kind, count=n)
    return len(rows)

def build(deal, db_path=DB, schema=None, sheets_path=None):
    schema = schema or load_schema()
    x = schema["extraction"]
    company_rx, suffix_rx = re.compile(x["company"]["pattern"]), re.compile(x["company"]["suffix"])
    matter_rx, amount_rx = re.compile(x["matter"]["pattern"]), re.compile(x["amount"]["pattern"])
    consent_rx = re.compile(x["consent"]["trigger"])
    lead_rx, reject_rx = re.compile(x["company"]["strip_leading"]), re.compile(x["company"]["reject"])
    def companies(text):
        out = []
        for raw in company_rx.findall(text):
            name = lead_rx.sub("", raw).strip()
            if name and cd.core(name) and not reject_rx.search(name): out.append(name)
        return out
    kinds = [(k, re.compile(p, re.I)) for k, p in schema["nodes"]["Document"]["kinds"].items()]
    sheets_path = sheets_path if sheets_path is not None else sheetsmod.SHEETS_DB
    db = sqlite3.connect(f"file:{db_path}?mode=ro", uri=True)
    docs = [{"id": i, "path": p, "type": t, "name": p.split("/")[-1].lower(), "text": zlib.decompress(b).decode().replace("*", "")}
            for i, p, t, b in db.execute("select id, path, type, text from docs where deal=? and type in ('docx','eml','pptx','txt') order by path", (deal,))]
    papers = cd.transaction_papers(docs)
    paper_ids = {d["id"] for d in papers}
    # the deal's own parties: names in the opening of the merger agreement and schedules, plus anything sharing their first word
    parties = {cd.core(n).split()[0] for d in papers for n in companies(cd.plain(d["text"][:2500]))}
    consent_raw = cd.plain("\n".join(consent_text(d["text"]) for d in papers))
    consents = consent_raw.lower()

    g, known = Graph(schema), []
    generic = set(x["company"]["generic_words"].split())
    def usable(name):
        words = re.sub(r"[^\w\s&'-]", " ", suffix_rx.sub("", name)).lower().split()
        return bool(words) and not set(words) <= generic
    def canonical(name):
        key = suffix_rx.sub("", name).lower()
        hit = process.extractOne(key, known, scorer=fuzz.ratio, score_cutoff=x["company"]["merge_ratio"])
        if hit: return hit[0]
        known.append(key); return key
    amount_docs = collections.defaultdict(set)
    seen = collections.defaultdict(set)
    for d in docs:
        d["kind"] = "schedule" if d["id"] in paper_ids else next(k for k, rx in kinds if rx.search(d["name"]))
        d["node"] = g.node("Document", d["id"], d["name"], kind=d["kind"], doc=d["id"])
        d["counts"] = collections.Counter(n for n in companies(cd.plain(d["text"])) if usable(n))
    # a title or role stuck in front of a company's name ("General Counsel Acme, Inc.") is not a different company
    freq = collections.Counter(n for d in docs for n in d["counts"])
    fold = {}
    for name in sorted(freq, key=lambda n: -freq[n]):
        words = name.split()
        for j in range(1, min(len(words) - 1, x["company"]["title_merge_max_extra_words"]) + 1):
            tail = " ".join(words[j:])
            if freq.get(tail, 0) >= max(x["company"]["title_merge_min_documents"], freq[name]) and len(tail.split()) >= 2:
                fold[name] = tail; break
    shown = collections.defaultdict(collections.Counter)
    for d in docs:
        merged = collections.Counter()
        for n, c in d["counts"].items(): merged[fold.get(n, n)] += c
        d["counts"] = merged
        d["keys"] = {name: canonical(name) for name in d["counts"]}
        for name, key in d["keys"].items():
            seen[key].add(d["id"]); shown[key][name] += 1
    acronyms = {initials(n) for d in papers for n in companies(cd.plain(d["text"][:2500]))} - {""}
    deal_side = {k for k, owners in seen.items() if k.split()[0] in acronyms or (len(docs) >= x["company"]["deal_side_min_documents"] and len(owners) > x["company"]["deal_side_share"] * len(docs)) or k.split()[0] in parties}
    for d in docs:
        d["companies"] = {}
        for name, n in d["counts"].items():
            key = d["keys"][name]
            node = g.node("Company", key, shown[key].most_common(1)[0][0], role="deal_party" if key in deal_side else "counterparty", documents=len(seen[key]))
            d["companies"][key] = node
            g.edge("MENTIONS", d["node"], node, count=n)
    for d in docs:
        for number in {n.rstrip(".,;:)\"'") for n in matter_rx.findall(d["text"])}:
            g.edge("HAS_MATTER", d["node"], g.node("Matter", number, number, number=number))
        for amount in {a.rstrip(".,;") for a in amount_rx.findall(d["text"])}:
            amount_docs[amount].add(d["node"])
    for amount, owners in amount_docs.items():
        dollars = float(re.sub(r"[^\d.]", "", amount.split(" ")[0]) or 0) * (1e9 if "billion" in amount else 1e6 if "million" in amount else 1)
        if dollars >= x["amount"]["min_dollars"] and len(owners) >= x["amount"]["min_documents"]:
            node = g.node("Amount", amount, amount, text=amount)
            for owner in owners: g.edge("HAS_AMOUNT", owner, node)

    # companies named in the data room's consent-request letters have had a consent asked for
    requested = {key for d in docs if d["kind"] == "consent_record" for key in d["companies"]}
    # ...and so are companies a letter, notice or email asks for consent ("Kestrel requests CarePath's written response
    # regarding any consent"), even when its file name does not say consent. Found with the same sentence rules the
    # consent loop uses; contracts, schedules and pleadings are not read for this.
    def names_in(d, key, node, window):
        """Is the company named in this window? By its first two words, or by its first word alone ("CarePath's
        written response") when no other company in the same document starts with that word."""
        label = g.nodes[node]["label"]
        if cd.core(label) and cd.core(label) in window: return True
        first = (cd.core(label).split() or [""])[0]
        same = [k for k, n in d["companies"].items() if (cd.core(g.nodes[n]["label"]).split() or [""])[0] == first]
        return len(first) >= 6 and same == [key] and re.search(r"\b" + re.escape(first) + r"\b", window) is not None
    for d in docs:
        if d["kind"] in ("contract", "schedule") or not cr.letterish(d["kind"], d["type"], d["name"]): continue
        sents = list(cd.sentences(cd.plain(d["text"])))
        for j, s in enumerate(sents):
            if "consent" not in s.lower() and "approval" not in s.lower(): continue
            if cr.classify(s, True) != "requested": continue
            window = " ".join(sents[max(0, j - 1):j + 2]).lower()
            requested |= {key for key, node in d["companies"].items() if names_in(d, key, node, window)}
    # does the schedule actually list consents? Count the companies its consent sections name.
    listed = {canonical(n) for n in companies(consent_raw)} - deal_side
    g.consent_list_found = len(listed) >= x["consent"]["min_listed_companies"]
    # NEEDS_CONSENT: the contract's counterparties, not every company it names
    for d in docs:
        if d["kind"] != "contract": continue
        clause = next((s for s in cd.sentences(d["text"]) if "consent" in s.lower() and consent_rx.search(s)), None)
        if not clause: continue
        head = {canonical(n) for n in companies(cd.plain(d["text"][:4000]))}
        for key in head:
            if key in d["companies"]:
                node = d["companies"][key]
                if g.nodes[node]["role"] == "deal_party": continue
                g.edge("NEEDS_CONSENT", d["node"], node, evidence=clause[:400], scheduled=bool(cd.core(key) in consents), requested=key in requested)
    for node, n in list(g.nodes.items()):
        if n["type"] == "Company" and n["role"] == "counterparty" and cd.core(n["label"]) in consents:
            for p in papers: g.edge("LISTED_IN", node, p["node"])
    add_workbooks(g, db, deal, companies, usable, canonical, deal_side, matter_rx, fold, sheets_path)
    check(g)
    return g

def check(g):
    """The schema's constraints."""
    for e in g.edges:
        if e["rel"] == "NEEDS_CONSENT":
            assert e["evidence"], "NEEDS_CONSENT without evidence"
            assert g.nodes[e["t"]]["role"] != "deal_party", "a deal party needs no consent"
        if e["rel"] == "REFERS_TO":
            assert g.nodes[e["s"]]["doc"] == g.nodes[e["t"]]["doc"], "a sheet link stays inside one workbook"
        if e["rel"] == "HAS_SHEET":
            assert g.nodes[e["t"]]["doc"] == g.nodes[e["s"]]["doc"] and g.nodes[e["s"]]["kind"] == "workbook", "a sheet belongs to its workbook"

def export(g, deal):
    found = g.consent_list_found
    lost = [e for e in g.edges if e["rel"] == "NEEDS_CONSENT" and not e["scheduled"] and not e["requested"]] if found else []
    asked = sorted({g.nodes[e["t"]]["label"] for e in g.edges if e["rel"] == "NEEDS_CONSENT" and e["requested"]})
    return {"deal": deal, "schema_version": g.schema["version"], "consent_list_found": found, "consent_requested": asked,
            "counts": {t: sum(n["type"] == t for n in g.nodes.values()) for t in g.schema["nodes"]},
            "edge_counts": dict(collections.Counter(e["rel"] for e in g.edges)),
            # everything with a consent clause that is not on the list, also if somebody has already asked for the consent
            "not_on_list": sorted({g.nodes[e["t"]]["label"] for e in g.edges if e["rel"] == "NEEDS_CONSENT" and not e["scheduled"]}) if found else [],
            "unscheduled_consents": sorted({g.nodes[e["t"]]["label"] for e in lost}),
            "nodes": list(g.nodes.values()), "edges": g.edges}

def main():
    ap = argparse.ArgumentParser(); ap.add_argument("--deal"); ap.add_argument("--all", action="store_true")
    a = ap.parse_args()
    db = sqlite3.connect(f"file:{DB}?mode=ro", uri=True)
    deals = [r[0] for r in db.execute("select distinct deal from docs order by deal")] if a.all else [a.deal]
    if not deals or not deals[0]: sys.exit("give --deal or --all")
    schema = load_schema()
    os.makedirs(OUT, exist_ok=True)
    for deal in deals:
        data = export(build(deal, schema=schema), deal)
        json.dump(data, open(os.path.join(OUT, f"{deal}.json"), "w"))
        print(f"{deal}: {data['counts']}, consent edges {data['edge_counts'].get('NEEDS_CONSENT', 0)}, unscheduled {len(data['unscheduled_consents'])}", flush=True)

if __name__ == "__main__":
    main()
