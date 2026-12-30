"""Does Beam Search find more red flags when it can use Excel? The same run several times with and without, in one table.

    python3 -m dealroom_harness.eval.compare_excel --room ridgeline --runs 1     # 1. does it work? (small room)
    python3 -m dealroom_harness.eval.compare_excel                               # 2. media-recap, 3 + 3 runs
    python3 -m dealroom_harness.eval.compare_excel --room gaming                 # 3. a room nothing was tuned on
    python3 -m dealroom_harness.eval.compare_excel --on hyperbolic               # on Hyperbolic instead of the model in .env
    python3 -m dealroom_harness.eval.compare_excel --test notes --runs 1         # Beam Search from the notes, against from fixed questions
    python3 -m dealroom_harness.eval.compare_excel --table                       # only show the table

It uses the model in .env. Start the same command again after a stop: finished runs are kept, and so is every answer of the
model, so nothing is paid or computed twice.

What is compared: "with" has sheets in the search results, SQL and the formula check (DEALROOM_EXCEL_SEARCH=1), "without" has
none of these. The agent at the end keeps its Excel tools in both. Everything else is the same.

A lost connection must not look like a bad result: the harness turns failed calls into "nothing found". So a run in which the
model could not be reached is thrown away and done again."""

from __future__ import annotations

import argparse
import hashlib
import http.client
import json
import os
from pathlib import Path
import re
import statistics
import sys
import threading
import time
from typing import Any, Callable, Dict, List, Optional, Sequence, Tuple
from urllib.parse import urlparse

from dealroom_harness import llm
from dealroom_harness.eval import runner

REPO = Path(__file__).resolve().parents[2]
RESULTS = REPO / "runs" / "excel-comparison"
ROOMS = {"media-recap": "diligence/media-recap", "ridgeline": "corporate-ma/review-data-room-red-flag-review", "gaming": "diligence/gaming-strategic-acquisition"}
TESTS: Dict[str, Dict[str, Any]] = {  # the first side is the new way; everything not named here is the same on both sides
    "excel": {
        "title": "Beam Search with and without Excel", "new": "With Excel", "old": "without",
        "arms": {"with": {"DEALROOM_EXCEL_SEARCH": "1", "DEALROOM_STRATEGY": "beam_search"}, "without": {"DEALROOM_EXCEL_SEARCH": "0", "DEALROOM_STRATEGY": "beam_search"}},
    },
    "notes": {
        "title": "Beam Search from the notes and from fixed questions", "new": "From the notes", "old": "from questions",
        "arms": {"notes": {"DEALROOM_EXCEL_SEARCH": "1", "DEALROOM_STRATEGY": "beam_notes"}, "questions": {"DEALROOM_EXCEL_SEARCH": "1", "DEALROOM_STRATEGY": "beam_search"}},
    },
}
FREE = ("trycloudflare.com", "ngrok-free.app", "ngrok-free.dev", "ngrok.io", "ngrok.app", "localhost", "127.0.0.1")  # a model of your own; anywhere else counts as paid
HOSTS = {  # --on NAME: used instead of .env, for this command only
    "hyperbolic": {"url": "https://api.hyperbolic.ai/inference/v1", "model": "deepseek-v4-flash-0731", "key": "HYPERBOLIC_API_KEY", "thinking": "none", "at_once": "12"},  # no thinking, like Qwen on Colab
}
WAITS = (5, 15, 30, 60)  # seconds between attempts when the model doesn't answer
_AWAY = re.compile(r"LLM network error|LLM HTTP (?:404|408|429|5\d\d)|Invalid JSON response")
_REFUSED = re.compile(r"LLM HTTP (?:401|402|403)|No LLM API key")


class Stop:
    """Why the experiment must stop, seen by all threads."""

    def __init__(self) -> None:
        self.why = ""


