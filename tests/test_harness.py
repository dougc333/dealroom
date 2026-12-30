"""Unit tests for `harness/`: tools, quote check, spending limit, MCP and a whole run ($0, no model, no network).

A small room is built for the tests, and a small program plays Claude Code: it calls the real tools over MCP."""

from __future__ import annotations

import json
import os
from pathlib import Path
import shutil
import sys
import tempfile
import threading
import time
import unittest
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
DOCS = ROOT / "dealroom_data/harvey-labs/tasks/corporate-ma/review-data-room-red-flag-review/documents"
sys.path.insert(0, str(ROOT))
try:
    from harness import claude, mcp, money, room, run
    from tools import file_numbers
except ImportError as exc:  # search_app is not in git
    raise unittest.SkipTest(f"harness needs search_app: {exc}")

LEASE = "Section 4.2 The Landlord must consent in writing to any change of control. The monthly rent is $1.5 million."
FAKE_CLAUDE = r'''#!%s
import json, os, sys, time, urllib.request
a = sys.argv; at = lambda f: a[a.index(f) + 1] if f in a else None
prompt, system, mode = sys.stdin.read(), at("--system-prompt"), os.environ.get("FAKE_MODE", "")
out = lambda **k: print(json.dumps(k), flush=True)
def end(text="", data=None, usd=0.01, sub="success"): out(type="result", subtype=sub, is_error=sub != "success", result=text, structured_output=data, total_cost_usd=usd); sys.exit()
url = json.loads(at("--mcp-config"))["mcpServers"]["room"]["url"] if at("--mcp-config") else None
def rpc(method, **params):
    r = urllib.request.Request(url, json.dumps({"jsonrpc": "2.0", "id": 1, "method": method, "params": params}).encode(), {"Content-Type": "application/json"})
    return json.loads(urllib.request.urlopen(r).read())["result"]
def use(name, **args): r = rpc("tools/call", name=name, arguments=args); return r["isError"], r["content"][0]["text"]
names = ["mcp__room__" + t["name"] for t in rpc("tools/list")["tools"]] if url else []
out(type="system", subtype="init", model="fake", tools=names + (["Bash"] if mode == "extra tool" else []), mcp_servers=[])
if mode == "extra tool": time.sleep(20)
if mode == "slow": time.sleep(20)
if mode == "crash": sys.exit("It broke.")
if "You plan the review" in system: end(data={"topics": [{"name": f"Topic {i}", "folders": ["2.0 Legal"], "checklist": ["Consent?"]} for i in range(int(prompt.split("exactly ")[1].split()[0]))]})
if "You check findings" in system: end(data={"verdicts": [{"id": f"F{n}", "supported": s, "reason": "r"} for n, s in ((1, "yes"), (2, "no"))]})
if "red-flags report" in system: end("# Report\n\nA consent is needed [F1]. Something else [F9].")
out(type="assistant", message={"id": "m1", "content": [{"type": "text", "text": "I search first."}], "usage": {"input_tokens": 10, "output_tokens": 5}})
f = json.loads(use("search", query="landlord consent change of control")[1])["found"][0]
use("save_finding", kind="fact", claim="Wrong rent", importance="low", file=f["file"], quote="The monthly rent is $15 million")
use("save_finding", kind="fact", claim="Consent needed", importance="high", file=f["file"], quote="The Landlord must consent in writing to any change of control")
if mode == "limit": end(sub="error_max_budget_usd", usd=0.06)
end(text="Done.", data={"answer": "Yes [F1]", "found": True})
'''


