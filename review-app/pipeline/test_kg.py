"""Planted consent gap and clean control for the knowledge graph builder."""
import os, sqlite3, tempfile, unittest, zlib
import kg

SCHEDULE = ("diligence/d/documents/1.0 Transaction/acme-company-disclosure-schedules.docx",
            "Company Disclosure Schedules of Acme Holdings, Inc. to the merger with Buyer Group, Inc.\n"
            + "General notes about these schedules. " * 90
            + "\nSchedule 3.4 Consents\nConsent is required from Listed Partner, LLC.\nSchedule 3.10 Litigation\n")

def contract(who):
    return (f"diligence/d/documents/5.0 Contracts/{who.split()[0].lower()}-supply-agreement.docx",
            f"Supply Agreement between Acme Holdings, Inc. and {who}, LLC.\nAcme may not undergo a change of control without the prior written consent of the other party.")

def graph(*files):
    tmp = tempfile.TemporaryDirectory(); path = os.path.join(tmp.name, "docs.db")
    db = sqlite3.connect(path); db.execute("create table docs(id integer primary key, deal, path, type, text blob)")
    for i, (p, t) in enumerate((SCHEDULE, *files)):
        db.execute("insert into docs values(?,?,?,?,?)", (i, "d", p, "docx", zlib.compress(t.encode())))
    db.commit(); db.close()
    g = kg.build("d", db_path=path); tmp.cleanup()
    return g

class KG(unittest.TestCase):
    def test_unscheduled_consent_is_found_and_scheduled_is_not(self):
        g = graph(contract("Unlisted Vendor"), contract("Listed Partner"))
        flagged = {g.nodes[e["t"]]["label"]: e["scheduled"] for e in g.edges if e["rel"] == "NEEDS_CONSENT"}
        self.assertEqual(flagged, {"Unlisted Vendor, LLC": False, "Listed Partner, LLC": True})

    def test_a_name_that_is_said_to_be_missing_is_not_on_the_list(self):
        paper = ("diligence/d/documents/1.0 Transaction/agreement-and-plan-of-merger-acme.docx", "Agreement and Plan of Merger of Acme Holdings, Inc. and Buyer Group, Inc.\n" + "General terms. " * 250
                 + "\nSchedule 3.4 Consents\nThe schedule lists Listed Partner, LLC. Schedule 3.4 does not list Unlisted Vendor, LLC; or Omitted Vendor, LLC.\nConsents Not Listed\nThird Vendor, LLC\nSchedule 3.9 Taxes\n")
        g = graph(paper, *[contract(w) for w in ("Unlisted Vendor", "Omitted Vendor", "Third Vendor", "Listed Partner")])
        flagged = {g.nodes[e["t"]]["label"]: e["scheduled"] for e in g.edges if e["rel"] == "NEEDS_CONSENT"}
        self.assertEqual(flagged, {"Unlisted Vendor, LLC": False, "Omitted Vendor, LLC": False, "Third Vendor, LLC": False, "Listed Partner, LLC": True})

    def test_deal_parties_never_need_consent(self):
        g = graph(contract("Unlisted Vendor"))
        for e in g.edges:
            if e["rel"] == "NEEDS_CONSENT": self.assertNotEqual(g.nodes[e["t"]]["role"], "deal_party")

    def test_no_clause_no_edge(self):
        g = graph(("diligence/d/documents/5.0/plain-agreement.docx", "Agreement between Acme Holdings, Inc. and Quiet Vendor, LLC about supplies."))
        self.assertFalse([e for e in g.edges if e["rel"] == "NEEDS_CONSENT"])

    def test_schema_is_checked(self):
        import yaml
        schema = kg.load_schema(); schema["edges"]["BAD"] = {"from": "Nope", "to": "Company"}
        path = tempfile.NamedTemporaryFile("w", suffix=".yaml", delete=False); path.write(yaml.safe_dump(schema)); path.close()
        real, kg.SCHEMA = kg.SCHEMA, path.name
        try:
            with self.assertRaises(SystemExit): kg.load_schema()
        finally:
            kg.SCHEMA = real


