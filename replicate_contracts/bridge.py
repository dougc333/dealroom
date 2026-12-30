#!/usr/bin/env python3
"""Answers in OpenAI's format on 127.0.0.1, so the author's code runs unchanged.
LLM calls go to DeepSeek on Hyperbolic (costs money). Embeddings are made on this computer (free).
Every answer is saved, so a second start pays only for what is missing. Spending stops at LIMIT dollars, over all runs together.
The key comes from HYPERBOLIC_API_KEY. It is never printed or saved."""
import base64, hashlib, json, os, re, struct, sys, threading, time, urllib.error, urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from jsonschema import Draft202012Validator, FormatChecker

HERE = Path(__file__).resolve().parent
KEEP = Path(os.environ.get("KEEP", HERE / "results")); KEEP.mkdir(parents=True, exist_ok=True)
URL = os.environ.get("HYPERBOLIC_URL", "https://api.hyperbolic.ai/inference/v1")
KEY = os.environ.get("HYPERBOLIC_API_KEY", "").strip()
MODEL, IN, OUT = "deepseek-v4-flash-0731", 0.06, 0.18            # dollars per million tokens, October 2026
LIMIT, PORT, RUN = float(os.environ.get("LIMIT", "1")), int(os.environ.get("PORT", "8899")), os.environ.get("RUN", "1")
EMBED = os.environ.get("EMBED_MODEL", "Qwen/Qwen3-Embedding-0.6B")  # 1024 numbers per text, like the author's index
MAX_TOKENS = 12000
if not 0 < LIMIT <= 5: sys.exit("LIMIT must be between 0 and 5 dollars.")

lock, gate, making = threading.Lock(), threading.Semaphore(8), threading.Lock()
answers, ledger = KEEP / "answers.jsonl", KEEP / "spent.json"
have = {}
if answers.exists():
    for line in answers.read_text(encoding="utf-8").splitlines():
        try: x = json.loads(line); have[x["key"]] = x["message"]
        except ValueError: pass                                   # a line cut off by a stop
spent = {"dollars": 0.0, "calls": 0, "input": 0, "output": 0, **(json.loads(ledger.read_text()) if ledger.exists() else {})}
held = 0.0


class Refused(Exception):
    def __init__(self, code, text): super().__init__(text); self.code = code


def upstream(messages, tools):
    """One paid call. The worst possible price is set aside first, so parallel calls can't pass the limit together."""
    global held
    if not KEY: raise Refused(401, "HYPERBOLIC_API_KEY is not set.")
    body = {"model": MODEL, "messages": messages, "temperature": 0, "max_tokens": MAX_TOKENS, **({"tools": tools} if tools else {})}
    worst = (len(json.dumps(body)) / 3 * IN + MAX_TOKENS * OUT) / 1e6
    with lock:
        if spent["dollars"] + held + worst > LIMIT: raise Refused(402, f"The limit of ${LIMIT:.2f} is reached (${spent['dollars']:.3f} spent).")
        held += worst
    try:
        with gate:
            for wait in (5, 20, 60, None):
                req = urllib.request.Request(URL + "/chat/completions", json.dumps(body).encode(), {"Content-Type": "application/json", "Authorization": "Bearer " + KEY})
                try:
                    with urllib.request.urlopen(req, timeout=280) as r: got = json.loads(r.read())
                    break
                except urllib.error.HTTPError as e:
                    text = e.read().decode(errors="replace")[:300].replace(KEY, "***")
                    if e.code in (401, 402, 403) or wait is None or (e.code < 500 and e.code not in (408, 409, 429)): raise Refused(e.code if e.code in (401, 402, 403) else 422, f"Hyperbolic says {e.code}: {text}") from None
                except (OSError, ValueError):
                    if wait is None: raise Refused(422, "Hyperbolic doesn't answer.") from None
                time.sleep(wait)
        u = got.get("usage") or {}
        with lock:
            spent["dollars"] += (u.get("prompt_tokens", 0) * IN + u.get("completion_tokens", 0) * OUT) / 1e6
            spent["calls"] += 1; spent["input"] += u.get("prompt_tokens", 0); spent["output"] += u.get("completion_tokens", 0)
            tmp = ledger.with_suffix(".tmp"); tmp.write_text(json.dumps(spent)); os.replace(tmp, ledger)
        return got["choices"][0]["message"], u
    finally:
        with lock: held -= worst


def plain(content):
    return content if isinstance(content, str) or content is None else "\n".join(p.get("text", "") for p in content if isinstance(p, dict))


def as_json(text, check):
    """(the JSON in the text, None) or (None, what is wrong with it)."""
    text = re.sub(r"(?s)<think>.*?</think>", "", text or ""); start = text.find("{")
    if start < 0: return None, "there is no JSON object"
    try: x, _ = json.JSONDecoder().raw_decode(text[start:])
    except ValueError as e: return None, f"it is not valid JSON ({e})"
    wrong = next(iter(check.iter_errors(x)), None)
    return (x, None) if wrong is None else (None, f"{'/'.join(map(str, wrong.absolute_path)) or 'the object'}: {wrong.message[:200]}")


