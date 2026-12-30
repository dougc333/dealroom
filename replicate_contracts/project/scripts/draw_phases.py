"""Draw docs/phases.svg, the development phases, from docs/phases.json.

    uv run python scripts/draw_phases.py

One box per phase, coloured by its group, in the dark palette of the other
figures in docs/ (GitHub dark). Every phase listed is drawn as done.
"""

import json
from html import escape
from pathlib import Path

DOCS = Path(__file__).parents[1] / "docs"
WIDTH, X, BOX_W, BOX_H, GAP = 680, 40, 600, 50, 10
BACKGROUND, TEXT, LINE = "#0D1117", "#C9D1D9", "#888780"
# Per group: box fill, border and badge, title.
COLOURS = {
    "data": ("#0F2E25", "#3FB68B", "#7EE2B8"),
    "agent": ("#221F45", "#9D95F0", "#C4BEFF"),
    "quality": ("#3A2A12", "#E3A04A", "#F5C77E"),
}


def text(x: float, y: float, value: str, size: int, fill: str, extra: str = "") -> str:
    return f'<text x="{x}" y="{y}" font-size="{size}" fill="{fill}" {extra}>{escape(value)}</text>'


def draw(spec: dict) -> str:
    parts, y = [], 20
    for i, phase in enumerate(spec["phases"]):
        fill, accent, title = COLOURS[phase["group"]]
        if i:  # the line that joins it to the box above
            mid = WIDTH / 2
            parts.append(f'<line x1="{mid}" y1="{y - GAP}" x2="{mid}" y2="{y}" stroke="{LINE}" stroke-width="1"/>')
        box = f'x="{X}" y="{y}" width="{BOX_W}" height="{BOX_H}" rx="8"'
        parts.append(f'<rect {box} fill="{fill}" stroke="{accent}" stroke-width="0.8"/>')
        middle = 'dominant-baseline="central"'
        parts.append(text(X + 20, y + 20, phase["name"], 14, title, f'font-weight="bold" {middle}'))
        parts.append(text(X + 20, y + 38, f"Done when: {phase['done_when']}", 12, accent, middle))
        parts.append(f'<rect x="{X + 508}" y="{y + 13}" width="80" height="24" rx="12" fill="{accent}"/>')
        badge = f'font-weight="bold" text-anchor="middle" {middle}'
        parts.append(text(X + 548, y + 25, "✓ Done", 12, BACKGROUND, badge))
        y += BOX_H + GAP
    # The legend: one swatch per group, then the footer.
    y += 10
    for i, (group, label) in enumerate(spec["groups"].items()):
        fill, accent, _ = COLOURS[group]
        x = X + i * 170
        parts.append(f'<rect x="{x}" y="{y}" width="14" height="12" rx="2" fill="{fill}" stroke="{accent}"/>')
        parts.append(text(x + 20, y + 10, label, 12, TEXT))
    parts.append(text(X, y + 34, spec["footer"], 12, TEXT))
    height = y + 50
    head = (
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{WIDTH}" height="{height}" viewBox="0 0 {WIDTH} {height}" '
        'font-family="Helvetica, Arial, sans-serif">\n'
        f"<title>{escape(spec['title'])}</title>\n"
        f'<rect width="{WIDTH}" height="{height}" fill="{BACKGROUND}"/>'
    )
    return "\n".join([head, *parts, "</svg>\n"])


def main() -> None:
    spec = json.loads((DOCS / "phases.json").read_text())
    (DOCS / "phases.svg").write_text(draw(spec))
    print(f"written {DOCS / 'phases.svg'}")


if __name__ == "__main__":
    main()
