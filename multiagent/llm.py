"""Self-contained pure-stdlib OpenAI-compatible LLM client for `multiagent`.

Features:
- Loads repository `.env` without external packages
- Content-addressed disk cache + JSONL spend ledger
- Automatic `chat_template_kwargs: {"enable_thinking": False}` for custom vLLM
  Qwen3 endpoints (with HTTP 400 fallback) + `<think>...</think>` stripping
- `ScriptedModel` for $0 deterministic offline unit testing
"""

from __future__ import annotations

import datetime as dt
import hashlib
import json
import os
from pathlib import Path
import re
import threading
import time
from typing import Any, Dict, List, Optional, Sequence, Tuple
import urllib.error
import urllib.request

from multiagent.types import ChatMessage

REPO_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_CACHE_DIR = REPO_ROOT / ".lm_cache"
FIREWORKS_BASE_URL = "https://api.fireworks.ai/inference/v1"
DEEPSEEK_BASE_URL = "https://api.deepseek.com/v1"

_THINK_BLOCK_RE = re.compile(r"<think>.*?</think>\s*", re.DOTALL | re.IGNORECASE)
_THINK_UNCLOSED_RE = re.compile(r"<think>.*\Z", re.DOTALL | re.IGNORECASE)
_FENCE_RE = re.compile(r"```(?:json)?\s*(.*?)\s*```", re.DOTALL | re.IGNORECASE)
_DOTENV_LOADED = False
_LEDGER_LOCK = threading.Lock()


class BudgetLimitReached(RuntimeError):
    """Raised when cumulative spend reaches DEALROOM_BUDGET_USD."""


def load_dotenv(dotenv_path: Optional[Path] = None) -> None:
    """Load simple KEY=VALUE lines from `.env` into `os.environ` (non-overwriting)."""
    global _DOTENV_LOADED
    if _DOTENV_LOADED and dotenv_path is None:
        return
    path = dotenv_path or (REPO_ROOT / ".env")
    if path.is_file():
        for raw_line in path.read_text(encoding="utf-8", errors="replace").splitlines():
            line = raw_line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            k, v = line.split("=", 1)
            key = k.strip()
            val = v.strip().strip("'").strip('"')
            if key and key not in os.environ:
                os.environ[key] = val
    if dotenv_path is None:
        _DOTENV_LOADED = True


def strip_thinking(raw: str) -> str:
    """Remove `<think>...</think>` blocks emitted by reasoning models."""
    if not raw:
        return ""
    cleaned = _THINK_BLOCK_RE.sub("", raw)
    if "<think>" in cleaned.lower() and "</think>" not in cleaned.lower():
        cleaned = _THINK_UNCLOSED_RE.sub("", cleaned)
    return cleaned.strip()


def extract_json_dict(raw: str) -> Optional[Dict[str, Any]]:
    """Robustly parse a JSON object from model output (handling fences & thinking)."""
    visible = strip_thinking(raw)
    text = visible if visible else (raw or "").strip()
    if not text:
        return None

    candidates: List[str] = [text]
    for m in _FENCE_RE.finditer(text):
        candidates.insert(0, m.group(1).strip())
    start, end = text.find("{"), text.rfind("}")
    if start != -1 and end > start:
        candidates.append(text[start : end + 1])

    for cand in candidates:
        try:
            parsed = json.loads(cand)
            if isinstance(parsed, dict):
                return parsed
        except (ValueError, TypeError):
            continue
    return None


