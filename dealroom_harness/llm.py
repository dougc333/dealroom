"""Pure-stdlib LLM client with content-addressed caching, cost ledger, and budget cap.

Ported from cs329z_hw1/llm.py for pure Python 3.9+ stdlib (no httpx / openai).
"""

from __future__ import annotations

import argparse
import copy
import datetime as dt
import hashlib
import json
import os
import re
import threading
import time
import urllib.error
import urllib.request
from collections import defaultdict
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Sequence, Tuple

from dealroom_harness.types import Message

REPO_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_CACHE_DIR = REPO_ROOT / ".lm_cache"
FIREWORKS_BASE_URL = "https://api.fireworks.ai/inference/v1"
DEEPSEEK_BASE_URL = "https://api.deepseek.com/v1"
DEFAULT_BASE_URL = FIREWORKS_BASE_URL
DEFAULT_MODEL = "accounts/fireworks/models/deepseek-v3"
ROLE_NAMES = ("grading", "solver", "aux", "judge")

PROVIDER_PRESETS: Dict[str, Dict[str, Any]] = {
    "fireworks": {
        "base_url": FIREWORKS_BASE_URL,
        "api_key_env": "FIREWORKS_API_KEY",
        "models": {
            "grading": "accounts/fireworks/models/deepseek-v3",
            "solver": "accounts/fireworks/models/deepseek-v3",
            "aux": "accounts/fireworks/models/qwen3-30b-a3b",
            "judge": "accounts/fireworks/models/deepseek-r1",
        },
    },
    "deepseek": {
        "base_url": DEEPSEEK_BASE_URL,
        "api_key_env": "DEEPSEEK_API_KEY",
        "models": {
            "grading": "deepseek-chat",
            "solver": "deepseek-chat",
            "aux": "deepseek-chat",
            "judge": "deepseek-reasoner",
        },
    },
}
ROLE_DEFAULT_MODELS: Dict[str, str] = PROVIDER_PRESETS["fireworks"]["models"]

# Fallback USD per 1M tokens (input, output) when provider usage lacks explicit `cost`.
_MODEL_PRICING_PER_1M: List[Tuple[str, Tuple[float, float]]] = [
    ("qwen/qwen3-32b-awq", (0.0, 0.0)),
    ("qwen/qwen3-14b-awq", (0.0, 0.0)),
    ("qwen/qwen3-30b-a3b", (0.0, 0.0)),
    ("deepseek-v4-flash-0731", (0.06, 0.18)),  # Hyperbolic, October 21, 2026
    ("accounts/fireworks/models/deepseek-v4p1-flash", (0.15, 0.60)),
    ("accounts/fireworks/models/glm-5p3-flash", (0.15, 0.60)),
    ("accounts/fireworks/models/qwen4-max", (0.50, 1.50)),
    ("accounts/fireworks/models/qwen3p8-max", (0.50, 1.50)),
    ("accounts/fireworks/models/kimi-k3", (0.50, 1.50)),
    ("accounts/fireworks/models/qwen3-30b-a3b", (0.15, 0.60)),
    ("accounts/fireworks/models/qwen3-32b", (0.20, 0.60)),
    ("accounts/fireworks/models/qwen3-235b-a22b", (0.22, 0.88)),
    ("accounts/fireworks/models/deepseek-v3p1", (0.56, 1.68)),
    ("accounts/fireworks/models/deepseek-v3", (0.90, 0.90)),
    ("accounts/fireworks/models/deepseek-r1-basic", (0.55, 2.19)),
    ("accounts/fireworks/models/deepseek-r1-0528", (1.35, 5.40)),
    ("accounts/fireworks/models/deepseek-r1", (3.00, 8.00)),
    ("accounts/fireworks/models/llama-v3p3-70b-instruct", (0.90, 0.90)),
    ("deepseek-reasoner", (0.55, 2.19)),
    ("deepseek-chat", (0.27, 1.10)),
    ("deepseek/deepseek-chat", (0.27, 1.10)),
    ("deepseek/deepseek-r1", (0.55, 2.19)),
    ("openai/gpt-4.1-nano", (0.10, 0.40)),
    ("openai/gpt-4.1-mini", (0.40, 1.60)),
    ("openai/gpt-4.1", (2.00, 8.00)),
    ("openai/gpt-4o-mini", (0.15, 0.60)),
    ("openai/gpt-4o", (2.50, 10.00)),
    ("anthropic/claude-sonnet-4", (3.00, 15.00)),
    ("anthropic/claude-3.5-haiku", (0.80, 4.00)),
    ("google/gemini-2.5-flash", (0.15, 0.60)),
    ("google/gemini-2.5-pro", (1.25, 10.00)),
]