class Names(unittest.TestCase):
    def test_title_prefixed_name_folds_into_the_company(self):
        texts = [f"Notice to Acme Holdings, Inc. regarding item {i}. Copy to General Counsel Acme Holdings, Inc." for i in range(5)]
        files = [(f"diligence/d/documents/9.0/note-{i}.docx", t) for i, t in enumerate(texts)]
        g = graph(*files)
        labels = {n["label"] for n in g.nodes.values() if n["type"] == "Company"}
        self.assertIn("Acme Holdings, Inc.", labels)
        self.assertFalse([l for l in labels if l.startswith("General Counsel")])

    def test_generic_names_are_dropped(self):
        g = graph(("diligence/d/documents/9.0/note.docx", "Each Delaware Corporation and any Foreign Corporation, plus Real Vendor, LLC."))
        labels = {n["label"] for n in g.nodes.values() if n["type"] == "Company"}
        self.assertEqual(labels, {"Real Vendor, LLC"} | {l for l in labels if "Acme" in l or "Buyer" in l or "Listed" in l})

class Workbooks(unittest.TestCase):
    """Workbooks become Documents of kind workbook; linked sheets become Sheet nodes joined by REFERS_TO."""
    def graph(self, with_index=True):
        import sheets, test_sheets
        tmp = tempfile.TemporaryDirectory(); path = os.path.join(tmp.name, "docs.db")
        db = sqlite3.connect(path); db.execute("create table docs(id integer primary key, deal, path, type, text blob)")
        db.execute("insert into docs values(?,?,?,?,?)", (0, "d", SCHEDULE[0], "docx", zlib.compress(SCHEDULE[1].encode())))
        db.execute("insert into docs values(?,?,?,?,?)", (1, "d", contract("Unlisted Vendor")[0], "docx", zlib.compress(contract("Unlisted Vendor")[1].encode())))
        text = "Reconciliation workbook for Unlisted Vendor, LLC and Fresh Counterparty, LLC. Matter: Case No. 2022-0483-MTZ. Shares 1449626."
        db.execute("insert into docs values(?,?,?,?,?)", (2, "d", "diligence/d/documents/8.0/share-reconciliation.xlsx", "xlsx", zlib.compress(text.encode())))
        db.commit()
        sdb = sheets.connect(os.path.join(tmp.name, "sheets.db"))
        if with_index:
            sheets.index_workbook(sdb, 2, "d", 1, sheets.parse_workbook(test_sheets.xlsx(test_sheets.DEMO))); sdb.commit()
        g = kg.build("d", db_path=path, sheets_path=os.path.join(tmp.name, "sheets.db")); sdb.close(); db.close(); tmp.cleanup()
        return g

    def test_workbook_is_a_document_with_its_companies_and_matters(self):
        g = self.graph()
        wb = g.nodes["Document:2"]
        self.assertEqual(wb["kind"], "workbook")
        mentioned = {g.nodes[e["t"]]["label"] for e in g.edges if e["rel"] == "MENTIONS" and e["s"] == "Document:2"}
        self.assertIn("Fresh Counterparty, LLC", mentioned)
        self.assertTrue([e for e in g.edges if e["rel"] == "HAS_MATTER" and e["s"] == "Document:2"])
        shared = g.nodes["Company:unlisted vendor"]["documents"]
        self.assertEqual(shared, 2)         # the contract and the workbook

    def test_sheets_and_links(self):
        g = self.graph()
        sheets_ = {n["label"] for n in g.nodes.values() if n["type"] == "Sheet"}
        self.assertEqual(sheets_, {"Reconciliation", "Petition", "Register"})      # only sheets that are linked
        refs = {(g.nodes[e["s"]]["label"], g.nodes[e["t"]]["label"], e["via"]) for e in g.edges if e["rel"] == "REFERS_TO"}
        self.assertIn(("Reconciliation", "Petition", "formula"), refs)
        self.assertIn(("Reconciliation", "Register", "named"), refs)
        self.assertEqual({e["s"] for e in g.edges if e["rel"] == "HAS_SHEET"}, {"Document:2"})

    def test_no_sheet_index_still_adds_the_workbook(self):
        g = self.graph(with_index=False)
        self.assertEqual(g.nodes["Document:2"]["kind"], "workbook")
        self.assertFalse([n for n in g.nodes.values() if n["type"] == "Sheet"])

    def test_workbooks_do_not_change_consent_gaps_or_sides(self):
        g = self.graph()
        flagged = {g.nodes[e["t"]]["label"]: (e["scheduled"], e["requested"]) for e in g.edges if e["rel"] == "NEEDS_CONSENT"}
        self.assertEqual(flagged, {"Unlisted Vendor, LLC": (False, False)})
        self.assertEqual(g.nodes["Company:fresh counterparty"]["role"], "counterparty")