class Small(unittest.TestCase):
    """Builds the small room once, and gives every test its own folder for runs."""

    @classmethod
    def setUpClass(cls) -> None:
        cls.tmp = Path(tempfile.mkdtemp())
        docs = cls.tmp / "documents"
        for folder in ("1.0 Finance", "2.0 Legal", "10.0 Other"):
            (docs / folder).mkdir(parents=True)
        shutil.copy(DOCS / "qoe-data-request-response.xlsx", docs / "1.0 Finance")
        shutil.copy(DOCS / "credit-agreement-summary.docx", docs / "2.0 Legal")
        (docs / "2.0 Legal/lease-a.txt").write_text(LEASE, encoding="utf-8")
        (docs / "2.0 Legal/note.txt").write_text("Permit CCPA-CA-001 and permit CCPA-CA-002 were renewed.", encoding="utf-8")
        (docs / "10.0 Other/note.txt").write_text("Another file with the same name as the first.", encoding="utf-8")
        (cls.tmp / "task.json").write_text("{}", encoding="utf-8")
        cls.docs, index, held = docs, cls.tmp / "room.db", {}
        with mock.patch.object(sys, "argv", ["build.py", str(docs), str(index)]), mock.patch("builtins.print"):
            room.build.main()
        cls.patches = [mock.patch.object(room.search, "INDEX", index), mock.patch.object(room.build, "ROOM", docs), mock.patch.object(room, "TEXT", cls.tmp / "room.txt"), mock.patch.object(room.sheets, "HELD", held)]
        for p in cls.patches:
            p.start()
        cls.held = held

    @classmethod
    def tearDownClass(cls) -> None:
        box = cls.held.get("box")
        if box and box.p:
            box.p.kill()
            box.p.join()
        for p in cls.patches:
            p.stop()
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def setUp(self) -> None:
        self.runs = Path(tempfile.mkdtemp())
        fake = self.runs / "claude"
        fake.write_text(FAKE_CLAUDE % sys.executable, encoding="utf-8")
        fake.chmod(0o755)
        for p in (mock.patch.object(run, "RUNS", self.runs), mock.patch.object(money, "BOOK", self.runs / "spent.jsonl"), mock.patch.object(money, "limit", lambda: 5.0), mock.patch.dict(os.environ, HARNESS_CLAUDE=str(fake), FAKE_MODE=""), mock.patch.dict(run.NOW, run=None, stop=False)):
            p.start()
            self.addCleanup(p.stop)
        self.addCleanup(shutil.rmtree, self.runs, True)

    def good(self, name: str, **args: object) -> dict:
        ok, got = room.call(name, args)
        self.assertTrue(ok, got)
        return got

    def bad(self, name: str, **args: object) -> str:
        ok, got = room.call(name, args)
        self.assertFalse(ok, got)
        return got

    def number(self, name: str) -> int:
        return next(room.no(p) for p, in room.db().execute("select path from docs") if p.endswith(name))


class Tools(Small):
    def test_room_map_counts_files_and_sorts_folders_by_number(self) -> None:
        m = self.good("room_map")
        self.assertEqual((m["files"], [f["folder"] for f in m["folders"]]), (5, ["1.0 Finance", "2.0 Legal", "10.0 Other"]))

    def test_search_gives_file_numbers_that_read_accepts(self) -> None:
        hit = self.good("search", query="landlord consent")["found"][0]
        self.assertEqual(hit["name"], "lease-a.txt")
        self.assertIn("change of control", self.good("read", file=hit["file"], part=hit["part"])["text"])

    def test_search_in_one_folder(self) -> None:
        self.assertEqual({x["folder"] for x in self.good("search", query="same name permit renewed", folder="10.0 Other")["found"]}, {"10.0 Other"})

    def test_find_exact_counts_every_hit(self) -> None:
        self.assertEqual(self.good("find_exact", pattern="ccpa-ca-001")["passages"], 1)
        self.assertEqual(self.good("find_exact", pattern="environmental indemnity xyz")["passages"], 0)

    @unittest.skipUnless(shutil.which("rg"), "rg is not installed")
    def test_find_exact_with_a_pattern(self) -> None:
        self.assertEqual(self.good("find_exact", pattern=r"CCPA-CA-\d+", regex=True)["files"], 1)

    def test_find_exact_without_rg(self) -> None:
        with mock.patch.object(room.shutil, "which", return_value=None):
            self.assertEqual(self.good("find_exact", pattern="CCPA-CA")["passages"], 1)
            self.assertIn("exact text", self.bad("find_exact", pattern=r"CCPA-\w+", regex=True))

    def test_invented_and_double_names(self) -> None:
        self.assertIn("file number", self.bad("read", file="lease-b.txt"))
        self.assertIn(str(self.number("10.0 Other/note.txt")), self.bad("read", file="note.txt"))

    def test_nothing_outside_the_room(self) -> None:
        for path in ("../task.json", "task.json", "/etc/passwd", str(self.tmp / "task.json")):
            self.bad("read", file=path)

    def test_wrong_arguments_are_explained(self) -> None:
        self.assertIn("Missing: query", self.bad("search"))
        self.assertIn("Unknown: colour", self.bad("search", query="x", colour="red"))
        self.assertIn("no such tool", self.bad("run_analysis", code="1"))

    def test_excel(self) -> None:
        n = self.number(".xlsx")
        self.assertEqual(self.good("search_sheets", query="EBITDA bridge adjustments")["found"][0]["file"], n)
        table = next(s["sql_table"] for s in self.good("list_sheets", file=n)["sheets"] if "Bridge" in s["name"])
        self.assertGreater(self.good("query_sql", file=n, sql=f"select count(*) as n from {table}")["rows"][0]["n"], 5)
        self.bad("query_sql", file=n, sql=f"delete from {table}")
        self.assertIn(".xlsx", self.bad("list_sheets", file=self.number("lease-a.txt")))