class BudgetExceeded(RuntimeError):
    """Raised before making an uncached LLM call when spend reaches DEALROOM_BUDGET_USD."""


class ScriptExhausted(RuntimeError):
    """Raised when ScriptedLM runs out of scripted replies."""


class OutputTruncated(RuntimeError):
    """Raised when an LLM response stops because finish_reason == 'length'."""

    def __init__(
        self,
        text: str,
        *,
        model: str,
        max_tokens: int,
        output_tokens: int,
        reasoning_tokens: int = 0,
    ) -> None:
        self.text = text
        self.model = model
        self.max_tokens = max_tokens
        self.output_tokens = output_tokens
        self.reasoning_tokens = reasoning_tokens
        super().__init__(
            f"Output truncated (model={model}, max_tokens={max_tokens}, "
            f"output_tokens={output_tokens}, reasoning_tokens={reasoning_tokens})"
        )


def _load_dotenv(env_path: Optional[Path] = None) -> None:
    """Minimal stdlib .env loader (never overrides already-set env vars)."""
    path = env_path or (REPO_ROOT / ".env")
    if not path.is_file():
        return
    try:
        raw = path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return
    for line in raw.splitlines():
        s = line.strip()
        if not s or s.startswith("#") or "=" not in s:
            continue
        if s.startswith("export "):
            s = s[len("export ") :].strip()
        key, val = s.split("=", 1)
        key = key.strip()
        val = val.strip()
        if len(val) >= 2 and val[0] == val[-1] and val[0] in ("'", '"'):
            val = val[1:-1]
        if key and key not in os.environ:
            os.environ[key] = val


def _resolve_provider() -> str:
    _load_dotenv()
    explicit = os.environ.get("DEALROOM_PROVIDER", "").strip().lower()
    if explicit in PROVIDER_PRESETS:
        return explicit
    if os.environ.get("FIREWORKS_API_KEY", "").strip():
        return "fireworks"
    if os.environ.get("DEEPSEEK_API_KEY", "").strip():
        return "deepseek"
    return "fireworks"


def _resolve_model(role_or_model: Optional[str]) -> str:
    _load_dotenv()
    provider = _resolve_provider()
    preset_models = PROVIDER_PRESETS[provider]["models"]
    if role_or_model:
        low = role_or_model.strip().lower()
        if low in ROLE_NAMES:
            role_env = os.environ.get(f"DEALROOM_{low.upper()}_MODEL", "").strip()
            if role_env:
                return role_env
            generic_env = (
                os.environ.get("DEALROOM_MODEL", "").strip()
                or os.environ.get("FIREWORKS_MODEL", "").strip()
                or os.environ.get("DEEPSEEK_MODEL", "").strip()
                or os.environ.get("OPENROUTER_MODEL", "").strip()
            )
            if generic_env:
                return generic_env
            return preset_models.get(low, DEFAULT_MODEL)
        else:
            return role_or_model.strip()
    return (
        os.environ.get("DEALROOM_MODEL", "").strip()
        or os.environ.get("FIREWORKS_MODEL", "").strip()
        or os.environ.get("DEEPSEEK_MODEL", "").strip()
        or os.environ.get("OPENROUTER_MODEL", "").strip()
        or preset_models["solver"]
    )


def _resolve_api_key() -> str:
    _load_dotenv()
    if "hyperbolic" in _resolve_base_url():  # its own key only: never send another provider's key there
        return os.environ.get("HYPERBOLIC_API_KEY", "").strip()
    provider = _resolve_provider()
    preferred = PROVIDER_PRESETS[provider]["api_key_env"]
    for var in (
        preferred,
        "DEALROOM_API_KEY",
        "FIREWORKS_API_KEY",
        "DEEPSEEK_API_KEY",
        "OPENROUTER_API_KEY",
        "OPEN_ROUTER_KEY",
        "OPENAI_API_KEY",
    ):
        val = os.environ.get(var, "").strip()
        if val:
            return val
    return ""


