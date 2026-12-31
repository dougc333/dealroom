"""One number per file of a data room, the same everywhere: in the manifest ("- [177] `path`"), in search results, in both harnesses.

Models copy long file names badly and sometimes invent one. A number is short, and a number that doesn't exist is noticed.
The number is the place of the file in the natural order of all paths, counted from 0, as in tools/room_manifest.py."""

from __future__ import annotations

import os
import re
from functools import lru_cache
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Tuple

from tools.bm25_docs import _natural

_NUMBER = re.compile(r"^\s*(?:file\s*)?[\[#]?\s*(\d{1,7})\s*\]?\s*$", re.I)


class FileNumbers:
    def __init__(self, paths: Iterable[str]) -> None:
        self.paths: List[str] = sorted(paths, key=_natural)
        self._number: Dict[str, int] = {p: n for n, p in enumerate(self.paths)}
        self._by_name: Dict[str, List[int]] = {}
        for n, p in enumerate(self.paths):
            self._by_name.setdefault(p.rsplit("/", 1)[-1].lower(), []).append(n)

    def number(self, path: str) -> Optional[int]:
        return self._number.get(path)

    def named(self, name: str) -> List[int]:
        """All files with this name, whatever their folder."""
        return self._by_name.get(str(name).rsplit("/", 1)[-1].lower(), [])

    def names(self) -> Iterable[str]:
        """Every file name in lower case, without its folder."""
        return self._by_name

    def path(self, ref: Any) -> Optional[str]:
        """The path for 177, "177", "[177]", "#177" or "file 177". None if it isn't a number at all. An unknown number is an error."""
        if isinstance(ref, bool) or ref is None:
            return None
        m = _NUMBER.match(str(ref))
        if not m:
            return None
        n = int(m[1])
        if n >= len(self.paths):
            raise FileNotFoundError(f"There is no file {n}. The numbers go from 0 to {len(self.paths) - 1}. Use a number from the manifest or a search result.")
        return self.paths[n]

    def name(self, ref: Any) -> str:
        """The path if `ref` is a number, otherwise `ref` as it is."""
        return self.path(ref) or str(ref if ref is not None else "").strip()

    def shown(self, path: str) -> str:
        n = self._number.get(path)
        return path if n is None else f"[{n}] {path}"


@lru_cache(maxsize=16)
def _of(paths: Tuple[str, ...]) -> FileNumbers:
    return FileNumbers(paths)


def of_paths(paths: Iterable[str]) -> FileNumbers:
    return _of(tuple(paths))


def of_folder(documents_dir: str | Path) -> FileNumbers:
    """The files on disk, chosen as in the manifest: no hidden files, no task.json."""
    root = Path(documents_dir).resolve()
    found = [os.path.relpath(os.path.join(d, f), root).replace(os.sep, "/") for d, _, files in os.walk(root) for f in files if not f.startswith(".") and f != "task.json"]
    return _of(tuple(sorted(found)))


def ranges(numbers: Iterable[int]) -> str:
    """1, 2, 3, 7 -> "1-3, 7"."""
    out: List[List[int]] = []
    for n in sorted(set(numbers)):
        if out and n == out[-1][1] + 1:
            out[-1][1] = n
        else:
            out.append([n, n])
    return ", ".join(str(a) if a == b else f"{a}-{b}" for a, b in out)


def from_ranges(text: str) -> List[int]:
    out: List[int] = []
    for a, b in re.findall(r"(\d+)(?:-(\d+))?", text):
        out += range(int(a), int(b or a) + 1)
    return out