class Numbers(Small):
    def test_the_same_numbers_as_in_the_other_harness(self) -> None:
        files = file_numbers.of_folder(self.docs)
        self.assertEqual({p: room.no(p) for p, in room.db().execute("select path from docs")}, {p: n for n, p in enumerate(files.paths)})

    def test_every_tool_gives_and_takes_the_number(self) -> None:
        for n, path in enumerate(room.numbers().paths):
            self.assertEqual((self.good("read", file=n)["file"], self.good("read", file=f"[{n}]")["name"]), (n, path.rsplit("/", 1)[-1]))
        self.assertEqual(self.good("folder_files", folder="1.0 Finance")["list"][0]["file"], 0)
        self.assertEqual(self.good("find_exact", pattern="CCPA-CA")["found"][0]["file"], self.number("2.0 Legal/note.txt"))
        self.assertEqual(self.good("word_tables", file=self.number(".docx"))["file"], self.number(".docx"))

    def test_a_number_that_does_not_exist(self) -> None:
        self.assertIn("0 to 4", self.bad("read", file=99))

    def test_file_0_can_have_a_finding(self) -> None:
        me = {"id": "A1", "findings": 0}
        r = run.Run("ask", "q", 1, "haiku", "sonnet", 0)
        self.addCleanup(r.tools.close)
        quote = " ".join(self.good("read", file=0)["text"].split()[:12])
        self.assertTrue(r.finding(me, "t", {"kind": "fact", "claim": "c", "importance": "low", "file": 0, "quote": quote})[0])


class Quotes(Small):
    def prove(self, quote: str, kind: str = "fact", phrases: object = None) -> dict:
        return room.prove(kind, self.number("lease-a.txt"), quote, phrases)

    def test_real_quote(self) -> None:
        self.assertEqual(self.prove("the landlord must   consent in writing")["name"], "lease-a.txt")

    def test_changed_invented_and_short_quotes_are_refused(self) -> None:
        for quote in ("The monthly rent is $15 million", "The monthly rent is $1.6 million", "The Landlord has already consented", "the", ""):
            with self.subTest(quote), self.assertRaises(room.Bad):
                self.prove(quote)

    def test_missing_needs_words_to_look_for(self) -> None:
        with self.assertRaises(room.Bad):
            self.prove("The Landlord must consent in writing", "missing")
        got = self.prove("The Landlord must consent in writing", "missing", ["signed landlord consent", "monthly rent"])
        self.assertEqual([x["passages"] for x in got["looked_for"]], [0, 1])