def _resolve_base_url() -> str:
    _load_dotenv()
    provider = _resolve_provider()
    explicit = os.environ.get("DEALROOM_BASE_URL", "").strip()
    if explicit:
        return explicit.rstrip("/")
    if provider == "deepseek":
        return (os.environ.get("DEEPSEEK_BASE_URL", "").strip() or DEEPSEEK_BASE_URL).rstrip("/")
    return (
        os.environ.get("FIREWORKS_BASE_URL", "").strip()
        or os.environ.get("OPENROUTER_BASE_URL", "").strip()
        or PROVIDER_PRESETS[provider]["base_url"]
    ).rstrip("/")


def _resolve_budget_usd() -> Optional[float]:
    _load_dotenv()
    raw = os.environ.get("DEALROOM_BUDGET_USD", "").strip()
    if not raw:
        return None
    try:
        return float(raw)
    except ValueError:
        return None


def _estimate_cost_usd(
    model: str,
    prompt_tokens: int,
    completion_tokens: int,
    usage: Optional[Dict[str, Any]] = None,
) -> float:
    if usage:
        explicit = usage.get("cost")
        if isinstance(explicit, (int, float)) and not isinstance(explicit, bool):
            return float(explicit)
    low = model.lower()
    in_rate, out_rate = 0.50, 1.50
    for prefix, rates in _MODEL_PRICING_PER_1M:
        if low.startswith(prefix):
            in_rate, out_rate = rates
            break
    return (prompt_tokens * in_rate + completion_tokens * out_rate) / 1_000_000.0


def _cache_key(
    *,
    model: str,
    temperature: float,
    max_tokens: int,
    messages: Sequence[Message],
    reasoning_effort: Optional[str] = None,
) -> str:
    payload: Dict[str, Any] = {
        "model": model,
        "temperature": float(temperature),
        "max_tokens": int(max_tokens),
        "messages": [{"role": m.get("role", ""), "content": m.get("content", "")} for m in messages],
    }
    if reasoning_effort:
        payload["reasoning_effort"] = str(reasoning_effort)
    encoded = json.dumps(payload, sort_keys=True, ensure_ascii=False, separators=(",", ":")).encode(
        "utf-8"
    )
    return hashlib.sha256(encoded).hexdigest()


def _ledger_path(cache_dir: Optional[Path] = None) -> Path:
    return Path(cache_dir or DEFAULT_CACHE_DIR) / "ledger.jsonl"


def ledger_total_usd(cache_dir: Optional[Path] = None) -> float:
    path = _ledger_path(cache_dir)
    if not path.is_file():
        return 0.0
    total = 0.0
    try:
        with path.open("r", encoding="utf-8", errors="replace") as fh:
            for line in fh:
                line = line.strip()
                if not line:
                    continue
                try:
                    rec = json.loads(line)
                    total += float(rec.get("cost_usd", 0.0) or 0.0)
                except (ValueError, TypeError):
                    continue
    except OSError:
        return 0.0
    return total


_LEDGER_LOCK = threading.Lock()
_THINK_BLOCK_RE = re.compile(r"<think>(.*?)</think>", re.DOTALL | re.IGNORECASE)
_OPEN_THINK_RE = re.compile(r"<think>(.*)$", re.DOTALL | re.IGNORECASE)


def split_thinking(text: str) -> Tuple[str, str]:
    """Split `<think>...</think>` blocks from a model reply into `(thinking, visible)`.

    Handles both closed `<think>...</think>` tags and unclosed `<think>...` (e.g., on truncation).
    """
    if not text or "<think>" not in text.lower():
        return "", text or ""
    thoughts: List[str] = []
    for m in _THINK_BLOCK_RE.finditer(text):
        chunk = m.group(1).strip()
        if chunk:
            thoughts.append(chunk)
    visible = _THINK_BLOCK_RE.sub("", text)
    # Handle truncated unclosed <think>...
    open_m = _OPEN_THINK_RE.search(visible)
    if open_m:
        chunk = open_m.group(1).strip()
        if chunk:
            thoughts.append(chunk)
        visible = visible[: open_m.start()]
    return "\n\n".join(thoughts).strip(), visible.strip()


def _append_ledger(cache_dir: Path, entry: Dict[str, Any]) -> None:
    path = _ledger_path(cache_dir)
    path.parent.mkdir(parents=True, exist_ok=True)
    line = json.dumps(entry, ensure_ascii=False) + "\n"
    with _LEDGER_LOCK:
        with path.open("a", encoding="utf-8") as fh:
            fh.write(line)


