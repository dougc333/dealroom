"""The quote check: a finding the agent reports must come with words that are really in the file. No model, no cost.

The comparison is word for word. Only things that don't change the meaning are ignored: spaces, line breaks, upper and
lower case, punctuation, and the commas inside a number. The pipelines use the looser
`data.verify_quote_in_text`, which forgives small typing differences but not another number."""

from __future__ import annotations

import difflib
import re
from functools import lru_cache
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from tools.file_numbers import of_folder

MIN_WORDS, MAX_CHARS = 3, 1200
_TOKEN = re.compile(r"\d[\d,]*(?:\.\d+)?|[^\W\d_]+")
_LINE_NUMBER = re.compile(r"^\s*\d+:\s+", re.M)  # read_doc puts one before every line


class NotProven(ValueError):
    """The message goes back to the model, so it says what to do next."""


def _words(text: str) -> str:
    return " " + " ".join(t.replace(",", "") for t in _TOKEN.findall((text or "").lower())) + " "


def _files(root: Path) -> List[Path]:
    return [p for p in root.rglob("*") if p.is_file() and not p.name.startswith((".", "~$")) and p.name != "task.json"]


def resolve_file(name: str | int, documents_dir: str | Path) -> List[Path]:
    """The files with this number, path or name. If there are none, the error suggests the closest real names, with numbers."""
    root = Path(documents_dir).resolve()
    numbers = of_folder(root)
    raw = numbers.name(name)
    if raw:
        target = (root / raw).resolve()
        if target.is_file() and root in target.parents and target.name != "task.json":
            return [target]
    files = _files(root)
    low = Path(raw).name.lower()
    same = [p for p in files if p.name.lower() == low]
    if same:
        return same
    names = {p.name.lower(): p.relative_to(root).as_posix() for p in files}
    stem = Path(low).stem
    near = difflib.get_close_matches(low, names, n=5, cutoff=0.5)
    wanted = {w for w in re.findall(r"[a-z]{4,}|\d{4}", stem)}
    if len(near) < 5 and wanted:
        ranked = sorted(names, key=lambda n: (-sum(w in n for w in wanted), n))
        near += [n for n in ranked if n not in near and any(w in n for w in wanted)][: 5 - len(near)]
    hint = f"Closest real files: {[numbers.shown(names[n]) for n in near]}. Use the number." if near else "Use a file number from the manifest or a search result."
    raise FileNotFoundError(f"Document not found: {raw!r}. {hint}")


@lru_cache(maxsize=64)
def _lines(path: str, changed: int) -> Tuple[str, ...]:
    from dealroom_harness import data

    p = Path(path)
    ext = p.suffix.lower()
    if ext == ".docx":
        return tuple(data.extract_docx_lines(p))
    if ext == ".pptx":
        return tuple(data.extract_pptx_lines(p))
    if ext == ".xlsx":
        return tuple(data._extract_xlsx(p)[0])
    if ext == ".eml":
        return tuple(data._extract_eml(p, p.name, 1)[0])
    return tuple(data._extract_text_lines(p))


def file_lines(path: Path) -> List[str]:
    """The text of a file, the same as in the search index. read_doc shows these lines, so a quote from it can be found again."""
    return list(_lines(str(path), path.stat().st_mtime_ns))


def _find(quote: str, path: Path) -> Optional[Tuple[str, int]]:
    """(quote, line number) if the quote is in the file."""
    lines = file_lines(path)
    for text in dict.fromkeys((quote, _LINE_NUMBER.sub("", quote))):
        wanted, parts = _words(text), [_words(line)[1:] for line in lines]
        at = (" " + "".join(p if p.strip() else "" for p in parts)).find(wanted) if wanted.strip() else -1
        if at >= 0:
            seen = 0
            for n, part in enumerate(parts, 1):
                seen += len(part) if part.strip() else 0
                if seen > at:
                    return text.strip(), n
    # Cells copied from read_range or query_sql, "name | amount": all of them must be in one row. The row itself becomes the quote.
    cells = [_words(c) for c in quote.split("|") if _words(c).strip()]
    if path.suffix.lower() == ".xlsx" and len(cells) >= 2:
        for n, line in enumerate(lines, 1):
            row = _words(line)
            if all(c in row for c in cells):
                return line[:MAX_CHARS], n
    return None


def check_quotes(quotes: Any, documents_dir: str | Path) -> List[Dict[str, str]]:
    """Returns the quotes with their place in the file, or raises NotProven. One wrong quote is enough to refuse."""
    if not isinstance(quotes, list) or not quotes:
        raise NotProven("NOT SAVED: a finding needs proof. Add 'quotes': [{\"file\": <file number>, \"quote\": \"<words copied from that file>\"}].")
    root = Path(documents_dir).resolve()
    numbers = of_folder(root)
    out: List[Dict[str, str]] = []
    for n, q in enumerate(quotes, 1):
        q = q if isinstance(q, dict) else {}
        name, quote = str(q.get("file") if q.get("file") is not None else q.get("doc_id") or "").strip(), str(q.get("quote") or "").strip()
        if len(_words(quote).split()) < MIN_WORDS:
            raise NotProven(f"NOT SAVED: quote {n} is too short to prove anything. Copy at least {MIN_WORDS} words.")
        if len(quote) > MAX_CHARS:
            raise NotProven(f"NOT SAVED: quote {n} is too long. Copy only the sentence or the row that proves it.")
        try:
            files = resolve_file(name, root)
        except FileNotFoundError as exc:
            raise NotProven(f"NOT SAVED: {exc}") from None
        hit = next(((p, h) for p in files for h in [_find(quote, p)] if h), None)
        if hit is None:
            raise NotProven(
                f"NOT SAVED: quote {n} isn't in {', '.join(numbers.shown(p.relative_to(root).as_posix()) for p in files)}. Copy the words exactly from a result of read_doc, without '...' and without "
                "changing a number. For Excel, read_doc shows each row with its headings. If the file doesn't say it, don't report it."
            )
        out.append({"doc_id": hit[0].relative_to(root).as_posix(), "location": f"line {hit[1][1]}", "quote": hit[1][0]})
    return out