class Money(Small):
    def test_real_cost_replaces_what_was_set_aside(self) -> None:
        money.set_aside("a", 2.0)
        self.assertEqual(money.total(), 2.0)
        money.settle("a", 0.3)
        self.assertEqual(money.total(), 0.3)

    def test_nothing_starts_over_the_limit(self) -> None:
        money.set_aside("a", 4.0)
        with self.assertRaises(money.TooMuch):
            money.set_aside("b", 1.01)
        self.assertEqual(money.total(), 4.0)

    def test_many_at_once_stay_under_the_limit(self) -> None:
        def one(n: int) -> None:
            try:
                money.set_aside(str(n), 1.0)
            except money.TooMuch:
                pass

        threads = [threading.Thread(target=one, args=(n,)) for n in range(12)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()
        self.assertEqual(money.total(), 5.0)


class Mcp(Small):
    def ask(self, method: str, save: bool = True, **params: object) -> dict:
        return mcp.answer({"jsonrpc": "2.0", "id": 1, "method": method, "params": params}, room.call, save)["result"]

    def test_lists_and_calls_tools(self) -> None:
        names = [t["name"] for t in self.ask("tools/list")["tools"]]
        self.assertEqual(set(names), {*room.TOOLS, "save_finding"})
        self.assertNotIn("save_finding", [t["name"] for t in self.ask("tools/list", save=False)["tools"]])
        self.assertFalse(self.ask("tools/call", name="room_map")["isError"])
        self.assertTrue(self.ask("tools/call", name="read", arguments={"file": "nope"})["isError"])

    def test_notifications_get_no_answer(self) -> None:
        self.assertIsNone(mcp.answer({"jsonrpc": "2.0", "method": "notifications/initialized"}, room.call, True))


class Command(unittest.TestCase):
    def test_claude_gets_only_the_room(self) -> None:
        with mock.patch.object(claude, "program", return_value="claude"):
            c = claude.command("haiku", "rules", "http://127.0.0.1:1/x", 0.5, None)
        after = lambda flag: c[c.index(flag) + 1]
        self.assertEqual((after("--tools"), after("--allowedTools"), after("--setting-sources"), after("--permission-mode"), after("--max-budget-usd")), ("", "mcp__room", "", "dontAsk", "0.5000"))
        self.assertIn("--strict-mcp-config", c)


class WholeRun(Small):
    def go(self, mode: str = "", **body: object) -> dict:
        os.environ["FAKE_MODE"] = mode
        r, err = run.begin({"kind": "ask", "text": "Is a consent needed?", "cap": 1, **body})
        self.assertIsNotNone(r, err)
        r.go()
        return r.state

    def test_question(self) -> None:
        s = self.go()
        self.assertEqual((s["status"], s["answer"]["found"], s["spent"], money.total()), ("done", True, 0.01, 0.01))
        self.assertEqual([f["claim"] for f in s["findings"]], ["Consent needed"])
        self.assertEqual([(e["tool"], e["ok"]) for e in s["steps"] if e["kind"] == "tool"], [("search", True), ("save_finding", False), ("save_finding", True)])

    def test_trace_is_saved_and_can_be_read_back(self) -> None:
        s = self.go()
        run.NOW["run"] = None  # as after a restart of the server
        self.assertEqual(run.get(f"/run/{s['id']}")[1]["answer"], s["answer"])
        n = next(e["n"] for e in s["steps"] if e.get("tool") == "search")
        self.assertIn("lease-a.txt", run.get(f"/run/{s['id']}/step/{n}")[1]["result"])
        self.assertEqual(run.info()["runs"][0]["status"], "done")
        self.assertEqual(run.get("/run/../../x")[0], 404)

    def test_review(self) -> None:
        s = self.go(kind="review", topics=2, cap=2)
        self.assertEqual((s["status"], [a["role"] for a in s["agents"]]), ("done", ["lead", "worker", "worker", "check", "report"]))
        self.assertEqual([f["supported"] for f in s["findings"]], ["yes", "no"])
        self.assertIn("F9", s["notes"][0])  # the report named a finding that doesn't exist
        self.assertLessEqual(sum(a["share"] for a in s["agents"]), 2.0001)

    def test_money_used_up(self) -> None:
        s = self.go("limit")
        self.assertEqual((s["status"], s["agents"][0]["state"], len(s["findings"]), money.total()), ("failed", "limit", 1, 0.06))

    def test_crash_counts_the_whole_share(self) -> None:
        s = self.go("crash")
        self.assertEqual((s["status"], money.total()), ("failed", 1.0))
        self.assertIn("It broke", s["error"])

    def test_an_extra_tool_stops_the_run(self) -> None:
        began = time.time()
        self.assertIn("Bash", self.go("extra tool")["error"])
        self.assertLess(time.time() - began, 10)

    def test_stop(self) -> None:
        threading.Timer(1, run.post, ("/stop", {})).start()
        began = time.time()
        self.assertEqual(self.go("slow")["status"], "stopped")
        self.assertLess(time.time() - began, 12)

    def test_refuses_to_start(self) -> None:
        for body, why in (({"text": ""}, "Type a question"), ({"cap": 9}, "between"), ({"cap": "x"}, "valid"), ({"worker_model": "other"}, "valid")):
            with self.subTest(why):
                self.assertIn(why, run.begin({"kind": "ask", "text": "Q", "cap": 1, **body})[1])
        money.write("x", 4.5, "spent")
        self.assertIn("$0.50", run.begin({"kind": "ask", "text": "Q", "cap": 1})[1])


if __name__ == "__main__":
    unittest.main()
