"""Every relative link and image of the Markdown docs points to a file that
exists: phase 15 moved sections between files, and a moved link is easy to
break without seeing it."""

import re
from pathlib import Path

ROOT = Path(__file__).parents[2]
DOCS = [ROOT / "README.md", *sorted((ROOT / "docs").glob("*.md")), *sorted((ROOT / "docs" / "evaluation").glob("*.md"))]
# [text](target) and ![alt](target), and src="..." or href="..." in HTML.
LINK = re.compile(r"\]\(([^)\s]+)\)|(?:src|href)=\"([^\"]+)\"")
FENCE = re.compile(r"^```.*?^```", re.MULTILINE | re.DOTALL)  # code blocks: neither links nor headings


def slug(heading: str) -> str:
    """The anchor GitHub gives a heading: lower case, punctuation dropped,
    spaces as dashes."""
    return re.sub(r"[^\w\- ]", "", heading.lower()).replace(" ", "-")


def anchors(doc: Path) -> set[str]:
    text = FENCE.sub("", doc.read_text())
    return {slug(h.strip()) for h in re.findall(r"^#+ (.+)$", text, re.MULTILINE)}


def broken(doc: Path) -> list[str]:
    found = []
    for match in LINK.finditer(FENCE.sub("", doc.read_text())):
        link = match.group(1) or match.group(2)
        if re.match(r"[a-z]+:", link):  # http(s): and mailto: are not checked here
            continue
        path, _, anchor = link.partition("#")
        target = doc.parent / path if path else doc
        if not target.exists() or (anchor and target.suffix == ".md" and anchor not in anchors(target)):
            found.append(link)
    return found


def test_every_relative_link_of_the_docs_exists():
    assert {str(doc.relative_to(ROOT)): broken(doc) for doc in DOCS if broken(doc)} == {}


def test_a_broken_href_or_anchor_is_found(tmp_path):
    # Review finding 4 of phase 15: href="..." and #anchors went unchecked.
    (tmp_path / "other.md").write_text("# Other page\n\n## Get started\n")
    doc = tmp_path / "doc.md"
    doc.write_text(
        "# Doc\n\n## Results\n\n"
        '[ok](other.md#get-started) [ok](#results) <a href="other.md">ok</a>\n'
        '[bad](other.md#no-such-section) [bad](#nowhere) <a href="NOPE">bad</a>\n'
        "```bash\n# a comment, not a heading\n[in code](skipped.md)\n```\n"
    )
    assert broken(doc) == ["other.md#no-such-section", "#nowhere", "NOPE"]


def test_headings_become_github_anchors():
    assert slug("6.2 `POST /ask`") == "62-post-ask"
    assert slug("Data, credits and license") == "data-credits-and-license"
    assert slug("9. Development phases") == "9-development-phases"