class Guard:
    """An LM that waits for a model that is away, keeps to the money, and says when it gave up."""

    def __init__(self, lm: Any, stop: Stop, spent: Callable[[], float], limit: float, sleep: Callable[[float], None] = time.sleep) -> None:
        self.lm, self.stop, self.spent, self.limit, self.sleep = lm, stop, spent, limit, sleep

    def __getattr__(self, name: str) -> Any:  # model, cache_dir, last_cost_usd ...
        return getattr(self.lm, name)

    def with_reasoning_effort(self, effort: Optional[str]) -> "Guard":  # the copy must keep to the money too
        return Guard(self.lm.with_reasoning_effort(effort), self.stop, self.spent, self.limit, self.sleep)

    def __call__(self, messages: List[Dict[str, str]]) -> str:
        timeouts = 0
        for wait in (*WAITS, None):
            if self.stop.why:
                raise llm.BudgetExceeded(self.stop.why)
            if self.spent() >= self.limit:
                self.stop.why = f"The limit of ${self.limit:.2f} is reached."
                raise llm.BudgetExceeded(self.stop.why)
            try:
                return self.lm(messages)
            except (llm.OutputTruncated, llm.BudgetExceeded):
                raise
            except Exception as exc:
                text = f"{type(exc).__name__}: {exc}"
                if _REFUSED.search(text):
                    self.stop.why = "The model refuses the API key, or the account has no money left."
                    raise
                if isinstance(exc, TimeoutError):  # one very long answer is the model's own fault, twice is not
                    timeouts += 1
                    if timeouts > 1:
                        raise
                elif not (_AWAY.search(text) or isinstance(exc, (ConnectionError, http.client.HTTPException))):
                    raise  # for example a prompt that is too long: that is a real result
                if wait is None:
                    self.stop.why = f"The model doesn't answer any more ({text[:160]})."
                    raise
                self.sleep(wait)
        raise AssertionError("not reached")


def order(runs: int, arms: Sequence[str] = ("with", "without")) -> List[Tuple[str, int]]:
    """with 1, without 1, without 2, with 2 ...: so a change over time hits both sides."""
    return [(arm, n) for n in range(1, runs + 1) for arm in (arms if n % 2 else arms[::-1])]


def ledger(folder: Path) -> Dict[str, float]:
    out = {"calls": 0, "tokens": 0, "seconds": 0.0, "usd": 0.0}
    path = folder / "ledger.jsonl"
    for line in path.read_text(encoding="utf-8").splitlines() if path.is_file() else []:
        try:
            e = json.loads(line)
        except ValueError:
            continue
        out["calls"] += 1
        out["tokens"] += e.get("prompt_tokens", 0) + e.get("completion_tokens", 0)
        out["seconds"] += e.get("elapsed_sec", 0)
        out["usd"] += e.get("cost_usd", 0)
    return out


def code_version() -> str:
    h = hashlib.sha256()
    for p in sorted([*(REPO / "dealroom_harness").rglob("*.py"), REPO / "tools/xlsx_tools.py", REPO / "tools/file_numbers.py", REPO / "tools/room_manifest.py"]):
        if p != Path(__file__).resolve():
            h.update(p.read_bytes())
    return h.hexdigest()[:12]