class ScriptedLM:
    """Offline deterministic stand-in for LM used by $0 unit tests."""

    def __init__(self, replies: Sequence[Any]) -> None:
        self._replies: List[Any] = list(replies)
        self._idx = 0
        self.calls: List[List[Message]] = []

    @property
    def remaining(self) -> int:
        return max(0, len(self._replies) - self._idx)

    def __call__(self, messages: List[Message]) -> str:
        self.calls.append(copy.deepcopy(list(messages)))
        if self._idx >= len(self._replies):
            raise ScriptExhausted(
                f"ScriptedLM exhausted after {len(self._replies)} reply(s) "
                f"(call #{len(self.calls)})"
            )
        item = self._replies[self._idx]
        self._idx += 1
        if isinstance(item, BaseException):
            raise item
        if isinstance(item, type) and issubclass(item, BaseException):
            raise item()
        if callable(item):
            return str(item(messages))
        return str(item)


class LM:
    """Cached, budget-capped OpenAI-compatible chat-completions client (pure stdlib)."""

    def __init__(
        self,
        role_or_model: Optional[str] = None,
        *,
        temperature: float = 0.0,
        max_tokens: int = 4096,
        cache_dir: Optional[Path] = None,
        tag: str = "",
        run_id: str = "",
        timeout: float = 300.0,
        reasoning_effort: Optional[str] = None,
    ) -> None:
        self.role_or_model = role_or_model
        self.model = _resolve_model(role_or_model)
        self.temperature = float(temperature)
        self.max_tokens = int(max_tokens)
        self.cache_dir = Path(cache_dir) if cache_dir is not None else DEFAULT_CACHE_DIR
        self.tag = tag
        self.run_id = run_id
        self.timeout = float(timeout)
        self.reasoning_effort = (reasoning_effort or "").strip() or None
        self.last_cached: bool = False
        self.last_cost_usd: float = 0.0  # of the last call; 0 when the reply came from the cache

    def with_reasoning_effort(self, reasoning_effort: Optional[str]) -> "LM":
        """Return a shallow clone of this LM with an overridden reasoning_effort."""
        return LM(
            self.model,
            temperature=self.temperature,
            max_tokens=self.max_tokens,
            cache_dir=self.cache_dir,
            tag=self.tag,
            run_id=self.run_id,
            timeout=self.timeout,
            reasoning_effort=reasoning_effort,
        )

    def _response_cache_path(self, key: str) -> Path:
        return self.cache_dir / "responses" / key[:2] / f"{key}.json"

    def _read_cache(self, key: str) -> Optional[str]:
        path = self._response_cache_path(key)
        if not path.is_file():
            return None
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return None
        text = data.get("text")
        if not isinstance(text, str):
            return None
        # Ignore stale cache entries where <think> consumed 100% of output with zero visible reply
        _th, vis = split_thinking(text)
        if _th and not vis.strip():
            return None
        return text

    def _write_cache(
        self,
        key: str,
        text: str,
        *,
        prompt_tokens: int,
        completion_tokens: int,
        reasoning_tokens: int,
        cost_usd: float,
        thinking: str = "",
    ) -> None:
        path = self._response_cache_path(key)
        path.parent.mkdir(parents=True, exist_ok=True)
        payload = {
            "model": self.model,
            "temperature": self.temperature,
            "max_tokens": self.max_tokens,
            "tag": self.tag,
            "text": text,
            "thinking": thinking,
            "prompt_tokens": prompt_tokens,
            "completion_tokens": completion_tokens,
            "reasoning_tokens": reasoning_tokens,
            "cost_usd": cost_usd,
            "cached_at": dt.datetime.now(dt.timezone.utc).isoformat(),
        }
        tmp = path.with_suffix(".json.tmp")
        tmp.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
        tmp.replace(path)

    def _post_completion(self, messages: Sequence[Message]) -> Dict[str, Any]:
        api_key = _resolve_api_key()
        if not api_key:
            raise RuntimeError(
                "No LLM API key found. Set HYPERBOLIC_API_KEY (for Hyperbolic), DEALROOM_API_KEY, OPENROUTER_API_KEY, "
                "OPEN_ROUTER_KEY, or OPENAI_API_KEY (or add it to a .env file in the repository root)."
            )
        base_url = _resolve_base_url()
        url = f"{base_url}/chat/completions"
        body: Dict[str, Any] = {
            "model": self.model,
            "messages": [{"role": m.get("role", "user"), "content": m.get("content", "")} for m in messages],
            "temperature": self.temperature,
            "max_tokens": self.max_tokens,
        }
        if self.reasoning_effort:
            body["reasoning_effort"] = self.reasoning_effort

        # vLLM serving Qwen3 enables <think> by default (burning 40-110s & max_tokens on JSON extraction/judging)
        # unless chat_template_kwargs.enable_thinking is explicitly disabled.
        enable_thinking_env = os.environ.get("DEALROOM_ENABLE_THINKING", "").strip().lower()
        is_vllm_custom = not any(h in base_url.lower() for h in ("fireworks.ai", "deepseek.com", "openrouter.ai", "openai.com"))
        if (
            "qwen3" in self.model.lower()
            and is_vllm_custom
            and enable_thinking_env not in ("1", "true", "yes", "on")
        ):
            body["chat_template_kwargs"] = {"enable_thinking": False}

        def _send(payload: Dict[str, Any]) -> str:
            req = urllib.request.Request(
                url,
                data=json.dumps(payload).encode("utf-8"),
                headers={
                    "Authorization": f"Bearer {api_key}",
                    "Content-Type": "application/json",
                    "User-Agent": "dealroom-harness/1.0",
                },
                method="POST",
            )
            with urllib.request.urlopen(req, timeout=self.timeout) as resp:
                return resp.read().decode("utf-8", errors="replace")

        try:
            raw = _send(body)
        except urllib.error.HTTPError as exc:
            err_body = ""
            try:
                err_body = exc.read().decode("utf-8", errors="replace")[:500]
            except OSError:
                pass
            if exc.code == 400 and ("chat_template_kwargs" in body or "reasoning_effort" in body):
                fallback_body = {k: v for k, v in body.items() if k not in ("chat_template_kwargs", "reasoning_effort")}
                try:
                    raw = _send(fallback_body)
                except Exception:
                    raise RuntimeError(f"LLM HTTP {exc.code} from {url}: {err_body}") from exc
            else:
                raise RuntimeError(f"LLM HTTP {exc.code} from {url}: {err_body}") from exc
        except urllib.error.URLError as exc:
            raise RuntimeError(f"LLM network error calling {url}: {exc.reason}") from exc
        try:
            return json.loads(raw)
        except ValueError as exc:
            raise RuntimeError(f"Invalid JSON response from {url}: {raw[:300]}") from exc

    def __call__(self, messages: List[Message]) -> str:
        key = _cache_key(
            model=self.model,
            temperature=self.temperature,
            max_tokens=self.max_tokens,
            messages=messages,
            reasoning_effort=self.reasoning_effort,
        )
        cached = self._read_cache(key)
        if cached is not None:
            self.last_cached, self.last_cost_usd = True, 0.0
            return cached

        self.last_cached = False
        budget = _resolve_budget_usd()
        if budget is not None:
            spent = ledger_total_usd(self.cache_dir)
            if spent >= budget:
                raise BudgetExceeded(
                    f"Budget cap reached: spent ${spent:.4f} >= DEALROOM_BUDGET_USD ${budget:.4f}"
                )

        t0 = time.monotonic()
        resp = self._post_completion(messages)
        elapsed = time.monotonic() - t0

        choices = resp.get("choices") or []
        choice = choices[0] if choices else {}
        message = choice.get("message") or {}
        text = message.get("content")
        if text is None:
            text = ""
        elif not isinstance(text, str):
            text = str(text)
        finish_reason = str(choice.get("finish_reason") or "")

        usage = resp.get("usage") or {}
        prompt_tokens = int(usage.get("prompt_tokens") or 0)
        completion_tokens = int(usage.get("completion_tokens") or 0)
        details = usage.get("completion_tokens_details") or {}
        reasoning_tokens = int(details.get("reasoning_tokens") or 0)

        native_thinking = str(message.get("reasoning_content") or message.get("reasoning") or "").strip()
        inline_thinking, _visible = split_thinking(text)
        thinking_text = native_thinking or inline_thinking
        if reasoning_tokens <= 0 and thinking_text:
            # Estimate thinking tokens when server (e.g., vLLM without --reasoning-parser) omits reasoning_tokens
            reasoning_tokens = max(1, (len(thinking_text) + 3) // 4)
            if completion_tokens > 0:
                reasoning_tokens = min(reasoning_tokens, completion_tokens)

        cost_usd = _estimate_cost_usd(self.model, prompt_tokens, completion_tokens, usage)
        self.last_cost_usd = cost_usd

        entry = {
            "timestamp": dt.datetime.now(dt.timezone.utc).isoformat(),
            "cache_key": key,
            "model": self.model,
            "tag": self.tag,
            "run_id": self.run_id,
            "prompt_tokens": prompt_tokens,
            "completion_tokens": completion_tokens,
            "reasoning_tokens": reasoning_tokens,
            "has_thinking": bool(thinking_text),
            "finish_reason": finish_reason,
            "cost_usd": round(cost_usd, 8),
            "elapsed_sec": round(elapsed, 3),
        }
        _append_ledger(self.cache_dir, entry)

        if finish_reason == "length":
            raise OutputTruncated(
                text,
                model=self.model,
                max_tokens=self.max_tokens,
                output_tokens=completion_tokens,
                reasoning_tokens=reasoning_tokens,
            )

        self._write_cache(
            key,
            text,
            prompt_tokens=prompt_tokens,
            completion_tokens=completion_tokens,
            reasoning_tokens=reasoning_tokens,
            cost_usd=cost_usd,
            thinking=thinking_text,
        )
        return text


def summarize_ledger(cache_dir: Optional[Path] = None) -> Dict[str, Any]:
    path = _ledger_path(cache_dir)
    by_model: Dict[str, Dict[str, float]] = defaultdict(
        lambda: {"calls": 0, "prompt_tokens": 0, "completion_tokens": 0, "cost_usd": 0.0}
    )
    by_tag: Dict[str, Dict[str, float]] = defaultdict(
        lambda: {"calls": 0, "prompt_tokens": 0, "completion_tokens": 0, "cost_usd": 0.0}
    )
    total_calls = 0
    total_prompt = 0
    total_completion = 0
    total_cost = 0.0

    if path.is_file():
        with path.open("r", encoding="utf-8", errors="replace") as fh:
            for line in fh:
                line = line.strip()
                if not line:
                    continue
                try:
                    rec = json.loads(line)
                except ValueError:
                    continue
                model = str(rec.get("model") or "unknown")
                tag = str(rec.get("tag") or "(untagged)")
                pt = int(rec.get("prompt_tokens") or 0)
                ct = int(rec.get("completion_tokens") or 0)
                cost = float(rec.get("cost_usd") or 0.0)
                total_calls += 1
                total_prompt += pt
                total_completion += ct
                total_cost += cost
                for bucket, key in ((by_model, model), (by_tag, tag)):
                    bucket[key]["calls"] += 1
                    bucket[key]["prompt_tokens"] += pt
                    bucket[key]["completion_tokens"] += ct
                    bucket[key]["cost_usd"] += cost

    return {
        "ledger_path": str(path),
        "total_calls": total_calls,
        "total_prompt_tokens": total_prompt,
        "total_completion_tokens": total_completion,
        "total_cost_usd": total_cost,
        "by_model": dict(by_model),
        "by_tag": dict(by_tag),
    }


def _print_summary(cache_dir: Optional[Path] = None) -> None:
    s = summarize_ledger(cache_dir)
    print(f"Ledger: {s['ledger_path']}")
    print(
        f"Total: {s['total_calls']} calls | "
        f"{s['total_prompt_tokens']:,} prompt tok | "
        f"{s['total_completion_tokens']:,} completion tok | "
        f"${s['total_cost_usd']:.4f}"
    )
    if s["by_model"]:
        print("\nBy model:")
        for model, st in sorted(s["by_model"].items(), key=lambda kv: (-kv[1]["cost_usd"], kv[0])):
            print(
                f"  {model:<34} {int(st['calls']):>4} calls | "
                f"{int(st['prompt_tokens']):>8,} in / {int(st['completion_tokens']):>7,} out | "
                f"${st['cost_usd']:.4f}"
            )
    if s["by_tag"]:
        print("\nBy tag:")
        for tag, st in sorted(s["by_tag"].items(), key=lambda kv: (-kv[1]["cost_usd"], kv[0])):
            print(
                f"  {tag:<34} {int(st['calls']):>4} calls | "
                f"{int(st['prompt_tokens']):>8,} in / {int(st['completion_tokens']):>7,} out | "
                f"${st['cost_usd']:.4f}"
            )


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description="Print dealroom_harness LLM spending summary.")
    ap.add_argument("--cache-dir", type=Path, default=None)
    args = ap.parse_args()
    _print_summary(args.cache_dir)
