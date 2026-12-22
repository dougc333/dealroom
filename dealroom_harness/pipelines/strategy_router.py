"""$0 deterministic, zero-leakage VDR Strategy Router.

Profiles a Virtual Data Room strictly from its `documents_dir` filesystem
topology (file counts, folder entropy/skew, file-type mix, byte sizes) and
runtime budget/concurrency — NEVER reading `task.json` or grading `criteria` —
and recommends one of four exploration strategies:

  - `flat_exhaustive` : doc_count <= 50 (exhaustive triage + cross_doc_qa)
  - `beam_search`     : large VDR with broad, balanced folders / strong `.xlsx`
                        mix and sufficient concurrency for parallel beam expansion
  - `mcts`            : large VDR with skewed folder distribution, heavy `.eml`
                        correspondence chains, or tight budget requiring UCB1
                        adaptive allocation
  - `hybrid_beam_mcts`: very large VDR (>= 3,300 docs) combining high folder
                        breadth with high correspondence/chain complexity

Pure Python 3.9+ stdlib.
"""

from __future__ import annotations

import argparse
from dataclasses import dataclass, field
import json
import math
import os
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

SMALL_ROOM_DOC_LIMIT = 50
VERY_LARGE_DOC_LIMIT = 3300
EST_TRIAGE_USD_PER_DOC = 0.0010  # empirical Fireworks Flash cost (~$2.60 / 2,600 docs)


@dataclass(frozen=True)
class CorpusProfile:
    """Zero-leakage structural statistics extracted strictly from `documents_dir`."""

    documents_dir: str
    doc_count: int
    total_bytes: int
    top_folder_count: int
    max_folder_depth: int
    xlsx_count: int
    eml_count: int
    doc_text_count: int  # .docx, .pdf, .txt, .md
    folder_doc_counts: Dict[str, int] = field(default_factory=dict)
    folder_entropy_norm: float = 0.0  # 0.0 (all in 1 folder) .. 1.0 (perfectly uniform)
    folder_gini: float = 0.0  # 0.0 (uniform) .. 1.0 (highly skewed)

    @property
    def total_mb(self) -> float:
        return self.total_bytes / (1024.0 * 1024.0)

    @property
    def xlsx_ratio(self) -> float:
        return (self.xlsx_count / self.doc_count) if self.doc_count else 0.0

    @property
    def eml_ratio(self) -> float:
        return (self.eml_count / self.doc_count) if self.doc_count else 0.0

    @property
    def est_flat_triage_usd(self) -> float:
        return round(self.doc_count * EST_TRIAGE_USD_PER_DOC, 3)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "documents_dir": self.documents_dir,
            "doc_count": self.doc_count,
            "total_mb": round(self.total_mb, 2),
            "top_folder_count": self.top_folder_count,
            "max_folder_depth": self.max_folder_depth,
            "xlsx_count": self.xlsx_count,
            "eml_count": self.eml_count,
            "doc_text_count": self.doc_text_count,
            "xlsx_ratio": round(self.xlsx_ratio, 4),
            "eml_ratio": round(self.eml_ratio, 4),
            "folder_entropy_norm": round(self.folder_entropy_norm, 4),
            "folder_gini": round(self.folder_gini, 4),
            "est_flat_triage_usd": self.est_flat_triage_usd,
        }


@dataclass(frozen=True)
class StrategyRecommendation:
    """Recommended solver search strategy + concrete hyperparameters and rationale."""

    strategy: str  # "flat_exhaustive" | "beam_search" | "mcts" | "hybrid_beam_mcts"
    confidence: float
    rationale: List[str]
    recommended_params: Dict[str, Any]
    profile: CorpusProfile

    def to_dict(self) -> Dict[str, Any]:
        return {
            "strategy": self.strategy,
            "confidence": round(self.confidence, 3),
            "rationale": list(self.rationale),
            "recommended_params": dict(self.recommended_params),
            "profile": self.profile.to_dict(),
        }


def _normalized_entropy(counts: List[int]) -> float:
    vals = [c for c in counts if c > 0]
    if len(vals) <= 1:
        return 0.0
    total = float(sum(vals))
    h = -sum((v / total) * math.log(v / total) for v in vals)
    return max(0.0, min(1.0, h / math.log(len(vals))))


def _gini(counts: List[int]) -> float:
    vals = sorted(c for c in counts if c >= 0)
    n = len(vals)
    if n <= 1 or sum(vals) == 0:
        return 0.0
    total = float(sum(vals))
    weighted = sum((i + 1) * v for i, v in enumerate(vals))
    g = (2.0 * weighted) / (n * total) - (n + 1.0) / n
    return max(0.0, min(1.0, g))