def resolve_endpoint_config(
    *,
    base_url: Optional[str] = None,
    model: Optional[str] = None,
    role: str = "solver",
) -> Tuple[str, str, str]:
    """Return `(base_url, api_key, model_name)` from args or environment."""
    load_dotenv()
    provider = os.environ.get("DEALROOM_PROVIDER", "fireworks").strip().lower()

    resolved_url = (
        (base_url or "").strip()
        or os.environ.get("DEALROOM_BASE_URL", "").strip()
        or (DEEPSEEK_BASE_URL if provider == "deepseek" else FIREWORKS_BASE_URL)
    ).rstrip("/")

    api_key = ""
    for var in (
        "DEALROOM_API_KEY",
        "FIREWORKS_API_KEY",
        "DEEPSEEK_API_KEY",
        "OPENAI_API_KEY",
        "OPENROUTER_API_KEY",
    ):
        val = os.environ.get(var, "").strip()
        if val:
            api_key = val
            break
    # Custom Colab / local vLLM tunnels often accept any dummy bearer token
    is_custom_vllm = not any(
        h in resolved_url.lower() for h in ("fireworks.ai", "deepseek.com", "openai.com", "openrouter.ai")
    )
    if not api_key and is_custom_vllm:
        api_key = "EMPTY"

    if model and model.strip():
        resolved_model = model.strip()
    elif role == "aux":
        resolved_model = (
            os.environ.get("DEALROOM_AUX_MODEL", "").strip()
            or os.environ.get("DEALROOM_MODEL", "").strip()
            or "accounts/fireworks/models/qwen3-30b-a3b"
        )
    elif role == "judge":
        resolved_model = (
            os.environ.get("DEALROOM_JUDGE_MODEL", "").strip()
            or os.environ.get("DEALROOM_MODEL", "").strip()
            or "accounts/fireworks/models/deepseek-r1"
        )
    else:
        resolved_model = (
            os.environ.get("DEALROOM_SOLVER_MODEL", "").strip()
            or os.environ.get("DEALROOM_MODEL", "").strip()
            or "accounts/fireworks/models/deepseek-v3"
        )

    return resolved_url, api_key, resolved_model


def _estimate_cost(model: str, prompt_tokens: int, completion_tokens: int) -> float:
    low = model.lower()
    if any(tag in low for tag in ("awq", "local", "ollama")) or "/" in low and low.startswith("qwen/"):
        return 0.0
    if "flash" in low or "30b" in low:
        in_r, out_r = 0.15, 0.60
    elif "r1" in low or "reasoner" in low:
        in_r, out_r = 0.55, 2.19
    else:
        in_r, out_r = 0.50, 1.50
    return (prompt_tokens * in_r + completion_tokens * out_r) / 1_000_000.0


