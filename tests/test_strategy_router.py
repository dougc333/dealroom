"""Unit tests for the $0 zero-leakage VDR Strategy Router."""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from dealroom_harness.pipelines.strategy_router import (
    CorpusProfile,
    profile_vdr_corpus,
    recommend_strategy,
)

RIDGELINE_DOCS = (
    Path(__file__).resolve().parent.parent
    / "dealroom_data"
    / "harvey-labs"
    / "tasks"
    / "corporate-ma"
    / "review-data-room-red-flag-review"
    / "documents"
)


class TestStrategyRouter(unittest.TestCase):
    def test_small_room_selects_flat_exhaustive_without_reading_task_json(self) -> None:
        prof = profile_vdr_corpus(RIDGELINE_DOCS)
        self.assertEqual(prof.doc_count, 13)
        rec = recommend_strategy(prof, budget_usd=5.0, concurrency=6)
        self.assertEqual(rec.strategy, "flat_exhaustive")
        self.assertGreaterEqual(rec.confidence, 0.95)

    def test_profile_ignores_task_json_and_hidden_files(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            (root / "task.json").write_text('{"criteria": ["secret"]}', encoding="utf-8")
            (root / ".DS_Store").write_text("hidden", encoding="utf-8")
            (root / "1.0 Corp").mkdir()
            (root / "1.0 Corp" / "a.docx").write_text("doc", encoding="utf-8")
            (root / "2.0 Fin").mkdir()
            (root / "2.0 Fin" / "b.xlsx").write_text("sheet", encoding="utf-8")

            prof = profile_vdr_corpus(root)
            self.assertEqual(prof.doc_count, 2)
            self.assertEqual(prof.top_folder_count, 2)
            self.assertEqual(prof.xlsx_count, 1)

    def test_large_vdr_selects_matter_dossier_audit(self) -> None:
        prof = CorpusProfile(
            documents_dir="/tmp/vdr",
            doc_count=2600,
            total_bytes=120_000_000,
            top_folder_count=12,
            max_folder_depth=3,
            xlsx_count=650,  # 25% xlsx
            eml_count=100,   # 3.8% eml
            doc_text_count=1850,
            folder_entropy_norm=0.95,
            folder_gini=0.18,
        )
        rec = recommend_strategy(prof, budget_usd=10.0, concurrency=12)
        self.assertEqual(rec.strategy, "matter_dossier_audit")
        self.assertEqual(rec.recommended_params["max_canonical_matters"], 45)

    def test_tight_budget_vdr_caps_canonical_matters(self) -> None:
        prof = CorpusProfile(
            documents_dir="/tmp/vdr",
            doc_count=3100,
            total_bytes=150_000_000,
            top_folder_count=14,
            max_folder_depth=4,
            xlsx_count=200,   # 6.5% xlsx
            eml_count=600,    # 19.4% eml
            doc_text_count=2300,
            folder_entropy_norm=0.68,
            folder_gini=0.48,
        )
        rec = recommend_strategy(prof, budget_usd=2.0, concurrency=6)
        self.assertEqual(rec.strategy, "matter_dossier_audit")
        self.assertEqual(rec.recommended_params["max_canonical_matters"], 28)

    def test_very_large_vdr_increases_canonical_matters(self) -> None:
        prof = CorpusProfile(
            documents_dir="/tmp/vdr",
            doc_count=3800,
            total_bytes=200_000_000,
            top_folder_count=14,
            max_folder_depth=4,
            xlsx_count=600,
            eml_count=550,
            doc_text_count=2650,
            folder_entropy_norm=0.88,
            folder_gini=0.30,
        )
        rec = recommend_strategy(prof, budget_usd=15.0, concurrency=6)
        self.assertEqual(rec.strategy, "matter_dossier_audit")
        self.assertEqual(rec.recommended_params["max_canonical_matters"], 50)


if __name__ == "__main__":
    unittest.main()