def profile_vdr_corpus(documents_dir: str | Path) -> CorpusProfile:
    """Profile a VDR's `documents_dir` in milliseconds without reading `task.json`."""
    root = Path(documents_dir).expanduser().resolve()
    if not root.is_dir():
        raise FileNotFoundError(f"Documents directory not found: {root}")

    doc_count = 0
    total_bytes = 0
    max_depth = 0
    xlsx_count = 0
    eml_count = 0
    doc_text_count = 0
    folder_counts: Dict[str, int] = {}

    for dirpath, dirnames, filenames in os.walk(root):
        # Skip hidden directories
        dirnames[:] = [d for d in dirnames if not d.startswith(".")]
        rel_dir = Path(dirpath).relative_to(root)
        depth = 0 if str(rel_dir) == "." else len(rel_dir.parts)
        for fname in filenames:
            if fname.startswith(".") or fname == "task.json":
                continue
            fpath = Path(dirpath) / fname
            try:
                sz = fpath.stat().st_size
            except OSError:
                sz = 0
            doc_count += 1
            total_bytes += sz
            if depth > max_depth:
                max_depth = depth

            top_fld = rel_dir.parts[0] if rel_dir.parts else "(root)"
            folder_counts[top_fld] = folder_counts.get(top_fld, 0) + 1

            ext = fpath.suffix.lower()
            if ext in (".xlsx", ".xls", ".csv"):
                xlsx_count += 1
            elif ext in (".eml", ".msg"):
                eml_count += 1
            elif ext in (".docx", ".doc", ".pdf", ".txt", ".md"):
                doc_text_count += 1

    counts_list = list(folder_counts.values())
    return CorpusProfile(
        documents_dir=str(root),
        doc_count=doc_count,
        total_bytes=total_bytes,
        top_folder_count=len(folder_counts),
        max_folder_depth=max_depth,
        xlsx_count=xlsx_count,
        eml_count=eml_count,
        doc_text_count=doc_text_count,
        folder_doc_counts=dict(sorted(folder_counts.items())),
        folder_entropy_norm=_normalized_entropy(counts_list),
        folder_gini=_gini(counts_list),
    )


def recommend_strategy(
    profile: CorpusProfile,
    *,
    budget_usd: Optional[float] = None,
    concurrency: int = 6,
) -> StrategyRecommendation:
    """Deterministically choose the best exploration strategy from corpus topology & budget."""
    reasons: List[str] = []

    # 1. Small rooms: always exhaustive flat scan (highest recall, negligible cost)
    if profile.doc_count <= SMALL_ROOM_DOC_LIMIT:
        reasons.append(
            f"Small corpus ({profile.doc_count} docs <= {SMALL_ROOM_DOC_LIMIT}): exhaustive triage + "
            f"Cross-Doc QA covers 100% of documents at negligible cost."
        )
        return StrategyRecommendation(
            strategy="flat_exhaustive",
            confidence=0.98,
            rationale=reasons,
            recommended_params={
                "max_qa_questions": 40,
                "use_trigger_filter": False,
            },
            profile=profile,
        )

    # Compute continuous affinity scores for MCTS vs. Diverse Beam Search
    mcts_score = 0.0
    beam_score = 0.0

    # Folder skew vs. balance
    if profile.folder_gini >= 0.38 or profile.folder_entropy_norm <= 0.80:
        mcts_score += 2.0
        reasons.append(
            f"Skewed folder distribution (Gini={profile.folder_gini:.2f}, "
            f"norm_entropy={profile.folder_entropy_norm:.2f}) favors MCTS UCB1 adaptive allocation."
        )
    else:
        beam_score += 1.5
        reasons.append(
            f"Balanced folder spread ({profile.top_folder_count} folders, "
            f"norm_entropy={profile.folder_entropy_norm:.2f}) favors Diverse Beam Search breadth."
        )

    # File-type mix: correspondence chains (.eml) vs. structured schedules (.xlsx)
    if profile.eml_ratio >= 0.12:
        mcts_score += 1.5
        reasons.append(
            f"High email/correspondence share ({profile.eml_ratio * 100:.1f}% .eml) indicates "
            f"multi-hop narrative chains suited to MCTS rollouts."
        )
    if profile.xlsx_ratio >= 0.15:
        beam_score += 1.5
        reasons.append(
            f"Strong spreadsheet/schedule share ({profile.xlsx_ratio * 100:.1f}% .xlsx) favors "
            f"parallel Diverse Beam Search financial cross-checks."
        )

    # Budget tightness relative to flat triage cost
    tight_budget = budget_usd is not None and budget_usd > 0 and profile.est_flat_triage_usd > (budget_usd * 0.65)
    if tight_budget:
        mcts_score += 2.5
        reasons.append(
            f"Tight budget (${budget_usd:.2f} vs. ~${profile.est_flat_triage_usd:.2f} est. flat triage) "
            f"favors budget-capped MCTS rollouts over broad sweeps."
        )

    # Concurrency favors parallel beam expansion
    if concurrency >= 8:
        beam_score += 1.0
        reasons.append(
            f"High concurrency ({concurrency}x) maximizes Diverse Beam Search parallel frontier throughput."
        )

    # Very large VDRs (>= 3,300 docs) with both wide breadth and high chain complexity -> Hybrid
    if (
        profile.doc_count >= VERY_LARGE_DOC_LIMIT
        and profile.top_folder_count >= 10
        and not tight_budget
        and abs(mcts_score - beam_score) <= 1.5
    ):
        reasons.append(
            f"Very large VDR ({profile.doc_count:,} docs, {profile.top_folder_count} folders) with "
            f"mixed breadth + chain signals: use Hybrid (Beam Depth-0 seeding -> MCTS deep rollouts)."
        )
        return StrategyRecommendation(
            strategy="hybrid_beam_mcts",
            confidence=0.82,
            rationale=reasons,
            recommended_params={
                "beam_width": min(14, max(8, profile.top_folder_count)),
                "beam_depth": 1,
                "mcts_rollouts": 48,
                "mcts_max_depth": 3,
                "hop_budget": 2,
            },
            profile=profile,
        )

    if mcts_score > beam_score:
        conf = min(0.95, 0.65 + 0.08 * (mcts_score - beam_score))
        return StrategyRecommendation(
            strategy="mcts",
            confidence=conf,
            rationale=reasons,
            recommended_params={
                "mcts_rollouts": 32 if tight_budget else 48,
                "mcts_max_depth": 3,
                "branch_factor": 3,
                "exploration_c": 1.414,
                "hop_budget": 2,
            },
            profile=profile,
        )

    conf = min(0.95, 0.65 + 0.08 * (beam_score - mcts_score))
    return StrategyRecommendation(
        strategy="beam_search",
        confidence=conf,
        rationale=reasons,
        recommended_params={
            "beam_width": min(12, max(8, profile.top_folder_count)),
            "beam_depth": 3,
            "branch_factor": 2,
            "diversity_penalty": 0.25,
            "hop_budget": 2,
        },
        profile=profile,
    )


