"""A stand-in for Anthropic's server, so that the real Claude Code can be tested without cost.   It plays: search, read, a wrong quote, a right quote, done."""
import json, re, threading, time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
SEEN = []; SLOW = {"s": 0}; BIG = {"out": 40}


def results(msgs):
    out = []
    for m in msgs:
        for b in m["content"] if isinstance(m["content"], list) else []:
            if b.get("type") == "tool_result": c = b["content"]; out.append(c if isinstance(c, str) else "".join(x.get("text", "") for x in c))
    return out


def play(body):
    names = [t["name"] for t in body.get("tools", [])]; got = results(body["messages"]); sys_ = json.dumps(body.get("system", "")); use = lambda n, **a: [{"type": "tool_use", "id": f"toolu_{time.time_ns()}", "name": n, "input": a}]; say = lambda t: [{"type": "text", "text": t}]
    ask = json.dumps(body["messages"][0])
    if "You plan the review" in sys_: n = int(re.search(r"exactly (\d+)", ask)[1]); return use("StructuredOutput", topics=[{"name": f"TEST topic {i}", "folders": ["11.0 Tax"], "checklist": ["Is it signed?", "Do the amounts agree?"]} for i in range(1, n + 1)]) if not got else say("ok")
    if "You check findings" in sys_: ids = list(dict.fromkeys(re.findall(r"### (F\d+)", ask))); return use("StructuredOutput", verdicts=[{"id": x, "supported": ["yes", "partly", "no"][i % 3], "reason": "TEST reason"} for i, x in enumerate(ids)]) if not got else say("ok")
    if "red-flags report" in sys_: return say("# TEST report\n\n- **A problem** was found [F1].\n- Not real [F99].\n\n## Tax\n\nMore text [F1, F2].")
    if len(got) == 0: return say("TEST: I search first.") + use("mcp__room__search", query="tax indemnity transfer pricing", k=3)
    if len(got) == 1: x = json.loads(got[0])["found"][0]; return use("mcp__room__read", file=x["file"], part=x["part"], before=0, after=0)
    if len(got) == 2: return use("mcp__room__save_finding", kind="fact", claim="TEST wrong quote", importance="low", file=json.loads(got[1])["file"], quote="these words are not in the file, surely")
    if len(got) == 3: x = json.loads(got[1]); return use("mcp__room__save_finding", kind="missing", claim="TEST claim about a missing consent", importance="high", file=x["file"], quote=" ".join(x["text"].split())[:120].rsplit(" ", 1)[0], phrases=["zzqq consent", "tax"])
    if "StructuredOutput" in names and len(got) == 4: return use("StructuredOutput", answer="TEST answer [F1]", found=True)
    return say("TEST done.")


class Api(BaseHTTPRequestHandler):
    def log_message(self, *a): pass
    def do_POST(self):
        raw = self.rfile.read(int(self.headers.get("Content-Length") or 0)); body = json.loads(raw or b"{}")
        if "count_tokens" in self.path or "/messages" not in self.path: d = b'{"input_tokens": 100}'; self.send_response(200); self.send_header("Content-Type", "application/json"); self.send_header("Content-Length", str(len(d))); self.end_headers(); self.wfile.write(d); return
        SEEN.append(body); time.sleep(SLOW["s"]); blocks = play(body); 
        def ev(t, **k): self.wfile.write(f"event: {t}\ndata: {json.dumps({'type': t, **k})}\n\n".encode())
        try:
            self.send_response(200); self.send_header("Content-Type", "text/event-stream"); self.end_headers()
            ev("message_start", message={"id": f"msg_{time.time_ns()}", "type": "message", "role": "assistant", "model": body["model"], "content": [], "stop_reason": None, "stop_sequence": None, "usage": {"input_tokens": 3000, "output_tokens": 1}})
            for i, b in enumerate(blocks):
                if b["type"] == "text": ev("content_block_start", index=i, content_block={"type": "text", "text": ""}); ev("content_block_delta", index=i, delta={"type": "text_delta", "text": b["text"]})
                else: ev("content_block_start", index=i, content_block={**b, "input": {}}); ev("content_block_delta", index=i, delta={"type": "input_json_delta", "partial_json": json.dumps(b["input"])})
                ev("content_block_stop", index=i)
            ev("message_delta", delta={"stop_reason": "tool_use" if blocks[-1]["type"] == "tool_use" else "end_turn", "stop_sequence": None}, usage={"output_tokens": BIG["out"]}); ev("message_stop")
        except OSError: pass


def start(): s = ThreadingHTTPServer(("127.0.0.1", 0), Api); threading.Thread(target=s.serve_forever, daemon=True).start(); return f"http://127.0.0.1:{s.server_port}"
