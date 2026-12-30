"""python3 ontology/test_facts.py"""
import json, sqlite3, sys, tempfile, unittest
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent))
from facts import consent_lists, core, find_entry, rule1, store

LISTS = [{"schedule": "9.1", "is_a_list_of": "Landlord Consents", "entries": ["Oak/Elm JV — 12 Sample Avenue lease — 12 Sample Avenue, Springfield", "Harbor Freightways, Inc. — Haulage Agreement — Section 8"]}, {"schedule": "9.2", "is_a_list_of": "Litigation", "entries": ["Blue Kite Ltd. v. Acme"]}]


def form(**k):
    return {"id": 1, "name": "x.docx", "path": "a/x.docx", "parties": ["Acme, Inc.", "Blue Kite Ltd."], "other_side": "Blue Kite Ltd.", "subject": "supply", "in_force": "yes", "ends": "2030", "transfer_clause": 0, "sale_clause": 1, "gets": "consent", "exceptions": "none", "amends": "none", "clauses": [{"kind": "k", "quote": "needs consent"}], **k}


class T(unittest.TestCase):
    def r(self, **k): return rule1(form(**k), consent_lists(LISTS))[0]
    def test_only_consent_lists_count(self): self.assertEqual([l["schedule"] for l in consent_lists(LISTS)], ["9.1"])
    def test_problem(self): self.assertEqual(self.r(), "problem")
    def test_listed_by_name(self): self.assertEqual(self.r(other_side="Harbor Freightways Inc"), "fine")
    def test_listed_by_address(self): self.assertEqual(self.r(other_side="New Owner LLC", subject="Office lease, 12 Sample Avenue"), "fine")
    def test_other_name_at_the_same_street_number(self): self.assertEqual(self.r(subject="Office lease, 12 Birch Road"), "problem")
    def test_transfer_only_is_unclear(self): self.assertEqual(self.r(sale_clause=0, transfer_clause=1, gets="not stated"), "ask a person")
    def test_may_end_is_unclear(self): self.assertEqual(self.r(gets="may end the contract"), "ask a person")
    def test_ended(self): self.assertEqual(self.r(in_force="no", sale_clause=0, gets="not stated"), "fine")
    def test_ended_but_consent_clause(self): self.assertEqual(self.r(in_force="no"), "ask a person")
    def test_payment_is_for_a_person(self): self.assertEqual(self.r(gets="payment"), "ask a person")
    def test_no_clause(self): self.assertEqual(self.r(sale_clause=0), "fine")
    def test_failed_form(self): self.assertEqual(self.r(failed=True, sale_clause=0), "ask a person")
    def test_no_list(self): self.assertEqual(rule1(form(), [])[0], "ask a person")
    def test_no_other_side(self): self.assertEqual(self.r(other_side=""), "problem")
    def test_store(self):
        f = form(); f["result"], f["why"] = rule1(f, consent_lists(LISTS)); g = form(id=2, name="y.docx", parties=["ACME INC", "Harbor Freightways, Inc."], other_side="Harbor Freightways, Inc."); g["result"], g["why"] = rule1(g, consent_lists(LISTS))
        p = Path(tempfile.mkdtemp()) / "facts.sqlite"; store(p, [f, g], LISTS); db = sqlite3.connect(p)
        self.assertEqual(db.execute("select count(*) from things where kind='party'").fetchone()[0], 3)   # Acme once
        self.assertEqual(db.execute("select b.name, l.quote from links l join things b on b.id=l.other where link='needs consent from' and l.file='x.docx'").fetchall(), [("Blue Kite Ltd.", "needs consent")])
        self.assertEqual(db.execute("select b.name from links l join things b on b.id=l.other where link='is listed on'").fetchall(), [("9.1",)])


if __name__ == "__main__": unittest.main()
