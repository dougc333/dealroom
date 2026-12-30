"""Turn a contract PDF into Markdown text.

Only the text already inside the PDF is read. OCR (reading text from images
of scanned pages) belongs to another team and is switched off here.
"""

from pathlib import Path

from liteparse import LiteParse


def parse_pdf(pdf_path: Path) -> str:
    """Return the text of a PDF as Markdown.

    Raises ValueError, naming the file, when the PDF has no text layer
    (for example a scanned document), since there is nothing to ingest.
    """
    # output_format="markdown": headings and paragraphs come out as Markdown,
    #   which helps chunking find section boundaries (Task 3).
    # ocr_enabled=False: LiteParse runs OCR by default; we never want it.
    # quiet=True: no progress bars in the terminal.
    parser = LiteParse(output_format="markdown", ocr_enabled=False, quiet=True)
    result = parser.parse(pdf_path)

    # A PDF with no text layer still yields some Markdown: LiteParse wraps the
    # empty page in a code fence ("```text" ... "```"). Ignore the fence lines
    # and check whether any real content is left.
    content = [line for line in result.text.splitlines() if not line.startswith("```")]
    if not "".join(content).strip():
        raise ValueError(f"No text found in {pdf_path.name} (scanned PDF?)")
    return result.text
