#!/usr/bin/env python3
"""The facts of one data room, and rule 1: a contract that needs consent for this sale is on a consent list.

    python3 ontology/facts.py runs/ontology/media-recap        applies the rule again and prints the result

Agents only read and fill in forms. Everything here is plain code: it stores the facts, and it decides."""
import json, re, sqlite3, sys
from pathlib import Path

TABLES = """
create table things(id integer primary key, kind text, name text, file text);
create table facts(thing int, what text, value text, file text, quote text);
create table links(thing int, link text, other int, file text, quote text);
create table results(rule int, thing int, result text, why text);
"""
COMMON = {"inc", "llc", "ltd", "limited", "plc", "corp", "corporation", "company", "co", "group", "holdings", "holding", "the", "and", "of", "de", "rl", "cv", "lp", "llp", "pty", "sa", "ag", "gmbh", "spc", "estates", "properties", "partners", "international"}


def core(name):
    """The words that tell this name from others: "Acme Media Holdings, Inc." -> {"acme", "media"}"""
    w = [x for x in re.findall(r"[a-z0-9&]+", re.sub(r"\(.*?\)", " ", name.lower()).replace(".", "")) if len(x) > 1]
    return set(w) - COMMON or set(w)


def streets(text):
    """Addresses such as "15 Great Marlborough" in a text."""
    return {" ".join(m.group(0).lower().split()) for m in re.finditer(r"\b\d{1,5}\s+(?:[A-Z][\w'-]+)(?:\s+[A-Z][\w'-]+)?", text)}


def find_entry(form, lists):
    """The entry of a consent list that is about this contract. (how sure, entry, number of the list)"""
    best = ("no", "", "")
    names = [n for n in [form["other_side"]] if core(n)]; where = streets(form["subject"] + " " + form["name"].replace("-", " ").title())
    for l in lists:
        for e in l["entries"]:
            words = set(re.findall(r"[a-z0-9&]+", e.lower().replace(".", "")))
            if any(core(n) <= words for n in names) or where & streets(e): return "yes", e, l["schedule"]
            if any(len(core(n) & words) >= 2 for n in names): best = ("unclear", e, l["schedule"])
    return best


def needs_consent(form):
    """Does this sale need the consent of the other side? Only from what the clauses say."""
    if form.get("failed"): return "unclear", "The form could not be filled in."
    if form["in_force"] == "no":
        if form["sale_clause"] and form["gets"] == "consent": return "unclear", "Consent would be needed, but the contract seems to have ended. Was it renewed or continued?"
        return "no", "The contract has ended."
    if form["sale_clause"]:
        if form["gets"] == "consent": return "yes", "A clause asks for consent when the company is sold."
        if form["gets"] in ("notice only", "nothing"): return "no", f"A clause covers a sale of the company, but the other side gets: {form['gets']}."
        if form["gets"] == "payment": return "unclear", "A sale of the company triggers a payment to the other side. That is no matter for a consent list, but it may belong on another one."
        return "unclear", f"A clause covers a sale of the company, and the other side gets: {form['gets']}."
    if form["transfer_clause"]: return "unclear", "The clause covers a transfer of the contract. It doesn't say what happens when the whole company is sold."
    return "no", "No clause about a transfer or a sale was found."


def rule1(form, lists):
    """(result, why). The result is one of: problem, ask a person, fine."""
    need, why = needs_consent(form); form["need"] = need
    listed, entry, number = find_entry(form, lists); form["listed"] = listed; form["entry"] = f"{number}: {entry}" if entry else ""
    if not lists: return "ask a person", why + " No consent list was found."
    if need == "no": return "fine", why
    if listed == "yes": return "fine", f"{why} It is on list {number}."
    if listed == "unclear": return "ask a person", f"{why} An entry of list {number} may be about it."
    return ("problem" if need == "yes" else "ask a person"), f"{why} It is on no consent list ({', '.join(l['schedule'] for l in lists)})."


def consent_lists(lists): return [l for l in lists if re.search(r"(?i)\bconsents?\b", l["is_a_list_of"])]


def store(path, forms, lists):
    """Writes everything into one new SQLite file."""
    path = Path(path); path.unlink(missing_ok=True); db = sqlite3.connect(path); db.executescript(TABLES); seen = {}
    def thing(kind, name, file=""):
        key = (kind, " ".join(sorted(core(name))) if kind == "party" else name)
        if key not in seen: seen[key] = db.execute("insert into things(kind, name, file) values(?,?,?)", (kind, name, file)).lastrowid
        return seen[key]
    for l in lists:
        t = thing("list", l["schedule"], l.get("name", "")); db.execute("insert into facts values(?,?,?,?,?)", (t, "is a list of", l["is_a_list_of"], l.get("name", ""), ""))
        db.executemany("insert into facts values(?,?,?,?,?)", [(t, "entry", e, l.get("name", ""), "") for e in l["entries"]])
    for f in forms:
        c = thing("contract", f["name"], f["path"]); quote = lambda n: f["clauses"][n - 1]["quote"] if n else ""
        for what in ("subject", "in_force", "ends", "gets", "exceptions", "amends", "need", "listed", "entry"): db.execute("insert into facts values(?,?,?,?,?)", (c, what, str(f.get(what, "")), f["name"], quote(f["sale_clause"]) if what == "gets" else ""))
        for k in ("transfer_clause", "sale_clause"): db.execute("insert into facts values(?,?,?,?,?)", (c, k, "yes" if f[k] else "none found", f["name"], quote(f[k])))
        for p in f["parties"]: db.execute("insert into links values(?,?,?,?,?)", (thing("party", p), "is party to", c, f["name"], ""))
        if f["need"] == "yes" and f["other_side"]: db.execute("insert into links values(?,?,?,?,?)", (c, "needs consent from", thing("party", f["other_side"]), f["name"], quote(f["sale_clause"])))
        if f["listed"] == "yes": db.execute("insert into links values(?,?,?,?,?)", (c, "is listed on", thing("list", f["entry"].split(":")[0]), f["name"], f["entry"]))
        db.execute("insert into results values(1,?,?,?)", (c, f["result"], f["why"]))
    db.commit(); db.close()


def main():
    folder = Path(sys.argv[1]) if len(sys.argv) > 1 else sys.exit(__doc__)
    r = json.loads((folder / "forms.json").read_text(encoding="utf-8")); checks = folder / "checks.json"
    wrong = {k.split(":")[0] for k, v in json.loads(checks.read_text(encoding="utf-8")).items() if v == "wrong"} if checks.exists() else set()
    for f in r["forms"]:
        f["result"], f["why"] = rule1(f, consent_lists(r["lists"]))
        if str(f["id"]) in wrong: f["result"], f["why"] = "ask a person", "You marked an answer in this form as wrong. " + f["why"]
    store(folder / "facts.sqlite", r["forms"], r["lists"])
    for kind in ("problem", "ask a person", "fine"):
        some = [f for f in r["forms"] if f["result"] == kind]; print(f"\n{kind.upper()} ({len(some)})")
        for f in some: print(f"- {f['name']}\n  other side: {f['other_side'] or 'not stated'}\n  {f['why']}")


if __name__ == "__main__": main()
