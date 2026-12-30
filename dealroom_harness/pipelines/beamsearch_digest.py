"""Beam Search stage 2, `beamsearch_digest`: read every finding together.

Modeled on `daily_digest.py` in assignment1-harness: many small results go into one model call. The model only
proposes (merge these, these disagree, this amount is counted twice). Python applies a proposal only if it checks
out against the findings themselves, so the digest cannot add a fact, a number or a finding. If the call fails,
the findings pass through unchanged.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass, field, replace
import json
from pathlib import Path
import re
import time
from typing import Any, Dict, List, Optional, Sequence, Set

from dealroom_harness.llm import OutputTruncated
from dealroom_harness.pipelines.cross_doc_qa import _ask_for_json, _extract_json_obj
from dealroom_harness.types import DocRecord, FindingRecord, LMCallable, Message

DIGEST_SYSTEM_PROMPT = """You edit the findings of an M&A due diligence team before they go into one memo. Each finding was written separately, by someone who had not seen the others.

Reply with ONLY one valid JSON object:
{
  "merge": [{"keep": "F1", "absorb": ["F3"], "reason": "why these are the same underlying problem"}],
  "double_counted": [{"amount_usd": 1000000, "findings": ["F1", "F2"], "reason": "why it is the same money"}],
  "contradictions": [{"findings": ["F1", "F2"], "issue": "what each one says, and why both cannot be right"}],
  "summary": "two or three sentences on what the findings say together"
}

