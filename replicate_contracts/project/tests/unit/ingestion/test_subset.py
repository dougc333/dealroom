"""Tests for the selection of the CUAD contract subset."""

import pytest
from paths import CUAD_DIR

from contract_graphrag.ingestion.subset import select_subset

# The dataset is not in Git; skip these tests instead of failing on machines
# (such as CI) where it was not downloaded.
pytestmark = pytest.mark.skipif(not CUAD_DIR.exists(), reason="CUAD dataset not downloaded")


def test_subset_has_the_seven_groups():
    pdfs = select_subset(CUAD_DIR)
    names = [p.name.upper() for p in pdfs]
    # 30 contracts, all existing PDF files.
    assert len(pdfs) == 30
    assert all(p.exists() and p.suffix.lower() == ".pdf" for p in pdfs)
    # The contract used as the reference in every phase is present.
    assert any("VITAMINSHOPPE" in n for n in names)
    # Spot-check one group: the four parts of the Cardlytics agreement.
    assert sum("CARDLYTICS" in n for n in names) == 4


def test_subset_is_sorted_and_unique():
    # Same order on every run, and no contract listed twice.
    pdfs = select_subset(CUAD_DIR)
    assert pdfs == sorted(set(pdfs))