class Consents(unittest.TestCase):
    def test_suffix_must_end_a_word(self):
        g = graph(("diligence/d/documents/9.0/note.docx", "See the JOINT-RATE AGREEMENT and the LEASE AGREEMENT with Real Vendor, LLC."))
        labels = {n["label"] for n in g.nodes.values() if n["type"] == "Company"}
        self.assertFalse([l for l in labels if l.endswith(" AG")])
        self.assertIn("Real Vendor, LLC", labels)

    def test_requested_consent_is_marked(self):
        letter = ("diligence/d/documents/17.0/consent-request-letters-1.docx", "Letter to Unlisted Vendor, LLC requesting consent.")
        g = graph(contract("Unlisted Vendor"), letter)
        flags = {g.nodes[e["t"]]["label"]: (e["scheduled"], e["requested"]) for e in g.edges if e["rel"] == "NEEDS_CONSENT"}
        self.assertEqual(flags, {"Unlisted Vendor, LLC": (False, True)})

    def test_request_in_a_notice_email_is_marked(self):
        notice = ("diligence/d/documents/9.0/2023-03-20-unlisted-change-of-control-notice.docx",
                  "Notice to Unlisted Vendor, LLC.\nAcme requests Unlisted Vendor, LLC\u2019s written response regarding any consent under the Supply Agreement.")
        g = graph(contract("Unlisted Vendor"), notice)
        flags = {g.nodes[e["t"]]["label"]: e["requested"] for e in g.edges if e["rel"] == "NEEDS_CONSENT"}
        self.assertEqual(flags, {"Unlisted Vendor, LLC": True})

    def test_request_naming_only_the_first_word(self):
        notice = ("diligence/d/documents/9.0/notice-letter.docx",
                  "Notice to Unlisted Vendor, LLC.\nAcme requests Unlisted\u2019s written response regarding any consent under the Supply Agreement.")
        g = graph(contract("Unlisted Vendor"), notice)
        self.assertEqual({e["requested"] for e in g.edges if e["rel"] == "NEEDS_CONSENT"}, {True})

    def test_first_word_shared_by_two_companies_is_not_enough(self):
        notice = ("diligence/d/documents/9.0/notice-letter.docx",
                  "Notice to Unlisted Vendor, LLC and Unlisted Holdings, LLC under the Supply Agreement.\nThis paragraph is only filler text so that it separates the two sentences.\nAcme requests Unlisted\u2019s written response regarding any consent under the Supply Agreement.")
        g = graph(contract("Unlisted Vendor"), notice)
        self.assertEqual({e["requested"] for e in g.edges if e["rel"] == "NEEDS_CONSENT"}, {False})

    def test_a_contract_that_mentions_requests_is_not_a_request(self):
        other = ("diligence/d/documents/5.0 Contracts/unlisted-reseller-agreement.docx",
                 "Reseller Agreement with Unlisted Vendor, LLC.\nThe reseller may request Unlisted Vendor, LLC\u2019s consent to an assignment at any time.")
        g = graph(contract("Unlisted Vendor"), other)
        flags = {g.nodes[e["t"]]["label"]: e["requested"] for e in g.edges if e["rel"] == "NEEDS_CONSENT"}
        self.assertEqual(set(flags.values()), {False})

    def test_deal_without_consent_list_reports_none(self):
        bare = ("diligence/d/documents/1.0 Transaction/acme-company-disclosure-schedules.docx",
                "Company Disclosure Schedules of Acme Holdings, Inc. to the merger with Buyer Group, Inc.\nNothing is listed.")
        tmp = tempfile.TemporaryDirectory(); path = os.path.join(tmp.name, "docs.db")
        db = sqlite3.connect(path); db.execute("create table docs(id integer primary key, deal, path, type, text blob)")
        for i, (p, t) in enumerate((bare, contract("Unlisted Vendor"))):
            db.execute("insert into docs values(?,?,?,?,?)", (i, "d", p, "docx", zlib.compress(t.encode())))
        db.commit(); db.close()
        g = kg.build("d", db_path=path); tmp.cleanup()
        out = kg.export(g, "d")
        self.assertFalse(out["consent_list_found"])
        self.assertEqual(out["unscheduled_consents"], [])


class Cleanup(unittest.TestCase):
    def test_trailing_punctuation_does_not_split_matters_or_amounts(self):
        g = graph(("diligence/d/documents/9.0/note-a.docx", "See Case No. HO-14327. Claim of $180,000,000, plus more. Also $180,000,000."),
                  ("diligence/d/documents/9.0/note-b.docx", "Docket No. HO-14327, and again $180,000,000."))
        self.assertEqual([n["label"] for n in g.nodes.values() if n["type"] == "Matter"], ["HO-14327"])
        self.assertEqual([n["label"] for n in g.nodes.values() if n["type"] == "Amount"], ["$180,000,000"])

if __name__ == "__main__":
    unittest.main()