Rules:
1. Merge only findings about the SAME underlying problem. Related topics are not a reason to merge.
2. double_counted is for one amount of money included in the exposure of more than one finding.
3. Use ONLY facts and numbers written in the findings below. Do not add new findings.
4. Use [] when there is nothing to report."""

_SEVERITY = {"Critical": 0, "High": 1, "Medium": 2, "Low": 3}
_MONEY_RE = re.compile(
    r"\$\s*([0-9][0-9,]*(?:\.[0-9]+)?)\s*(billion|bn|b|million|mm|mn|m|thousand|k)?\b", re.IGNORECASE
)
_UNIT = {"b": 1e9, "bn": 1e9, "billion": 1e9, "m": 1e6, "mm": 1e6, "mn": 1e6, "million": 1e6, "k": 1e3, "thousand": 1e3}


@dataclass
class BeamsearchDigest:
    findings: List[FindingRecord]
    summary: str = ""
    merged: List[Dict[str, Any]] = field(default_factory=list)
    double_counted: List[Dict[str, Any]] = field(default_factory=list)
    contradictions: List[Dict[str, Any]] = field(default_factory=list)
    rejected: List[Dict[str, Any]] = field(default_factory=list)  # proposals Python did not accept, and why
    uncited_files: List[str] = field(default_factory=list)  # files no finding relies on
    error: str = ""
    messages: List[Message] = field(default_factory=list)
    reply: str = ""
    seconds: float = 0.0

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


def _amounts(text: str) -> Set[int]:
    return {
        int(round(float(m.group(1).replace(",", "")) * _UNIT.get((m.group(2) or "").lower(), 1.0)))
        for m in _MONEY_RE.finditer(text or "")
    }


def _text(f: FindingRecord) -> str:
    quotes = " ".join(str(q.get("quote", "")) for q in f.verified_quotes)
    return " ".join([f.title, f.summary, f.financial_exposure, f.recommended_action, f.open_questions, quotes])


def _all_amounts(f: FindingRecord) -> Set[int]:
    found = _amounts(_text(f))
    if f.exposure_usd:
        found.add(int(round(f.exposure_usd)))
    return found


def _format_finding(tag: str, f: FindingRecord) -> str:
    return (
        f"[{tag}] {f.title}\nStatus: {f.status} | Category: {f.category} | Severity: {f.severity}\n"
        f"Summary: {f.summary}\nExposure: {f.financial_exposure}\nFiles: {', '.join(f.support_docs)}"
    )


def _join(a: str, b: str) -> str:
    a, b = a.strip(), b.strip()
    return a if not b or b in a else (b if not a else f"{a}\n\n{b}")


def _merge(keep: FindingRecord, other: FindingRecord) -> FindingRecord:
    """Fold `other` into `keep` without dropping any of its text, files or quotes."""
    quotes = list(keep.verified_quotes) + [q for q in other.verified_quotes if q not in keep.verified_quotes]
    exposures = [x for x in (keep.exposure_usd, other.exposure_usd) if x is not None]
    return replace(
        keep,
        severity=min((keep.severity, other.severity), key=lambda s: _SEVERITY.get(s, 9)),
        summary=_join(keep.summary, f"{other.title}: {other.summary}"),
        financial_exposure=_join(keep.financial_exposure, other.financial_exposure),
        exposure_usd=max(exposures) if exposures else None,
        support_docs=list(dict.fromkeys([*keep.support_docs, *other.support_docs])),
        verified_quotes=quotes,
        recommended_action=_join(keep.recommended_action, other.recommended_action),
        open_questions=_join(keep.open_questions, other.open_questions),
    )


def _dicts(obj: Dict[str, Any], key: str) -> List[Dict[str, Any]]:
    val = obj.get(key)
    return [x for x in val if isinstance(x, dict)] if isinstance(val, list) else []


def _tags(raw: Any, known: Dict[str, int]) -> List[str]:
    items = raw if isinstance(raw, list) else [raw]
    return list(dict.fromkeys(t for t in (str(x).strip().upper() for x in items) if t in known))


def build_beamsearch_digest(
    findings: Sequence[FindingRecord],
    docs_by_id: Dict[str, DocRecord],
    lm: LMCallable,
) -> BeamsearchDigest:
    """Merge overlapping findings and flag conflicts between them, using one model call."""
    items = list(findings)
    cited = {d for f in items for d in f.support_docs}
    out = BeamsearchDigest(findings=items, uncited_files=sorted(d for d in docs_by_id if d not in cited))
    if len(items) < 2:
        return out

    known = {f"F{i}": i - 1 for i in range(1, len(items) + 1)}
    listing = "\n\n".join(_format_finding(tag, items[i]) for tag, i in known.items())
    out.messages = [
        {"role": "system", "content": DIGEST_SYSTEM_PROMPT},
        {"role": "user", "content": f"FINDINGS ({len(items)}):\n\n{listing}"},
    ]
    started = time.monotonic()
    obj: Optional[Dict[str, Any]] = None
    try:
        out.reply, obj = _ask_for_json(lm, out.messages)
    except OutputTruncated as exc:
        out.reply = exc.text or ""
        obj = _extract_json_obj(out.reply)
    except Exception as exc:
        out.error = f"{type(exc).__name__}: {exc}"
    out.seconds = round(time.monotonic() - started, 1)
    if obj is None:
        out.error = out.error or "invalid JSON reply"
        return out
    out.summary = str(obj.get("summary") or "").strip()

    def reject(kind: str, item: Dict[str, Any], why: str) -> None:
        out.rejected.append({"kind": kind, "why": why, "proposal": item})

    # Conflicts are checked against the findings as the model saw them, so they come before merging.
    notes: Dict[int, List[str]] = {}
    for item in _dicts(obj, "double_counted"):
        tags = _tags(item.get("findings"), known)
        try:
            amount = int(round(float(str(item.get("amount_usd")).replace("$", "").replace(",", ""))))
        except (TypeError, ValueError, OverflowError):
            amount = 0
        if len(tags) < 2 or amount <= 0:
            reject("double_counted", item, "needs an amount and two known findings")
        elif not all(amount in _all_amounts(items[known[t]]) for t in tags):
            reject("double_counted", item, "the amount is not in every finding named")
        else:
            out.double_counted.append({"amount_usd": amount, "findings": tags, "reason": str(item.get("reason") or "").strip()})
            for t in tags:
                others = "; ".join(items[known[o]].title for o in tags if o != t)
                notes.setdefault(known[t], []).append(f"${amount:,} is also counted in: {others}. Do not add the two together.")
    for item in _dicts(obj, "contradictions"):
        tags = _tags(item.get("findings"), known)
        issue = str(item.get("issue") or "").strip()
        allowed = set().union(*(_all_amounts(items[known[t]]) for t in tags)) if tags else set()
        if len(tags) < 2 or not issue:
            reject("contradictions", item, "needs an issue and two known findings")
        elif not _amounts(issue) <= allowed:
            reject("contradictions", item, "it uses a dollar amount that is not in those findings")
        else:
            out.contradictions.append({"findings": tags, "issue": issue})
            for t in tags:
                notes.setdefault(known[t], []).append(f"Conflict to resolve: {issue}")
    for i, lines in notes.items():
        items[i] = replace(items[i], open_questions=_join(items[i].open_questions, "\n".join(lines)))

    gone: Set[int] = set()
    kept: Set[int] = set()
    for item in _dicts(obj, "merge"):
        keep = _tags(item.get("keep"), known)
        for tag in _tags(item.get("absorb"), known):
            if not keep or tag == keep[0]:
                continue
            k, a = known[keep[0]], known[tag]
            if k in gone or a in gone or a in kept:
                reject("merge", item, f"{tag} or {keep[0]} was already merged")
            elif items[k].status != items[a].status:
                reject("merge", item, "one is a problem and the other was cleared")
            elif not set(items[k].support_docs) & set(items[a].support_docs):
                reject("merge", item, "they do not rely on any of the same files")
            else:
                out.merged.append({
                    "keep": keep[0], "absorb": tag, "keep_title": items[k].title, "absorb_title": items[a].title,
                    "reason": str(item.get("reason") or "").strip(),
                })
                items[k] = _merge(items[k], items[a])
                gone.add(a)
                kept.add(k)
        if not keep:
            reject("merge", item, "unknown finding")
    out.findings = [f for i, f in enumerate(items) if i not in gone]
    return out


def export_beamsearch_digest(digest: BeamsearchDigest, output_path: Path) -> Path:
    path = Path(output_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(digest.to_dict(), indent=2, ensure_ascii=False), encoding="utf-8")
    return path
