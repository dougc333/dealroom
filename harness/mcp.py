"""Offers the room's tools to Claude over MCP. Two ways:
  - inside a run: a small server on this computer only, one secret address per agent, so every call is known to be from that agent
  - by hand, in Claude Code:   claude mcp add dealroom -- python3 /Users/dc/dealroom/harness/mcp.py"""
import json, secrets, sys, threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

if __package__: from . import room
else:
    from pathlib import Path
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent)); from harness import room


def answer(msg, handle, save):
    """One MCP message in, one out (None for a notification). handle(name, args) -> (worked, result)"""
    if not isinstance(msg, dict) or "id" not in msg: return None
    out = lambda **k: {"jsonrpc": "2.0", "id": msg["id"], **k}; m, p = msg.get("method"), msg.get("params") or {}
    if m == "initialize": return out(result={"protocolVersion": p.get("protocolVersion", "2025-03-26"), "capabilities": {"tools": {}}, "serverInfo": {"name": "dealroom", "version": "1.0"}})
    if m == "ping": return out(result={})
    if m == "tools/list": return out(result={"tools": [{"name": n, "description": t["about"], "inputSchema": t["schema"], "annotations": {"readOnlyHint": True}} for n, t in room.TOOLS.items()] + ([{"name": "save_finding", "description": room.SAVE["about"], "inputSchema": room.SAVE["schema"]}] if save else [])})
    if m == "tools/call": ok, got = handle(str(p.get("name")), p.get("arguments") or {}); return out(result={"content": [{"type": "text", "text": room.as_text(got)}], "isError": not ok})
    return out(error={"code": -32601, "message": "Not known: " + str(m)})


class Tools:
    """The server for one run."""
    def __init__(self):
        self.agents = {}; me = self

        class Site(BaseHTTPRequestHandler):
            protocol_version = "HTTP/1.1"
            def log_message(self, *a): pass
            def send(self, code, body=b""):
                self.send_response(code); self.send_header("Content-Type", "application/json"); self.send_header("Content-Length", str(len(body))); self.end_headers(); self.wfile.write(body)
            def do_GET(self): self.send(405)
            def do_DELETE(self): self.send(200)
            def do_POST(self):
                raw = self.rfile.read(min(int(self.headers.get("Content-Length") or 0), 2_000_000)); handle = me.agents.get(self.path.strip("/"))
                if not handle: return self.send(404)
                try: msg = json.loads(raw)
                except ValueError: return self.send(400)
                got = answer(msg, handle, True); self.send(200 if got else 202, json.dumps(got).encode() if got else b"")
        self.http = ThreadingHTTPServer(("127.0.0.1", 0), Site); self.http.daemon_threads = True; threading.Thread(target=self.http.serve_forever, daemon=True).start()

    def add(self, handle):
        key = secrets.token_urlsafe(24); self.agents[key] = handle; return f"http://127.0.0.1:{self.http.server_port}/{key}"

    def close(self): self.http.shutdown(); self.http.server_close()


if __name__ == "__main__":
    for line in sys.stdin:
        try: got = answer(json.loads(line), room.call, False)
        except ValueError: continue
        if got: print(json.dumps(got), flush=True)