def scan_all_tasks(
    tasks_root: Path,
    *,
    budget_usd: Optional[float] = None,
    concurrency: int = 6,
) -> List[Tuple[str, StrategyRecommendation]]:
    """Scan all Harvey Labs task `documents/` directories (zero `task.json` reads)."""
    results: List[Tuple[str, StrategyRecommendation]] = []
    for docs_dir in sorted(tasks_root.rglob("documents")):
        if not docs_dir.is_dir():
            continue
        rel = docs_dir.parent.relative_to(tasks_root)
        slug = str(rel).replace("\\", "/")
        prof = profile_vdr_corpus(docs_dir)
        rec = recommend_strategy(prof, budget_usd=budget_usd, concurrency=concurrency)
        results.append((slug, rec))
    return results


def main() -> None:
    ap = argparse.ArgumentParser(description="$0 zero-leakage VDR Strategy Router")
    ap.add_argument("--documents-dir", type=Path, default=None, help="Single VDR documents/ directory")
    ap.add_argument("--all", action="store_true", help="Scan all Harvey Labs tasks under dealroom_data/")
    ap.add_argument("--budget-usd", type=float, default=None, help="Optional budget cap in USD")
    ap.add_argument("--concurrency", type=int, default=6, help="LLM worker concurrency")
    ap.add_argument("--json", action="store_true", help="Emit JSON output")
    args = ap.parse_args()

    repo_root = Path(__file__).resolve().parent.parent.parent
    tasks_root = repo_root / "dealroom_data" / "harvey-labs" / "tasks"

    if args.documents_dir:
        prof = profile_vdr_corpus(args.documents_dir)
        rec = recommend_strategy(prof, budget_usd=args.budget_usd, concurrency=args.concurrency)
        if args.json:
            print(json.dumps(rec.to_dict(), indent=2))
        else:
            print(f"Strategy: {rec.strategy} (conf={rec.confidence:.2f})")
            print("Profile:", json.dumps(prof.to_dict()))
            for r in rec.rationale:
                print(" -", r)
        return

    rows = scan_all_tasks(tasks_root, budget_usd=args.budget_usd, concurrency=args.concurrency)
    if args.json:
        print(json.dumps({slug: rec.to_dict() for slug, rec in rows}, indent=2))
        return

    hdr = f"{'TASK':<44} {'DOCS':>5} {'FLDS':>4} {'GINI':>5} {'XLSX%':>6} {'EML%':>5} {'STRATEGY':<17} {'CONF':>4}"
    print(hdr)
    print("-" * len(hdr))
    for slug, rec in rows:
        p = rec.profile
        print(
            f"{slug:<44} {p.doc_count:>5} {p.top_folder_count:>4} "
            f"{p.folder_gini:>5.2f} {p.xlsx_ratio*100:>5.1f}% {p.eml_ratio*100:>4.1f}% "
            f"{rec.strategy:<17} {rec.confidence:>4.2f}"
        )


if __name__ == "__main__":
    main()
