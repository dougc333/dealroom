"""Unit tests for persistent SQLite Entity & Materiality-Prior Graph."""

from __future__ import annotations

from pathlib import Path

from dealroom_harness.pipelines.entity_graph import (
    EntityGraphIndex,
    save_entity_graph_sqlite,
)
from dealroom_harness.types import DocRecord


def _make_sample_docs() -> list[DocRecord]:
    return [
        DocRecord(
            doc_id="4.0 Financial/oibda-bridge-fy2023.xlsx",
            rel_path="4.0 Financial/oibda-bridge-fy2023.xlsx",
            title="FY2023 Adjusted OIBDA Bridge",
            ext=".xlsx",
            doc_type="spreadsheet",
            is_anchor=False,
            text=(
                "Adjusted OIBDA overstatement of $303 million. "
                "Contract HAL-MPX-2019-0422 co-financing participation with Halcyon Pictures "
                "not accrued on trial balance ($54.6 million). Cablecrest service-level credit underaccrual."
            ),
            lines=[],
        ),
        DocRecord(
            doc_id="6.0 Commercial/cablecrest-rate-amendment.docx",
            rel_path="6.0 Commercial/cablecrest-rate-amendment.docx",
            title="Cablecrest Rate Amendment",
            ext=".docx",
            doc_type="contract",
            is_anchor=False,
            text=(
                "Effective July 1, 2024, Cablecrest rate amendment reduces monthly fee by 4.0% "
                "and triggers Most Favored Nation (MFN) rights for PrismStream ($42.8 million impact)."
            ),
            lines=[],
        ),
        DocRecord(
            doc_id="6.0 Commercial/prismstream-mfn-agreement.docx",
            rel_path="6.0 Commercial/prismstream-mfn-agreement.docx",
            title="PrismStream Affiliation Agreement",
            ext=".docx",
            doc_type="contract",
            is_anchor=False,
            text=(
                "PrismStream MFN clause matches any rate reduction granted to Cablecrest. "
                "No MFN waiver executed as of signing."
            ),
            lines=[],
        ),
        DocRecord(
            doc_id="7.0 Content/halcyon-cofinancing-agreement.docx",
            rel_path="7.0 Content/halcyon-cofinancing-agreement.docx",
            title="Halcyon Co-Financing Agreement",
            ext=".docx",
            doc_type="contract",
            is_anchor=False,
            text=(
                "Under Agreement HAL-MPX-2019-0422, Halcyon Pictures holds a 45% co-financing "
                "participation share in Meridian Pictures franchise ultimates ($54.6 million)."
            ),
            lines=[],
        ),
        DocRecord(
            doc_id="1.0 Corporate/office-parking-policy.docx",
            rel_path="1.0 Corporate/office-parking-policy.docx",
            title="Office Parking Policy",
            ext=".docx",
            doc_type="policy",
            is_anchor=False,
            text="Employees may park in Lot B between 8am and 6pm.",
            lines=[],
        ),
    ]


def test_save_and_query_entity_graph_sqlite(tmp_path: Path) -> None:
    docs = _make_sample_docs()
    db_path = tmp_path / "entity_graph.sqlite"
    saved = save_entity_graph_sqlite(docs, db_path, fingerprint="abc123")
    assert saved.is_file()

    graph = EntityGraphIndex(saved)
    assert graph.n_docs == 5
    assert graph.meta["fingerprint"] == "abc123"

    top = graph.top_candidate_docs(limit=5)
    assert len(top) == 5
    # High-signal financial/commercial docs should rank well above parking policy
    assert top[-1].doc_id == "1.0 Corporate/office-parking-policy.docx"
    assert top[0].prior_score > top[-1].prior_score

    # Contract ID cross-reference hop: oibda-bridge -> halcyon-cofinancing via HAL-MPX-2019-0422
    rel = graph.related_docs(["4.0 Financial/oibda-bridge-fy2023.xlsx"], limit=4)
    rel_ids = [h.doc_id for h in rel]
    assert "7.0 Content/halcyon-cofinancing-agreement.docx" in rel_ids
    hal_hit = next(h for h in rel if h.doc_id == "7.0 Content/halcyon-cofinancing-agreement.docx")
    assert "HAL-MPX-2019-0422" in hal_hit.shared_entities

    # Entity lookup: PrismStream -> links amendment & MFN agreement
    ps_hits = graph.docs_for_entities(["PrismStream"], limit=4)
    ps_ids = {h.doc_id for h in ps_hits}
    assert "6.0 Commercial/cablecrest-rate-amendment.docx" in ps_ids
    assert "6.0 Commercial/prismstream-mfn-agreement.docx" in ps_ids