class ChatModel:
    """Thread-safe pure-stdlib OpenAI-compatible chat model client."""

    def __init__(
        self,
        *,
        role: str = "solver",
        base_url: Optional[str] = None,
        model: Optional[str] = None,
        temperature: float = 0.0,
        max_tokens: int = 2200,
        timeout: float = 240.0,
        cache_dir: Optional[Path] = None,
        enable_thinking: bool = False,
    ) -> None:
        self.role = role
        self.base_url, self.api_key, self.model = resolve_endpoint_config(
            base_url=base_url,
            model=model,
            role=role,
        )
        self.temperature = float(temperature)
        self.max_tokens = int(max_tokens)
        self.timeout = float(timeout)
        self.cache_dir = Path(cache_dir) if cache_dir is not None else DEFAULT_CACHE_DIR
        self.enable_thinking = enable_thinking
        self.calls_made = 0
        self.cache_hits = 0
        self.cost_usd = 0.0
        self._lock = threading.Lock()

    def _cache_key(self, messages: Sequence[ChatMessage]) -> str:
        raw = json.dumps(
            {
                "ns": "multiagent_v1",
                "model": self.model,
                "temp": self.temperature,
                "max_tokens": self.max_tokens,
                "think": self.enable_thinking,
                "messages": list(messages),
            },
            sort_keys=True,
            ensure_ascii=False,
        )
        return hashlib.sha256(raw.encode("utf-8")).hexdigest()

    def _cache_path(self, key: str) -> Path:
        return self.cache_dir / "multiagent_responses" / key[:2] / f"{key}.json"

    def __call__(self, messages: List[ChatMessage]) -> str:
        key = self._cache_key(messages)
        cpath = self._cache_path(key)
        if cpath.is_file():
            try:
                cached = json.loads(cpath.read_text(encoding="utf-8"))
                if isinstance(cached.get("text"), str):
                    with self._lock:
                        self.cache_hits += 1
                    return cached["text"]
            except (OSError, ValueError):
                pass

        if not self.api_key:
            raise RuntimeError("No LLM API key configured in environment or .env")

        budget_raw = os.environ.get("DEALROOM_BUDGET_USD", "").strip()
        if budget_raw:
            try:
                cap = float(budget_raw)
                if cap > 0 and self.cost_usd >= cap:
                    raise BudgetLimitReached(f"Multi-agent session reached budget cap ${cap:.2f}")
            except ValueError:
                pass

        url = f"{self.base_url}/chat/completions"
        body: Dict[str, Any] = {
            "model": self.model,
            "messages": [{"role": m.get("role", "user"), "content": m.get("content", "")} for m in messages],
            "temperature": self.temperature,
            "max_tokens": self.max_tokens,
        }
        is_custom_vllm = not any(
            h in self.base_url.lower() for h in ("fireworks.ai", "deepseek.com", "openai.com", "openrouter.ai")
        )
        if not self.enable_thinking:
            if "fireworks.ai" in self.base_url.lower():
                body["reasoning_effort"] = "none"
            elif is_custom_vllm and "qwen3" in self.model.lower():
                body["chat_template_kwargs"] = {"enable_thinking": False}

        def _post(payload: Dict[str, Any]) -> Dict[str, Any]:
            req = urllib.request.Request(
                url,
                data=json.dumps(payload).encode("utf-8"),
                headers={
                    "Authorization": f"Bearer {self.api_key}",
                    "Content-Type": "application/json",
                    "User-Agent": "dealroom-multiagent/1.0",
                },
                method="POST",
            )
            with urllib.request.urlopen(req, timeout=self.timeout) as resp:
                return json.loads(resp.read().decode("utf-8", errors="replace"))

        t0 = time.monotonic()
        try:
            data = _post(body)
        except urllib.error.HTTPError as exc:
            err_txt = ""
            try:
                err_txt = exc.read().decode("utf-8", errors="replace")[:400]
            except OSError:
                pass
            if exc.code == 400 and ("chat_template_kwargs" in body or "reasoning_effort" in body):
                clean_body = {k: v for k, v in body.items() if k not in ("chat_template_kwargs", "reasoning_effort")}
                try:
                    data = _post(clean_body)
                except urllib.error.HTTPError as exc2:
                    err2 = ""
                    try:
                        err2 = exc2.read().decode("utf-8", errors="replace")[:400]
                    except OSError:
                        pass
                    raise RuntimeError(f"LLM HTTP {exc2.code} from {url}: {err2 or err_txt}") from exc2
            else:
                raise RuntimeError(f"LLM HTTP {exc.code} from {url}: {err_txt}") from exc
        except urllib.error.URLError as exc:
            raise RuntimeError(f"LLM network error calling {url}: {exc.reason}") from exc
        elapsed = time.monotonic() - t0

        choices = data.get("choices") or []
        msg = (choices[0].get("message") if choices else None) or {}
        raw_text = str(msg.get("content") or "")
        text = strip_thinking(raw_text) or raw_text

        usage = data.get("usage") or {}
        p_tok = int(usage.get("prompt_tokens") or 0)
        c_tok = int(usage.get("completion_tokens") or 0)
        call_cost = _estimate_cost(self.model, p_tok, c_tok)

        with self._lock:
            self.calls_made += 1
            self.cost_usd += call_cost

        try:
            cpath.parent.mkdir(parents=True, exist_ok=True)
            tmp = cpath.with_suffix(".tmp")
            tmp.write_text(
                json.dumps(
                    {
                        "model": self.model,
                        "text": text,
                        "prompt_tokens": p_tok,
                        "completion_tokens": c_tok,
                        "cost_usd": call_cost,
                        "elapsed_s": round(elapsed, 3),
                        "cached_at": dt.datetime.now(dt.timezone.utc).isoformat(),
                    },
                    ensure_ascii=False,
                ),
                encoding="utf-8",
            )
            tmp.replace(cpath)
            with _LEDGER_LOCK:
                ledger = self.cache_dir / "multiagent_ledger.jsonl"
                with ledger.open("a", encoding="utf-8") as fh:
                    fh.write(
                        json.dumps(
                            {
                                "ts": dt.datetime.now(dt.timezone.utc).isoformat(),
                                "role": self.role,
                                "model": self.model,
                                "prompt_tokens": p_tok,
                                "completion_tokens": c_tok,
                                "cost_usd": call_cost,
                                "elapsed_s": round(elapsed, 3),
                            }
                        )
                        + "\n"
                    )
        except OSError:
            pass

        return text


class ScriptedModel:
    """Deterministic $0 scripted model for offline unit testing."""

    def __init__(self, responses: Sequence[str]) -> None:
        self._responses = list(responses)
        self.calls: List[List[ChatMessage]] = []
        self._idx = 0

    def __call__(self, messages: List[ChatMessage]) -> str:
        self.calls.append(list(messages))
        if self._idx >= len(self._responses):
            return json.dumps({"action": "finish_workstream", "summary": "Script completed."})
        reply = self._responses[self._idx]
        self._idx += 1
        return reply
