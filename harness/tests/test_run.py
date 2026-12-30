"""The whole harness with the real Claude Code and a fake Anthropic server: no cost, nothing leaves this computer.   python3 harness/tests/test_run.py
Uses its own folder for runs, so your trace list and your $5 stay untouched."""
import json, os, sys, tempfile, threading, time
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from harness import claude, money, room, run
from harness.tests import fake_claude_api as api


def main(keep=None):
    tmp = Path(keep or tempfile.mkdtemp()); run.RUNS = tmp; money.BOOK = tmp / "spent.jsonl"
    for k in [k for k in os.environ if k.startswith(("CLAUDE", "ANTHROPIC", "CCR_"))]: del os.environ[k]
    os.environ.update(ANTHROPIC_BASE_URL=api.start(), ANTHROPIC_API_KEY="fake-key-for-the-test", CLAUDE_CONFIG_DIR=tempfile.mkdtemp(), NO_PROXY="127.0.0.1", no_proxy="127.0.0.1", DISABLE_AUTOUPDATER="1")

    def do(**b):
        r, err = run.begin(b); assert r, err; r.go(); s = r.state; print(s["kind"], s["status"], s["error"], f"${s['spent']}", [(a["name"], a["state"], a["usd"], a["guess"], a["calls"]) for a in s["agents"]], s["notes"]); return s
    s = do(kind="ask", text="TEST question", cap=1); assert s["status"] == "done" and s["answer"]["found"] and len(s["findings"]) == 1 and s["findings"][0]["looked_for"][0]["passages"] == 0, s
    saves = [e for e in s["steps"] if e.get("tool") == "save_finding"]; assert [e["ok"] for e in saves] == [False, True]
    tools = {t["name"] for b in api.SEEN for t in b.get("tools", [])}; print("tools Claude saw:", sorted(tools)); assert all(t.startswith("mcp__room__") or t in ("StructuredOutput", "DeferredToolPlaceholder") for t in tools)  # the second is an empty stand-in that Claude Code adds itself
    assert not any("CLAUDE.md" in json.dumps(b) for b in api.SEEN); print("bytes of the system prompt:", len(json.dumps(api.SEEN[0]["system"])))
    s = do(kind="review", text="TEST review", cap=2, topics=3); assert s["status"] == "done" and "TEST report" in s["report"] and len(s["findings"]) == 3 and "F99" in s["notes"][0]
    api.BIG["out"] = 20000; s = do(kind="ask", text="TEST limit", cap=.05); assert s["agents"][0]["state"] == "limit", s; api.BIG["out"] = 40
    api.SLOW["s"] = 3; threading.Timer(6, lambda: run.post("/stop", {})).start(); t = time.time(); s = do(kind="ask", text="TEST stop", cap=.5); assert s["status"] == "stopped" and time.time() - t < 16; api.SLOW["s"] = 0
    print("spent according to the book:", money.total()); assert run.begin({"kind": "ask", "text": "x", "cap": 5})[1]; money.write("x", 4.9, "spent")
    print(run.begin({"kind": "ask", "text": "x", "cap": .5})[1]); print("All fine.")


if __name__ == "__main__": main(*sys.argv[1:])
