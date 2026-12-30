"""Starts one Claude without a window (claude -p), follows it line by line, and stops it at its dollar limit.
It gets the room's tools and nothing else: no terminal, no files, no web, no other MCP servers, no CLAUDE.md, no hooks."""
import json, os, shutil, signal, subprocess, tempfile, threading, time
from pathlib import Path

PLACES = ("~/.local/bin/claude", "~/.claude/local/claude", "/opt/homebrew/bin/claude", "/usr/local/bin/claude")


def program(): return os.environ.get("HARNESS_CLAUDE") or shutil.which("claude") or next((str(p) for p in (Path(x).expanduser() for x in PLACES) if p.exists()), None)


def command(model, system, url, usd, schema):
    c = [program(), "-p", "--output-format", "stream-json", "--verbose", "--model", model, "--system-prompt", system, "--max-budget-usd", f"{usd:.4f}", "--tools", "", "--strict-mcp-config", "--setting-sources", "", "--permission-mode", "dontAsk", "--no-session-persistence"]
    if url: c += ["--mcp-config", json.dumps({"mcpServers": {"room": {"type": "http", "url": url}}}), "--allowedTools", "mcp__room"]
    if schema: c += ["--json-schema", json.dumps(schema)]
    return c


def run(prompt, model, system, usd, url=None, schema=None, minutes=15, stopped=lambda: False, tell=lambda event: None):
    """Returns {"ok", "text", "data", "usd" (None if unknown), "why", "tokens"}"""
    out = {"ok": False, "text": "", "data": None, "usd": None, "why": "", "tokens": 0, "model": ""}; seen = {}; late = time.time() + minutes * 60; cut = []
    with tempfile.TemporaryDirectory() as empty:
        # the share is 85% of what was set aside, because Claude Code finishes the call in which it passes the limit
        p = subprocess.Popen(command(model, system, url, usd * .85, schema), cwd=empty, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, encoding="utf-8", start_new_session=True)
        errs = []; threading.Thread(target=lambda: errs.extend(p.stderr), daemon=True).start()

        def watch():
            while p.poll() is None:
                if stopped() or time.time() > late:
                    cut.append("stopped" if stopped() else "time")
                    for sig, wait in ((signal.SIGINT, 6), (signal.SIGKILL, 1)):
                        try: os.killpg(p.pid, sig); p.wait(wait); return
                        except subprocess.TimeoutExpired: pass
                        except ProcessLookupError: return
                time.sleep(.2)
        threading.Thread(target=watch, daemon=True).start()
        try: p.stdin.write(prompt); p.stdin.close()
        except OSError: pass
        for line in p.stdout:
            try: e = json.loads(line)
            except ValueError: continue
            if e.get("type") == "system" and e.get("subtype") == "init":
                out["model"] = e.get("model", ""); bad = [t for t in e.get("tools", []) if not t.startswith("mcp__room__") and t != "StructuredOutput"]
                if bad: cut.append("tools: " + ", ".join(bad)); os.killpg(p.pid, signal.SIGKILL); break
                if url and any(s.get("status") == "failed" for s in e.get("mcp_servers", [])): cut.append("The tools didn't connect."); os.killpg(p.pid, signal.SIGKILL); break
            elif e.get("type") == "assistant":
                m = e.get("message", {}); u = m.get("usage") or {}; seen[m.get("id")] = sum(u.get(k) or 0 for k in ("input_tokens", "cache_creation_input_tokens", "cache_read_input_tokens", "output_tokens")); out["tokens"] = sum(seen.values())
                for b in m.get("content", []):
                    if b.get("type") == "text" and b["text"].strip(): tell({"say": b["text"].strip()[:1500], "tokens": out["tokens"]})
            elif e.get("type") == "result":
                out.update(usd=e.get("total_cost_usd"), text=e.get("result") or "", data=e.get("structured_output"), ok=not e.get("is_error") and e.get("subtype") == "success")
                if not out["ok"]: out["why"] = {"error_max_budget_usd": "limit", "error_max_turns": "Too many steps."}.get(e.get("subtype"), out["text"][:400] or " ".join(map(str, e.get("errors") or [])) or str(e.get("subtype")))
        p.wait()
    if cut: out.update(ok=False, why={"stopped": "stopped", "time": f"Not done after {minutes} minutes."}.get(cut[0], "Claude had tools it shouldn't have (" + cut[0][7:] + "), so it was stopped." if cut[0].startswith("tools: ") else cut[0]))
    elif not out["ok"] and not out["why"]: out["why"] = ("".join(errs).strip() or f"Claude Code ended with code {p.returncode}.")[:400]
    return out