def excel_actions(deliverables: Path) -> Dict[str, int]:
    """How often the model really used the new actions."""
    try:
        beams = json.loads((deliverables / "beamsearch_qa.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {"sql": 0, "audit": 0}
    said = [m.get("content", "") for b in beams for m in b.get("messages", []) if m.get("role") == "assistant"]
    return {a: sum(bool(re.search(rf'"action"\s*:\s*"{a}"', t)) for t in said) for a in ("sql", "audit")}


def one_run(task: Path, folder: Path, env: Dict[str, str], arm: str, n: int, settings: Dict[str, Any], stop: Stop, limit: float, free: bool, sleep: Callable[[float], None]) -> Optional[Dict[str, Any]]:
    """One run. None if it had to be thrown away; `stop.why` then says why."""
    name = f"{arm}-{n}"
    cache = folder / name / "answers"
    spent = (lambda: 0.0) if free else (lambda: sum(ledger(p)["usd"] for p in folder.glob("*/answers")))
    solver = Guard(llm.LM("solver", temperature=settings["temperature"], reasoning_effort=settings["thinking"], cache_dir=cache, tag=f"compare/{name}", run_id=name), stop, spent, limit, sleep)
    judge = Guard(llm.LM("judge", reasoning_effort=settings["thinking"], cache_dir=folder / "judge" / "answers", tag="compare/judge", run_id=name), stop, spent, limit, sleep)
    before = {k: os.environ.get(k) for k in ("DEALROOM_EXCEL_SEARCH", "DEALROOM_STRATEGY", "DEALROOM_BUDGET_USD", "DEALROOM_EVAL_SLICE")}
    os.environ.update({**env, "DEALROOM_BUDGET_USD": "", "DEALROOM_EVAL_SLICE": ""})
    try:
        rec = runner.evaluate_task(task, run_id=name, runs_dir=folder, lm=solver, judge_lm=judge, eval_slice=settings["points"], max_agent_turns=settings["turns"], on_progress=lambda e: print(f"    {e.get('stage')}: {str(e.get('detail') or e.get('status'))[:150]}", flush=True) if e.get("status") == "done" else None)
    finally:
        for k, v in before.items():
            os.environ.pop(k, None) if v is None else os.environ.__setitem__(k, v)
    if stop.why:
        return None
    ungraded = [v["id"] for v in rec["verdicts"] if v["reason"] == "Judge reply could not be parsed."]
    used = ledger(cache)
    result = {
        "arm": arm, "n": n, "found": [v["id"] for v in rec["verdicts"] if v["passed"]], "ungraded": ungraded, "points": len(rec["verdicts"]),
        "titles": {v["id"]: v["title"] for v in rec["verdicts"]}, "findings": rec["solver_meta"].get("findings_count", 0), "lost": rec["solver_meta"].get("lost_to_errors", 0),
        "actions": excel_actions(folder / name / rec["task_slug"] / "deliverables"), **used,
    }
    path = folder / name / "result.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.with_suffix(".new").write_text(json.dumps(result, ensure_ascii=False), encoding="utf-8")
    path.with_suffix(".new").replace(path)
    return result


def load(folder: Path) -> List[Dict[str, Any]]:
    return [json.loads(p.read_text(encoding="utf-8")) for p in sorted(folder.glob("*/result.json"))]


def verdict(a: List[int], b: List[int], new: str = "With Excel", old: str = "without") -> str:
    if not a or not b:
        return "Not complete yet: both sides need at least one run."
    diff = statistics.mean(a) - statistics.mean(b)
    if not diff:
        return "Both sides found the same number of points on average."
    who = "more" if diff > 0 else "fewer"
    if len(a) < 3 or len(b) < 3:
        return f"{new}: {abs(diff):.1f} points {who} on average. Too few runs to say if that is more than chance; 3 per side is the minimum."
    if min(a) > max(b) or max(a) < min(b):
        return f"{new}: {abs(diff):.1f} points {who} on average, and each of these runs is {'better' if diff > 0 else 'worse'} than every run {old}. That is hardly chance."
    return f"{new}: {abs(diff):.1f} points {who} on average, but the runs overlap. That can be chance."


def table(folder: Path, room: str, test: str = "excel") -> str:
    results, t = load(folder), TESTS[test]
    arms = list(t["arms"])
    if not results:
        return "No finished runs yet."
    try:
        excel = set(json.loads((Path(__file__).with_name("excel_points.json")).read_text())["excel"]) if room == "media-recap" else set()
    except (OSError, ValueError, KeyError):
        excel = set()
    sides = {arm: sorted((r for r in results if r["arm"] == arm), key=lambda r: r["n"]) for arm in arms}
    total, out = max(r["points"] for r in results), [f"# {t['title']}: {room}", ""]
    head = ["Run", f"Points found (of {total})"] + (["of these in Excel"] if excel else []) + ["Findings", "SQL asked for", "Formula checks asked for", "Model calls", "Tokens", "Model time", "Cost", "Lost checks", "Not graded"]
    out += ["| " + " | ".join(head) + " |", "|" + "---|" * len(head)]
    for arm in arms:
        for r in sides[arm]:
            row = [f"{arm} {r['n']}", len(r["found"])] + ([len(excel & set(r["found"]))] if excel else []) + [r["findings"], r["actions"]["sql"], r["actions"]["audit"], r["calls"], f"{r['tokens']:,}", f"{r['seconds'] / 60:.0f} min", f"${r['usd']:.2f}", r["lost"], len(r["ungraded"])]
            out.append("| " + " | ".join(map(str, row)) + " |")
    counts = {arm: [len(r["found"]) for r in sides[arm]] for arm in arms}
    out += [""] + [f"- **{arm}**: {statistics.mean(c):.1f} on average, from {min(c)} to {max(c)}" for arm, c in counts.items() if c]
    out += ["", f"**{verdict(counts[arms[0]], counts[arms[1]], t['new'], t['old'])}**"]
    if excel and all(sides.values()):
        only = {arm: [len(excel & set(r["found"])) for r in sides[arm]] for arm in arms}
        out += ["", f"Only the points known to be in Excel: {verdict(only[arms[0]], only[arms[1]], t['new'], t['old'])}"]
    if all(sides.values()):
        titles = {k: v for r in results for k, v in r["titles"].items()}
        share = {arm: {i: sum(i in r["found"] for r in sides[arm]) / len(sides[arm]) for i in titles} for arm in arms}
        for text, a, b in ((f"Found mostly {arms[0]}" + (" Excel" if test == "excel" else ""), *arms), (f"Found mostly {arms[1]}" + (" Excel" if test == "excel" else ""), *arms[::-1])):
            ids = sorted(i for i in titles if share[a][i] > 0.5 and share[b][i] < 0.5)
            out += ["", f"## {text} ({len(ids)})", ""] + [f"- {i}: {titles[i]}" for i in ids]
    if not any(r["actions"]["sql"] or r["actions"]["audit"] for r in sides[arms[0]]) and sides[arms[0]]:
        out += ["", "**Note:** the model never used SQL or the formula check, so this only compares the search results."]
    if any(r["ungraded"] or r["lost"] for r in results):
        out += ["", "\"Lost checks\" are questions where the model's answer couldn't be used. \"Not graded\" are points the judge gave no usable answer for; they count as not found."]
    return "\n".join(out) + "\n"


def use_host(name: str) -> bool:
    """Send this command's calls to a provider of HOSTS. False if its key is not set."""
    h = HOSTS[name]
    if not os.environ.get(h["key"], "").strip():
        print(f"There is no {h['key']} in this terminal. ~/.zshrc needs a line that starts with: export {h['key']}=\\nThen open a new terminal, or run: source ~/.zshrc")
        return False
    os.environ.update({"DEALROOM_BASE_URL": h["url"], "DEALROOM_MODEL": h["model"], "DEALROOM_SOLVER_MODEL": h["model"], "DEALROOM_AUX_MODEL": h["model"], "DEALROOM_JUDGE_MODEL": h["model"], "DEALROOM_CONCURRENCY": h["at_once"]})
    return True


def main(argv: Optional[List[str]] = None, sleep: Callable[[float], None] = time.sleep) -> int:
    ap = argparse.ArgumentParser(prog="python3 -m dealroom_harness.eval.compare_excel", description="Beam Search with and without Excel.")
    ap.add_argument("--room", default="media-recap", help="media-recap, ridgeline, gaming, or a folder such as diligence/pharma-pipeline-acquisition")
    ap.add_argument("--test", choices=sorted(TESTS), default="excel", help="excel: with and without Excel. notes: Beam Search from the notes, or from fixed questions")
    ap.add_argument("--on", choices=sorted(HOSTS), help="use this provider instead of the model in .env")
    ap.add_argument("--runs", type=int, default=3, help="runs per side (3)")
    ap.add_argument("--limit", type=float, default=5.0, help="dollars for the whole comparison, if the model costs money (5)")
    ap.add_argument("--points", type=int, default=None, help="grade only the first N points")
    ap.add_argument("--turns", type=int, default=15, help="turns of the agent at the end (15)")
    ap.add_argument("--temperature", type=float, default=0.3, help="above 0, so that the runs differ and show the chance (0.3)")
    ap.add_argument("--name", default="", help="a name of its own for this comparison")
    ap.add_argument("--table", action="store_true", help="only show the table")
    a = ap.parse_args(argv)
    slug = ROOMS.get(a.room, a.room).strip("/")
    task = runner.DEFAULT_TASKS_ROOT / slug / "task.json"
    if not task.is_file():
        print(f"There is no room {a.room}: {task}")
        return 2
    folder = RESULTS / (slug.replace("/", "__") + (f"-{a.test}" if a.test != "excel" else "") + (f"-{a.on}" if a.on else "") + (f"-{a.name}" if a.name else ""))
    if a.table:
        print(table(folder, a.room, a.test))
        return 0
    arms = TESTS[a.test]["arms"]
    if a.runs < 1:
        print("--runs must be at least 1.")
        return 2

    if a.on and not use_host(a.on):
        return 2
    host = urlparse(llm._resolve_base_url()).hostname or ""
    free = host.endswith(FREE)
    settings = {"solver": llm.LM("solver").model, "judge": llm.LM("judge").model, "temperature": a.temperature, "points": a.points, "turns": a.turns, "thinking": HOSTS[a.on]["thinking"] if a.on else None, "code": code_version()}
    folder.mkdir(parents=True, exist_ok=True)
    kept = folder / "settings.json"
    if kept.is_file():
        old = json.loads(kept.read_text())
        changed = [k for k in settings if old.get(k) != settings[k]]
        if changed:
            print("This comparison was started with other settings: " + "; ".join(f"{k} was {old.get(k)}, is {settings[k]}" for k in changed) + ".\nMixing them would spoil it. Start a new one with --name, for example --name second.")
            return 2
    else:
        kept.write_text(json.dumps(settings, indent=1))

    todo = [(arm, n) for arm, n in order(a.runs, tuple(arms)) if not (folder / f"{arm}-{n}" / "result.json").is_file()]
    print(f"Room {slug}. Model {settings['solver']}, judge {settings['judge']}, at {host}: " + ("no cost per call." if free else f"at most ${a.limit:.2f}, {ledger_total(folder):.2f} spent so far.") + f"\n{len(todo)} of {2 * a.runs} runs to do. Results: {folder}")
    stop = Stop()
    if todo:
        probe = llm.LM("solver", max_tokens=16, reasoning_effort=settings["thinking"], cache_dir=folder / "probe" / "answers")
        try:
            Guard(probe, stop, lambda: 0.0, 1.0, sleep=lambda s: None)([{"role": "user", "content": f"Say OK. {time.time()}"}])
        except llm.OutputTruncated:
            pass
        except Exception as exc:
            print(f"The model doesn't answer: {stop.why or exc}\n" + ("Check the key and the account." if a.on else "Start the Colab notebook, check DEALROOM_BASE_URL in .env, and run this again."))
            return 1
    for arm, n in todo:
        began = time.time()
        print(f"\n{arm}{' Excel' if a.test == 'excel' else ''}, run {n}", flush=True)
        r = one_run(task, folder, arms[arm], arm, n, settings, stop, a.limit, free, sleep)
        if r is None:
            print(f"\nStopped: {stop.why}\nThis run isn't counted. Its answers are kept: start the same command again and it goes on from here.")
            break
        print(f"  {len(r['found'])} of {r['points']} points, {r['findings']} findings, {(time.time() - began) / 60:.0f} minutes", flush=True)
    text = table(folder, a.room, a.test)
    (folder / "table.md").write_text(text, encoding="utf-8")
    print("\n" + text)
    return 1 if stop.why else 0


def ledger_total(folder: Path) -> float:
    return sum(ledger(p)["usd"] for p in folder.glob("*/answers"))


if __name__ == "__main__":
    sys.exit(main())
