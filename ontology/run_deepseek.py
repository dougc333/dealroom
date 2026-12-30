#!/usr/bin/env python3
"""Fills in the contract forms with DeepSeek on Hyperbolic instead of Qwen on Colab. Same questions, same code, no GPU.

    python3 ontology/run_deepseek.py                 the ten contracts of the Claude test
    python3 ontology/run_deepseek.py --contracts 0   all contracts among the 60 files
    python3 ontology/run_deepseek.py --price         only estimate, ask nothing

This costs money. It stops at --limit dollars (0.50). Every answer is saved, so a second start pays only for what is missing.
The key comes from HYPERBOLIC_API_KEY in your shell. It is never printed or saved."""
import argparse, base64, hashlib, json, lzma, os, re, sys, threading, time, urllib.error, urllib.request
from collections import Counter
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
URL, NAME, IN, OUT = os.environ.get("HYPERBOLIC_URL", "https://api.hyperbolic.ai/inference/v1"), "deepseek-v4-flash-0731", 0.06, 0.18   # dollars per million tokens, October 2026


def script():
    text = (ROOT / "search_app/colab/ontology_colab.py").read_text(encoding="utf-8").replace('if __name__ == "__main__": main()', "")
    m = {"__name__": "ontology_colab", "__file__": str(ROOT / "search_app/colab/ontology_colab.py")}; exec(compile(text, "ontology_colab.py", "exec"), m); return m


def fits(x, schema):
    """A small check that an answer has the form that was asked for."""
    t = schema.get("type")
    if t == "object": return isinstance(x, dict) and all(k in x and fits(x[k], s) for k, s in schema["properties"].items())
    if t == "array": return isinstance(x, list) and all(fits(y, schema["items"]) for y in x)
    if t == "integer": return isinstance(x, int) and not isinstance(x, bool)
    if t == "boolean": return isinstance(x, bool)
    return isinstance(x, str) and ("enum" not in schema or x in schema["enum"])


class Stop(RuntimeError): pass


