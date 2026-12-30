#!/usr/bin/env python3
"""Record the model's thinking for the Beam Search and MCTS demo tabs. Needed once only.

Self-contained: it reads 7 frozen prompts (tools/tasks_ui/src/demo/prompts.json), asks the model each one
with thinking on, and saves the answers for the UI. It does not use runs/, .lm_cache, the indexes, any data
room or the solver code.

    python3 tools/search_demo.py            # records whatever is missing, then never needs to run again
    python3 tools/search_demo.py --force    # record everything again

The model address, key and name come from DEALROOM_BASE_URL, DEALROOM_API_KEY and DEALROOM_MODEL (or .env).
"""

from __future__ import annotations

import argparse
from concurrent.futures import ThreadPoolExecutor
import datetime as dt
import json
import os
from pathlib import Path
import re
import sys
import threading
import time
from typing import Any, Dict, Iterable, List, Tuple
import urllib.error
import urllib.request

ROOT = Path(__file__).resolve().parent.parent
UI = ROOT / "tools" / "tasks_ui"
PROMPTS = UI / "src" / "demo" / "prompts.json"
SAVED = UI / "public" / "demo-thinking.json"  # source of truth; `npm run build` copies it into dist/
SERVED = UI / "dist" / "demo-thinking.json"  # what the running UI reads now

_LOCK = threading.Lock()


def load_settings() -> Tuple[str, str, str]:
    env: Dict[str, str] = {}
    env_file = ROOT / ".env"
    if env_file.is_file():
        for line in env_file.read_text(encoding="utf-8").splitlines():
            m = re.match(r"\s*(?:export\s+)?([A-Z_]+)\s*=\s*(.*?)\s*$", line)
            if m:
                env[m.group(1)] = m.group(2).strip("\"'")
    env.update({k: v for k, v in os.environ.items() if k.startswith("DEALROOM_") and v})
    base = env.get("DEALROOM_BASE_URL", "").rstrip("/")
    if not base:
        sys.exit("DEALROOM_BASE_URL is not set. Add it to .env.")
    return base, env.get("DEALROOM_API_KEY", ""), env.get("DEALROOM_MODEL", "Qwen/Qwen3-32B-AWQ")


def read_stream(lines: Iterable[bytes]) -> Tuple[str, str, str]:
    """Collect a streamed chat reply. Returns (thinking, answer, finish_reason)."""
    thinking: List[str] = []
    text: List[str] = []
    finish = ""
    for raw in lines:
        line = raw.decode("utf-8", errors="replace").strip()
        if not line.startswith("data:"):
            continue
        data = line[5:].strip()
        if data == "[DONE]":
            break
        event = json.loads(data)
        if event.get("error"):
            raise RuntimeError(f"Server error: {event['error']}")
        for choice in event.get("choices") or []:
            delta = choice.get("delta") or {}
            thinking.append(delta.get("reasoning_content") or delta.get("reasoning") or "")
            text.append(delta.get("content") or "")
            finish = choice.get("finish_reason") or finish
    answer = "".join(text)
    # Some servers send thinking inline as <think>...</think>; some omit the opening tag.
    if "</think>" in answer:
        head, answer = answer.split("</think>", 1)
        thinking.append(head.replace("<think>", ""))
    elif answer.lstrip().startswith("<think>"):
        thinking.append(answer.replace("<think>", "", 1))
        answer = ""
    return "".join(thinking).strip(), answer.strip(), finish


def ask(base: str, key: str, model: str, messages: List[Dict[str, str]]) -> Dict[str, Any]:
    body = {
        "model": model,
        "messages": messages,
        "temperature": 0,
        "max_tokens": 6000,
        "stream": True,  # keeps the tunnel from timing out while the model thinks
        "chat_template_kwargs": {"enable_thinking": True},
    }
    headers = {"Content-Type": "application/json", "User-Agent": "dealroom-search-demo/1.0"}
    if key:
        headers["Authorization"] = f"Bearer {key}"
    req = urllib.request.Request(f"{base}/chat/completions", data=json.dumps(body).encode("utf-8"), headers=headers)
    started = time.monotonic()
    with urllib.request.urlopen(req, timeout=300) as resp:
        thinking, answer, finish = read_stream(resp)
    if not thinking:
        raise RuntimeError("the model returned no thinking")
    if finish != "stop" or not answer:
        raise RuntimeError(f"the reply was cut off (finish_reason={finish or 'none'})")
    return {"thinking": thinking, "answer": answer, "seconds": round(time.monotonic() - started, 1)}


def save(data: Dict[str, Any]) -> None:
    payload = json.dumps(data, ensure_ascii=False, indent=1)
    for path in (SAVED, SERVED):
        if path is SERVED and not path.parent.is_dir():
            continue
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(payload, encoding="utf-8")


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--force", action="store_true", help="record every step again")
    args = ap.parse_args()

    prompts = json.loads(PROMPTS.read_text(encoding="utf-8"))
    jobs = {f"{algo}-{i}": msgs for algo in ("beam", "mcts") for i, msgs in enumerate(prompts[algo])}
    data: Dict[str, Any] = {"steps": {}}
    if SAVED.is_file():
        data = json.loads(SAVED.read_text(encoding="utf-8"))
    todo = [k for k in jobs if args.force or k not in data["steps"]]
    if not todo:
        save(data)
        print(f"All {len(jobs)} steps are already saved in {SAVED.relative_to(ROOT)}. Nothing to run.")
        return 0

    base, key, model = load_settings()
    print(f"Recording {len(todo)} step(s) with thinking on, using {model}...", flush=True)

    def work(step: str) -> bool:
        for attempt in (1, 2):
            try:
                result = ask(base, key, model, jobs[step])
                break
            except Exception as exc:  # noqa: BLE001 - report and carry on with the other steps
                print(f"  {step}: {type(exc).__name__}: {exc}", flush=True)
                if attempt == 2 or (isinstance(exc, urllib.error.HTTPError) and exc.code < 500):
                    return False
        with _LOCK:
            data["model"] = model
            data["recorded_at"] = dt.datetime.now(dt.timezone.utc).isoformat()
            data["steps"][step] = result
            save(data)
        print(f"  {step}: saved ({result['seconds']}s)", flush=True)
        return True

    with ThreadPoolExecutor(max_workers=4) as pool:
        ok = list(pool.map(work, todo))
    if all(ok):
        print(f"Done. Saved in {SAVED.relative_to(ROOT)}. Reload the UI to see it.")
        return 0
    print(f"{ok.count(False)} step(s) failed. Run the same command again to record only those.")
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