def answer(messages, tools, schema, salt):
    messages = [{**m, "role": "system" if m["role"] == "developer" else m["role"], "content": plain(m.get("content"))} for m in messages]
    tools = [{"type": "function", "function": {k: v for k, v in t["function"].items() if k != "strict"}} for t in tools or []]
    if schema:
        rule = ("\n\nWhen you need no more tools, your last reply" if tools else "\n\nYour reply") + " must be one JSON object that follows this JSON schema, and nothing else:\n" + json.dumps(schema)
        if messages[0]["role"] == "system": messages[0]["content"] += rule
        else: messages.insert(0, {"role": "system", "content": rule.strip()})
    key = hashlib.sha256(json.dumps([MODEL, messages, tools, salt], sort_keys=True).encode()).hexdigest()
    if key in have: return have[key], {}
    check, talk, total = Draft202012Validator(schema, format_checker=FormatChecker()) if schema else None, list(messages), {}
    for _ in range(3):
        m, u = upstream(talk, tools)
        for k in ("prompt_tokens", "completion_tokens"): total[k] = total.get(k, 0) + u.get(k, 0)
        out = {"role": "assistant", "content": m.get("content") or ""}
        if m.get("tool_calls"): out["tool_calls"] = m["tool_calls"]; break
        if not check: break
        x, wrong = as_json(out["content"], check)
        if wrong is None: out["content"] = json.dumps(x, ensure_ascii=False); break
        talk = messages + [{"role": "assistant", "content": out["content"][:4000] or "(empty)"}, {"role": "user", "content": f"That can't be used: {wrong}. Reply again with only the JSON object."}]
    else: raise Refused(422, f"Three answers were not usable: {wrong}")
    with lock:
        have[key] = out
        with answers.open("a", encoding="utf-8") as f: f.write(json.dumps({"key": key, "message": out}, ensure_ascii=False) + "\n")
    return out, total


embedder = None
def embed(texts):
    global embedder
    with making:
        if EMBED == "test":                                       # words into 1024 boxes: only to test the plumbing
            rows = []
            for t in texts:
                v = [0.0] * 1024
                for w in re.findall(r"\w+", t.lower()): v[int(hashlib.md5(w.encode()).hexdigest(), 16) % 1024] += 1
                n = sum(x * x for x in v) ** 0.5 or 1; rows.append([x / n for x in v])
            return rows
        if embedder is None:
            from sentence_transformers import SentenceTransformer
            embedder = SentenceTransformer(EMBED); embedder.max_seq_length = 2048
        question = len(texts) == 1 and len(texts[0]) < 400        # the author embeds questions one by one, contracts in batches
        return embedder.encode(texts, batch_size=4, normalize_embeddings=True, **({"prompt_name": "query"} if question else {})).tolist()


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    def log_message(self, *a): pass

    def reply(self, code, x):
        b = json.dumps(x).encode(); self.send_response(code); self.send_header("Content-Type", "application/json"); self.send_header("Content-Length", str(len(b)))
        if code >= 400: self.send_header("x-should-retry", "false")
        self.end_headers(); self.wfile.write(b)

    def do_GET(self): self.reply(200, {"ok": "contract bridge", "limit": LIMIT, "run": RUN, **spent})

    def do_POST(self):
        try:
            q = json.loads(self.rfile.read(int(self.headers.get("Content-Length", 0)))); now = int(time.time())
            if self.path == "/v1/embeddings":
                texts = [q["input"]] if isinstance(q["input"], str) else q["input"]; rows = embed(texts)
                pack = (lambda v: base64.b64encode(struct.pack(f"<{len(v)}f", *v)).decode()) if q.get("encoding_format") == "base64" else list
                return self.reply(200, {"object": "list", "model": q["model"], "data": [{"object": "embedding", "index": i, "embedding": pack(v)} for i, v in enumerate(rows)], "usage": {"prompt_tokens": 0, "total_tokens": 0}})
            if q.get("stream"): raise Refused(400, "This bridge doesn't stream.")
            if self.path == "/v1/responses":
                said = q["input"] if isinstance(q["input"], list) else [{"role": "user", "content": q["input"]}]
                m, u = answer([{"role": "system", "content": q["instructions"]}] + said, None, q["text"]["format"]["schema"], "")
                i, o = u.get("prompt_tokens", 0), u.get("completion_tokens", 0)
                return self.reply(200, {"id": f"resp_{now}", "object": "response", "created_at": now, "status": "completed", "model": MODEL, "parallel_tool_calls": False, "tool_choice": "none", "tools": [],
                    "output": [{"type": "message", "id": f"msg_{now}", "role": "assistant", "status": "completed", "content": [{"type": "output_text", "text": m["content"], "annotations": []}]}],
                    "usage": {"input_tokens": i, "input_tokens_details": {"cached_tokens": 0}, "output_tokens": o, "output_tokens_details": {"reasoning_tokens": 0}, "total_tokens": i + o}})
            if self.path == "/v1/chat/completions":
                m, u = answer(q["messages"], q.get("tools"), ((q.get("response_format") or {}).get("json_schema") or {}).get("schema"), RUN)
                i, o = u.get("prompt_tokens", 0), u.get("completion_tokens", 0)
                return self.reply(200, {"id": f"chat-{now}", "object": "chat.completion", "created": now, "model": MODEL, "choices": [{"index": 0, "message": m, "finish_reason": "tool_calls" if m.get("tool_calls") else "stop"}], "usage": {"prompt_tokens": i, "completion_tokens": o, "total_tokens": i + o}})
            raise Refused(404, "Unknown path.")
        except Refused as e: self.reply(e.code, {"error": {"message": str(e), "type": "bridge", "code": e.code}})
        except BrokenPipeError: pass
        except Exception as e: self.reply(422, {"error": {"message": f"{type(e).__name__}: {e}".replace(KEY or "\0", "***"), "type": "bridge", "code": 422}})


if __name__ == "__main__": ThreadingHTTPServer(("127.0.0.1", PORT), Handler).serve_forever()
