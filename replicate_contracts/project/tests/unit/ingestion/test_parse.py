"""Tests for turning a contract PDF into Markdown."""

import pytest
from paths import CUAD_DIR

from contract_graphrag.ingestion.parse import parse_pdf
from contract_graphrag.ingestion.subset import select_subset

needs_cuad = pytest.mark.skipif(not CUAD_DIR.exists(), reason="CUAD dataset not downloaded")

# A valid one-page PDF with no text on it: what a scanned page looks like
# when OCR is off. Written by hand so the test needs no extra library.
BLANK_PDF = (
    b"%PDF-1.4\n"
    b"1 0 obj<</Type/Catalog/Pages 2 0 R>>endobj\n"
    b"2 0 obj<</Type/Pages/Kids[3 0 R]/Count 1>>endobj\n"
    b"3 0 obj<</Type/Page/Parent 2 0 R/MediaBox[0 0 612 792]>>endobj\n"
    b"trailer<</Root 1 0 R>>\n"
    b"%%EOF\n"
)


@needs_cuad
def test_vitamin_shoppe_pdf_becomes_text():
    # Find the reference contract among the selected PDFs.
    pdf = next(p for p in select_subset(CUAD_DIR) if "VITAMINSHOPPE" in p.name.upper())
    markdown = parse_pdf(pdf)
    # A full contract, not an empty or truncated result.
    assert len(markdown) > 5_000
    # Both parties are named in the text.
    assert "Excite" in markdown
    assert "Vitamin Shoppe" in markdown


def test_pdf_without_text_raises(tmp_path):
    # tmp_path is a temporary folder that pytest creates and deletes.
    blank = tmp_path / "blank.pdf"
    blank.write_bytes(BLANK_PDF)
    # The error must name the file, so a failing contract is easy to find.
    with pytest.raises(ValueError, match=r"blank\.pdf"):
        parse_pdf(blank)
