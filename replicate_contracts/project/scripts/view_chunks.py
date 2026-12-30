"""Build a local HTML page to review the saved chunks by eye.

Reads the JSON files written by `preview_chunks.py --save` (one per contract)
and writes data/interim/chunks.html: a list of contracts, then each contract's
chunks as cards with index, section, size and full text. The part of a chunk
that repeats the end of the previous one (the overlap) is highlighted.
The page is a single file with no internet access needed; it is not versioned.

Usage (from the repository root):
    uv run python scripts/preview_chunks.py --all --save   # write the JSON first
    uv run python scripts/view_chunks.py
    open data/interim/chunks.html
"""

import json
from html import escape
from pathlib import Path

CHUNKS_DIR = Path("data/interim/chunks")
OUTPUT = Path("data/interim/chunks.html")
OVERLAP = 300  # must match split_into_chunks' default overlap

# Dark theme; the overlap is shown in amber so it stands out from the text.
STYLE = """
body { background: #0f1115; color: #d8dee9; font: 15px/1.5 -apple-system, sans-serif;
       max-width: 960px; margin: 0 auto; padding: 24px; }
a { color: #88c0d0; }
h1 { margin-bottom: 4px; }
h2 { margin-top: 48px; border-bottom: 1px solid #333; padding-bottom: 6px; }
.toc li { margin: 2px 0; }
.meta { color: #8a93a6; font-size: 13px; }
.card { background: #171a21; border: 1px solid #2a2f3a; border-radius: 8px;
        margin: 14px 0; padding: 12px 16px; }
.card header { display: flex; gap: 12px; align-items: baseline; margin-bottom: 8px; }
.idx { color: #8a93a6; font-family: monospace; }
.section { font-weight: 600; }
.size { margin-left: auto; color: #8a93a6; font-size: 13px; }
pre { white-space: pre-wrap; word-wrap: break-word; margin: 0;
      font: 13px/1.5 ui-monospace, monospace; }
.overlap { background: #3b2f12; color: #ebcb8b; }
"""


def chunk_card(chunk: dict, previous: dict | None) -> str:
    """One chunk as an HTML card, with its overlap highlighted when present."""
    text = chunk["text"]
    # The overlap exists when this chunk starts with the last OVERLAP
    # characters of the previous one (a long section split in windows).
    head = text[:OVERLAP]
    if previous and len(text) > OVERLAP and previous["text"].endswith(head):
        body = f'<span class="overlap">{escape(head)}</span>{escape(text[OVERLAP:])}'
    else:
        body = escape(text)  # escape: "<" or "&" in a contract must not break the page

    section = escape(chunk["section"] or "(preamble)")
    return (
        f'<div class="card"><header><span class="idx">#{chunk["index"]}</span>'
        f'<span class="section">{section}</span>'
        f'<span class="size">{len(text):,} chars</span></header>'
        f"<pre>{body}</pre></div>"
    )


def main() -> None:
    files = sorted(CHUNKS_DIR.glob("*.json"))
    if not files:
        raise SystemExit(f"No chunks in {CHUNKS_DIR}; run preview_chunks.py --all --save first")

    toc, sections, total = [], [], 0
    for n, path in enumerate(files):
        chunks = json.loads(path.read_text(encoding="utf-8"))
        total += len(chunks)
        anchor = f"c{n}"  # a short id so the list can link to the contract

        toc.append(
            f'<li><a href="#{anchor}">{escape(path.stem)}</a> <span class="meta">{len(chunks)} chunks</span></li>'
        )
        cards = [chunk_card(c, chunks[i - 1] if i else None) for i, c in enumerate(chunks)]
        sections.append(
            f'<h2 id="{anchor}">{escape(path.stem)}</h2>'
            f'<p class="meta">{len(chunks)} chunks · <a href="#top">back to top</a></p>' + "".join(cards)
        )

    page = (
        f'<!DOCTYPE html><html lang="en"><head><meta charset="utf-8">'
        f"<title>Chunks review</title><style>{STYLE}</style></head><body>"
        f'<h1 id="top">Chunks review</h1>'
        f'<p class="meta">{len(files)} contracts · {total} chunks · '
        f'<span class="overlap">highlighted</span> = overlap with the previous chunk</p>'
        f'<ul class="toc">{"".join(toc)}</ul>{"".join(sections)}</body></html>'
    )
    OUTPUT.write_text(page, encoding="utf-8")
    print(f"Wrote {OUTPUT} ({len(files)} contracts, {total} chunks)")


if __name__ == "__main__":
    main()