def model_class(m, key, limit, dry):
    class DeepSeek(m["Model"]):
        spent, asked, bad, lock2 = 0.0, 0, 0, threading.Lock()

        def ask(self, system, user, schema, limit_tokens=1500):
            user = user + "\n\nAnswer with one JSON object of exactly this form, and nothing else:\n" + json.dumps(schema)
            k = hashlib.sha256((NAME + system + user).encode()).hexdigest()
            if k in self.have: self.reused += 1; return json.loads(self.have[k])
            worst = ((len(system) + len(user)) / 3 * IN + (limit_tokens + 3000) * OUT) / 1e6
            with self.lock2:
                if dry: self.spent += ((len(system) + len(user)) / 4 * IN + limit_tokens / 3 * OUT) / 1e6; self.asked += 1; return {}
                if self.spent + worst > limit: raise Stop(f"The limit of ${limit:.2f} is reached. Spent in this run: ${self.spent:.3f}.")
                self.spent += worst
            body, cost, out = {"model": NAME, "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}], "temperature": 0, "max_tokens": limit_tokens + 3000}, 0.0, None
            try:
                for go in range(2):
                    r = self.send(body, key); u = r.get("usage", {}); cost += (u.get("prompt_tokens", 0) * IN + u.get("completion_tokens", 0) * OUT) / 1e6; self.tokens += u.get("total_tokens", 0)
                    text = re.sub(r"(?s)<think>.*?</think>", "", r["choices"][0]["message"].get("content") or ""); hit = re.search(r"(?s)\{.*\}", text)
                    try: x = json.loads(hit.group(0)) if hit else None
                    except ValueError: x = None
                    if x is not None and fits(x, schema): out = x; break
            finally:
                with self.lock2: self.spent += cost - worst; self.asked += 1
            if out is None: self.bad += 1; return {}
            with self.lock: self.have[k] = json.dumps(out); self.saved.open("a", encoding="utf-8").write(json.dumps({"key": k, "text": json.dumps(out, ensure_ascii=False)}) + "\n")
            return out

        def send(self, body, key):
            for wait in (5, 20, 60, None):
                req = urllib.request.Request(URL + "/chat/completions", json.dumps(body).encode(), {"Content-Type": "application/json", "Authorization": "Bearer " + key})
                try:
                    with urllib.request.urlopen(req, timeout=300) as r: return json.loads(r.read())
                except urllib.error.HTTPError as e:
                    if e.code in (401, 403): raise Stop("Hyperbolic doesn't accept the key. Is HYPERBOLIC_API_KEY right?")
                    if e.code == 402: raise Stop("Hyperbolic says the balance is used up.")
                    if e.code not in (408, 409, 429) and e.code < 500 or wait is None: raise Stop(f"Hyperbolic says {e.code}: {e.read().decode(errors='replace')[:200].replace(key, '***')}")
                except (OSError, ValueError):
                    if wait is None: raise Stop("Hyperbolic doesn't answer.")
                time.sleep(wait)
    return DeepSeek


def main():
    p = argparse.ArgumentParser(description="Contract forms with DeepSeek on Hyperbolic."); p.add_argument("--contracts", type=int, default=10); p.add_argument("--limit", type=float, default=0.50); p.add_argument("--price", action="store_true")
    a = p.parse_args(); key = os.environ.get("HYPERBOLIC_API_KEY", "").strip()
    if not key and not a.price: sys.exit("HYPERBOLIC_API_KEY is not set in this shell. Open a new Terminal window, or run: source ~/.zshrc")
    if a.contracts < 0 or not 0 < a.limit <= 5: sys.exit("--contracts can't be below 0, and --limit must be between 0 and 5 dollars.")
    m = script(); files = [f for f in json.loads(lzma.decompress(base64.b85decode("".join(m["DATA"].split()))))["files"] if f["size"] <= 60]; room = m["Room"](files, 15); board = m["Board"](); keep = ROOT / "runs/ontology"; keep.mkdir(parents=True, exist_ok=True)
    if a.price:
        model = model_class(m, "", 5, True)(NAME, saved=keep / "none.jsonl", at_once=1); ids = m["SAME"] if a.contracts == 10 else list(range(15, 25)) + list(range(47, 54))
        m["round0"](model, room, board); m["sort_files"](model, room, ""); m["read_clauses"](model, room, ids); m["fill_forms"](model, room, {i: "contract" for i in ids}, {i: [] for i in ids}, "")
        print(f"About ${model.spent * 1.3:.2f} for {len(ids)} contracts, {model.asked} questions."); return
    model = model_class(m, key, a.limit, False)(NAME, saved=keep / "answers_deepseek.jsonl", at_once=8); begun = time.time(); say = lambda *x: print(*x, flush=True)
    print(f"{NAME} on Hyperbolic, limit ${a.limit:.2f}, {len(model.have)} saved answers.")
    try:
        m["round0"](model, room, board); say(f"Step 1 (cards): {len(room.card)} files, ${model.spent:.3f}")
        m["round1"](model, room, board); lists = [{**l, "name": room.name[l["file"]]} for l in board.lists]; consent = m["consent_lists"](lists); say(f"Step 2 (lists): {len(lists)} lists, about consents: {', '.join(l['schedule'] for l in consent) or 'none'}, ${model.spent:.3f}")
        holder = room.card.get(lists[0]["file"]) if lists else None; company = holder["about"] if holder else "see the file"; kinds = m["sort_files"](model, room, company)
        some = m["SAME"] if a.contracts == 10 else m["spread"](sorted(kinds), a.contracts or len(kinds)); say(f"Step 3 (sort): {len(kinds)} contracts, {len(some)} get a form, ${model.spent:.3f}")
        clauses, bad, parts = m["read_clauses"](model, room, some); say(f"Step 4 (read): {parts} parts, {sum(map(len, clauses.values()))} clauses, {bad} thrown away because the quote isn't in the file, ${model.spent:.3f}")
        forms = m["fill_forms"](model, room, {i: kinds.get(i, "contract") for i in some}, clauses, company, holder["date"] if holder else "")
    except Stop as e: sys.exit(f"{e}\nAll answers so far are saved. Start again to go on.")
    for f in forms: f["result"], f["why"] = m["rule1"](f, consent)
    c = Counter(f["result"] for f in forms); minutes = (time.time() - begun) / 60; id = datetime.now().strftime("%Y%m%d-%H%M%S-deepseek-forms"); out = ROOT / "runs/colab" / id; out.mkdir(parents=True)
    text = f"{len(forms)} contracts in {len(some)} files, {NAME}, {minutes:.0f} minutes, ${model.spent:.3f}\nProblems (consent needed, not listed): {c['problem']}\nAsk a person: {c['ask a person']}\nFine: {c['fine']}"
    m["store"](out / "facts.sqlite", forms, lists); (out / "forms.md").write_text(m["page"](forms, consent, text), encoding="utf-8")
    (out / "forms.json").write_text(json.dumps({"kind": "ontology", "size": 60, "model": NAME, "gpu": "Hyperbolic", "minutes": round(minutes, 1), "contracts": len(kinds), "bad_quotes": bad, "dollars": round(model.spent, 4), "forms": forms, "lists": lists}, ensure_ascii=False, indent=1), encoding="utf-8")
    now = datetime.now().isoformat(timespec="seconds")
    (out / "job.json").write_text(json.dumps({"id": id, "kind": "forms", "name": "Contract forms", "options": {"files": 60, "contracts": a.contracts}, "args": [], "gpu": "DeepSeek", "started": now, "began": begun, "ended": now, "minutes": 0, "off_after": False, "state": "done", "text": "Finished", "problem": "", "files": ["forms.json", "forms.md", "facts.sqlite"],
        "summary": {"model": NAME, "gpu": "Hyperbolic", "size": 60, "on_machine": round(minutes, 1), "contracts": len(forms), "problems": c["problem"], "ask": c["ask a person"]}, "note": f"Filled in by DeepSeek on Hyperbolic for ${model.spent:.3f}, by this script's own count."}, indent=1), encoding="utf-8")
    print("\n" + "=" * 60 + "\n" + text + "\n" + "=" * 60 + (f"\n{model.bad} answers were not usable." if model.bad else "") + f"\n\nSee it in the Colab app under Results, or here: {out / 'forms.md'}\nCompare the ${model.spent:.3f} with the usage page of Hyperbolic.")


if __name__ == "__main__": main()
