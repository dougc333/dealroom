"""Chunked room search index with bounded snippets (150 tokens, or one whole paragraph) and 1,500-token read windows."""

from __future__ import annotations

from array import array
from collections import defaultdict
from dataclasses import dataclass
import hashlib
import heapq
import os
from pathlib import Path
import itertools
import sqlite3
import sys
from typing import Any, Dict, List, Optional, Set, Tuple
import zlib

from dealroom_harness.pipelines.bm25 import B, K1, BM25Index, build_bm25, search_bm25
from dealroom_harness.tokenizer import tokenize
from dealroom_harness.tokens import count_tokens
from dealroom_harness.types import DocRecord, DocWindow, SearchResult


@dataclass
class _ChunkMeta:
    doc_id: str
    rel_path: str
    title: str
    start_line: int  # 1-indexed
    end_line: int  # 1-indexed
    lines: List[str]


@dataclass
class RoomIndex:
    docs_by_id: Dict[str, DocRecord]
    doc_ids: List[str]
    doc_bm25: BM25Index
    chunks: List[_ChunkMeta]
    chunk_bm25: BM25Index


def _doc_lines(doc: DocRecord) -> List[str]:
    return doc.lines if doc.lines else (doc.text.splitlines() if doc.text else [])


def _chunk_document(
    doc: DocRecord,
    *,
    max_words: int = 200,
    overlap_lines: int = 2,
) -> List[_ChunkMeta]:
    lines = _doc_lines(doc)
    if not lines:
        return []
    out: List[_ChunkMeta] = []
    i = 0
    n = len(lines)
    while i < n:
        cur: List[str] = []
        words = 0
        start = i
        while i < n:
            w = len(lines[i].split())
            if cur and words + w > max_words:
                break
            cur.append(lines[i])
            words += w
            i += 1
        out.append(
            _ChunkMeta(
                doc_id=doc.doc_id,
                rel_path=doc.rel_path,
                title=doc.title,
                start_line=start + 1,
                end_line=i,
                lines=cur,
            )
        )
        if i < n and overlap_lines > 0:
            i = max(start + 1, i - overlap_lines)
    return out


def build_room_index(docs: List[DocRecord]) -> RoomIndex:
    """Build both chunk-level and doc-level BM25 indices over `docs`."""
    docs_by_id: Dict[str, DocRecord] = {}
    doc_ids: List[str] = []
    doc_texts: List[str] = []
    chunks: List[_ChunkMeta] = []
    chunk_texts: List[str] = []

    for doc in docs:
        docs_by_id[doc.doc_id] = doc
        doc_ids.append(doc.doc_id)
        doc_texts.append(f"{doc.rel_path}\n{doc.title}\n{doc.text}")
        doc_chunks = _chunk_document(doc)
        for ch in doc_chunks:
            chunks.append(ch)
            chunk_texts.append(f"{doc.rel_path}\n" + "\n".join(ch.lines))

    return RoomIndex(
        docs_by_id=docs_by_id,
        doc_ids=doc_ids,
        doc_bm25=build_bm25(doc_texts),
        chunks=chunks,
        chunk_bm25=build_bm25(chunk_texts),
    )


def _folder_matches(rel_path: str, folder: str) -> bool:
    norm = folder.strip().strip("/").lower()
    if not norm or norm == ".":
        return True
    rp = rel_path.lower()
    return rp == norm or rp.startswith(norm + "/") or rp.startswith(norm)


def _clip_line_around_query(line: str, q_terms: Set[str], max_tokens: int) -> str:
    max_chars = max_tokens * 4
    if count_tokens(line) <= max_tokens:
        return line
    low = line.lower()
    hit_pos = -1
    for term in sorted(q_terms, key=len, reverse=True):
        pos = low.find(term)
        if pos != -1:
            hit_pos = pos
            break
    if hit_pos == -1:
        clipped = line[:max_chars]
    else:
        start = max(0, hit_pos - max_chars // 3)
        end = min(len(line), start + max_chars)
        start = max(0, end - max_chars)
        clipped = line[start:end]
    while clipped and count_tokens(clipped) > max_tokens:
        clipped = clipped[:-4]
    return clipped.strip()


MAX_PARAGRAPH_TOKENS = 400


def _grounded_snippet(
    chunk: _ChunkMeta,
    q_terms: Set[str],
    max_tokens: int = 150,
) -> Tuple[int, str]:
    """Select lines around the best match: up to `max_tokens`, or one whole paragraph up to `MAX_PARAGRAPH_TOKENS`."""
    lines = chunk.lines
    if not lines:
        return chunk.start_line, ""

    best_idx = 0
    best_overlap = -1
    best_len_bonus = -1
    for idx, ln in enumerate(lines):
        ltoks = set(tokenize(ln))
        overlap = len(q_terms & ltoks)
        if overlap > best_overlap or (overlap == best_overlap and len(ltoks) > best_len_bonus):
            best_overlap = overlap
            best_len_bonus = len(ltoks)
            best_idx = idx

    # A paragraph a little over budget is returned whole: cutting it can drop the sentence that completes the fact.
    if max_tokens < count_tokens(lines[best_idx]) <= MAX_PARAGRAPH_TOKENS:
        return chunk.start_line + best_idx, lines[best_idx]

    # If the single best line still exceeds budget, window directly within it.
    if count_tokens(lines[best_idx]) > max_tokens:
        return (
            chunk.start_line + best_idx,
            _clip_line_around_query(lines[best_idx], q_terms, max_tokens),
        )

    lo = best_idx
    hi = best_idx
    # Expand symmetrically to gather context around the matching line while staying <= max_tokens.
    while True:
        expanded = False
        if hi + 1 < len(lines):
            cand = "\n".join(lines[lo : hi + 2])
            if count_tokens(cand) <= max_tokens:
                hi += 1
                expanded = True
        if lo - 1 >= 0:
            cand = "\n".join(lines[lo - 1 : hi + 1])
            if count_tokens(cand) <= max_tokens:
                lo -= 1
                expanded = True
        if not expanded:
            break

    snippet = "\n".join(lines[lo : hi + 1])
    return chunk.start_line + lo, snippet


def search_room(
    index: Any,
    query: str,
    k: int = 8,
    folder: Optional[str] = None,
) -> List[SearchResult]:
    """Search room chunks via BM25, returning top-`k` grounded snippets (see `_grounded_snippet`)."""
    if isinstance(index, SQLiteRoomIndex):
        return index.search(query, k=k, folder=folder)
    if k <= 0 or not query or not index.chunks:
        return []

    q_terms = set(tokenize(query))
    if not q_terms:
        return []

    # Score full candidate pool when folder-filtering so relevant hits aren't dropped;
    # otherwise pull enough candidates to diversify across distinct documents.
    pool_k = len(index.chunks) if folder else min(len(index.chunks), max(k * 12, 80))
    raw_hits = search_bm25(index.chunk_bm25, query, k=pool_k)
    if not raw_hits:
        return []

    results: List[SearchResult] = []
    seen_docs: Set[str] = set()
    secondary: List[Tuple[_ChunkMeta, float]] = []

    for chunk_idx, score in raw_hits:
        ch = index.chunks[chunk_idx]
        if folder and not _folder_matches(ch.rel_path, folder):
            continue
        if ch.doc_id in seen_docs:
            secondary.append((ch, score))
            continue
        seen_docs.add(ch.doc_id)
        start_line, snippet = _grounded_snippet(ch, q_terms, max_tokens=150)
        results.append(
            {
                "doc_id": ch.doc_id,
                "title": ch.title,
                "start_line": start_line,
                "snippet": snippet,
                "score": round(score, 6),
            }
        )
        if len(results) >= k:
            return results

    # If fewer than `k` unique documents matched, fill remaining slots with next-best chunks.
    for ch, score in secondary:
        start_line, snippet = _grounded_snippet(ch, q_terms, max_tokens=150)
        results.append(
            {
                "doc_id": ch.doc_id,
                "title": ch.title,
                "start_line": start_line,
                "snippet": snippet,
                "score": round(score, 6),
            }
        )
        if len(results) >= k:
            break
    return results


def read_doc(
    index: Any,
    doc_id: str,
    start_line: int = 1,
    max_window_tokens: int = 1500,
) -> DocWindow:
    """Read a bounded `<= max_window_tokens` window starting at 1-indexed `start_line`."""
    if isinstance(index, SQLiteRoomIndex):
        return index.read_doc(doc_id, start_line=start_line, max_window_tokens=max_window_tokens)
    doc = index.docs_by_id.get(doc_id)
    if doc is None:
        raise LookupError(f"Unknown doc_id: {doc_id!r}")

    lines = _doc_lines(doc)
    total_lines = len(lines)
    if start_line < 1:
        raise ValueError(f"start_line must be >= 1, got {start_line}")
    if total_lines == 0:
        if start_line > 1:
            raise ValueError(f"start_line {start_line} exceeds total_lines {total_lines}")
        return {
            "doc_id": doc_id,
            "start_line": 1,
            "end_line": 0,
            "total_lines": 0,
            "text": "",
        }
    if start_line > total_lines:
        raise ValueError(f"start_line {start_line} exceeds total_lines {total_lines} for {doc_id!r}")

    if max_window_tokens <= 0:
        max_window_tokens = 1

    buf: List[str] = []
    idx = start_line - 1
    while idx < total_lines:
        candidate = "\n".join(buf + [lines[idx]])
        if buf and count_tokens(candidate) > max_window_tokens:
            break
        buf.append(lines[idx])
        idx += 1
        if len(buf) == 1 and count_tokens(buf[0]) > max_window_tokens:
            # Ensure a single very long line still obeys max_window_tokens strictly.
            max_chars = max_window_tokens * 4
            clipped = buf[0][:max_chars]
            while clipped and count_tokens(clipped) > max_window_tokens:
                clipped = clipped[:-4]
            buf[0] = clipped
            break

    text = "\n".join(buf)
    end_line = start_line + len(buf) - 1
    return {
        "doc_id": doc_id,
        "start_line": start_line,
        "end_line": end_line,
        "total_lines": total_lines,
        "text": text,
    }


# ---------- Persistent On-Disk SQLite BM25 Index (Option 1) ----------

REPO_ROOT = Path(__file__).resolve().parent.parent.parent
DEFAULT_INDEXES_DIR = REPO_ROOT / "indexes"
SQLITE_SCHEMA_VERSION = "1"


def _pack_postings(plist: List[Tuple[int, int]]) -> bytes:
    arr = array("I")
    for cid, tf in plist:
        arr.append(cid)
        arr.append(tf)
    return zlib.compress(arr.tobytes(), level=1)


def _unpack_postings(blob: bytes) -> array:
    arr = array("I")
    arr.frombytes(zlib.decompress(blob))
    return arr


def _vdr_slug_and_fingerprint(docs_dir: Path) -> Tuple[str, str]:
    p = docs_dir.resolve()
    parts = p.parts
    if len(parts) >= 3 and parts[-1] == "documents":
        slug = f"{parts[-3]}__{parts[-2]}"
    else:
        slug = p.name
    h = hashlib.sha256()
    files = sorted(
        f for f in p.rglob("*") if f.is_file() and not f.name.startswith(".") and f.name != "task.json"
    )
    h.update(str(len(files)).encode("utf-8"))
    for f in files[:250]:
        st = f.stat()
        h.update(f"{f.relative_to(p)}:{st.st_size}:{int(st.st_mtime)}".encode("utf-8"))
    return slug, h.hexdigest()[:16]


def save_room_index_sqlite(
    index: RoomIndex,
    db_path: str | Path,
    *,
    fingerprint: str = "",
) -> Path:
    """Atomically persist a `RoomIndex` (docs, chunks, and exact BM25 postings) to SQLite."""
    target = Path(db_path).resolve()
    target.parent.mkdir(parents=True, exist_ok=True)
    tmp = target.with_suffix(".sqlite.tmp")
    if tmp.exists():
        tmp.unlink()

    conn = sqlite3.connect(str(tmp))
    try:
        conn.execute("PRAGMA synchronous = OFF")
        conn.execute("PRAGMA journal_mode = OFF")
        conn.execute("PRAGMA temp_store = MEMORY")
        conn.executescript(
            """
            CREATE TABLE meta (key TEXT PRIMARY KEY, value TEXT NOT NULL);
            CREATE TABLE docs (
                doc_id TEXT PRIMARY KEY,
                rel_path TEXT NOT NULL,
                folder TEXT NOT NULL,
                title TEXT NOT NULL,
                ext TEXT NOT NULL,
                doc_type TEXT NOT NULL,
                is_anchor INTEGER NOT NULL,
                total_lines INTEGER NOT NULL,
                full_text TEXT NOT NULL
            );
            CREATE TABLE chunks (
                chunk_id INTEGER PRIMARY KEY,
                doc_id TEXT NOT NULL,
                rel_path TEXT NOT NULL,
                folder TEXT NOT NULL,
                title TEXT NOT NULL,
                start_line INTEGER NOT NULL,
                end_line INTEGER NOT NULL,
                doc_norm REAL NOT NULL,
                text TEXT NOT NULL
            );
            CREATE TABLE terms (
                term TEXT PRIMARY KEY,
                idf REAL NOT NULL,
                postings BLOB NOT NULL
            );
            """
        )

        cb = index.chunk_bm25
        conn.executemany(
            "INSERT INTO meta (key, value) VALUES (?, ?)",
            [
                ("schema_version", SQLITE_SCHEMA_VERSION),
                ("fingerprint", fingerprint),
                ("n_docs", str(len(index.docs_by_id))),
                ("n_chunks", str(cb.n_docs)),
                ("avgdl", repr(cb.avgdl)),
                ("k1", repr(K1)),
                ("b", repr(B)),
            ],
        )

        doc_rows = []
        for did, doc in index.docs_by_id.items():
            folder = str(Path(doc.rel_path).parent) if "/" in doc.rel_path else "."
            lines = _doc_lines(doc)
            doc_rows.append(
                (
                    did,
                    doc.rel_path,
                    folder,
                    doc.title,
                    doc.ext,
                    doc.doc_type,
                    1 if doc.is_anchor else 0,
                    len(lines),
                    "\n".join(lines),
                )
            )
        conn.executemany(
            "INSERT INTO docs VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
            doc_rows,
        )

        chunk_rows = []
        for cid, ch in enumerate(index.chunks):
            folder = str(Path(ch.rel_path).parent) if "/" in ch.rel_path else "."
            chunk_rows.append(
                (
                    cid,
                    ch.doc_id,
                    ch.rel_path,
                    folder,
                    ch.title,
                    ch.start_line,
                    ch.end_line,
                    float(cb.doc_norm[cid]),
                    "\n".join(ch.lines),
                )
            )
        conn.executemany(
            "INSERT INTO chunks VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
            chunk_rows,
        )

        term_rows = [
            (term, float(cb.idf[term]), _pack_postings(plist))
            for term, plist in cb.postings.items()
        ]
        conn.executemany("INSERT INTO terms VALUES (?, ?, ?)", term_rows)
        conn.commit()
    finally:
        conn.close()

    os.replace(str(tmp), str(target))
    return target


class SQLiteRoomIndex:
    """Read-only on-disk BM25 index: <5ms cold start, near-zero RAM, exact Okapi BM25 parity."""

    def __init__(self, db_path: str | Path) -> None:
        self.db_path = Path(db_path).resolve()
        if not self.db_path.is_file():
            raise FileNotFoundError(f"SQLite BM25 index not found: {self.db_path}")
        self._uri = f"file:{self.db_path}?mode=ro"
        conn = self._connect()
        try:
            self.meta: Dict[str, str] = dict(conn.execute("SELECT key, value FROM meta").fetchall())
            self.n_chunks = int(self.meta.get("n_chunks", "0"))
            self.n_docs = int(self.meta.get("n_docs", "0"))
            self.avgdl = float(self.meta.get("avgdl", "0.0"))
            self.k1 = float(self.meta.get("k1", str(K1)))
            # Load compact float array of doc_norm (~4 bytes/chunk -> ~160KB for 40K chunks)
            norms = [0.0] * self.n_chunks
            paths, doc_ids = [""] * self.n_chunks, [""] * self.n_chunks
            for cid, norm, rel_path, doc_id in conn.execute("SELECT chunk_id, doc_norm, rel_path, doc_id FROM chunks"):
                norms[cid], paths[cid], doc_ids[cid] = norm, sys.intern(rel_path), sys.intern(doc_id)
            self._doc_norm, self._paths, self._doc_ids = norms, paths, doc_ids
        finally:
            conn.close()

    def _connect(self) -> sqlite3.Connection:
        return sqlite3.connect(self._uri, uri=True)

    def search(
        self,
        query: str,
        k: int = 8,
        folder: Optional[str] = None,
    ) -> List[SearchResult]:
        if k <= 0 or not query or self.n_chunks == 0 or self.avgdl == 0.0:
            return []
        q_terms = set(tokenize(query))
        if not q_terms:
            return []

        terms_list = sorted(q_terms)
        placeholders = ",".join("?" for _ in terms_list)
        conn = self._connect()
        try:
            rows = conn.execute(
                f"SELECT term, idf, postings FROM terms WHERE term IN ({placeholders})",
                terms_list,
            ).fetchall()
            if not rows:
                return []

            scores: Dict[int, float] = defaultdict(float)
            k1_plus_1 = self.k1 + 1.0
            doc_norm = self._doc_norm
            for _term, term_idf, blob in rows:
                arr = _unpack_postings(blob)
                for i in range(0, len(arr), 2):
                    cid = arr[i]
                    tf = arr[i + 1]
                    scores[cid] += term_idf * (tf * k1_plus_1) / (tf + doc_norm[cid])

            if folder:
                wanted = {p for p in set(self._paths) if _folder_matches(p, folder)}
                scores = {cid: score for cid, score in scores.items() if self._paths[cid] in wanted}
            if not scores:
                return []

            pool_k = len(scores) if folder else min(len(scores), max(k * 12, 80))
            top_hits = heapq.nsmallest(pool_k, scores.items(), key=lambda kv: (-kv[1], kv[0]))
            # The best chunk of each document first, then further chunks: only these k need their text.
            first: Dict[str, Tuple[int, float]] = {}
            for hit in top_hits:
                first.setdefault(self._doc_ids[hit[0]], hit)
                if len(first) >= k:
                    break
            best = {cid for cid, _ in first.values()}
            top_hits = [*first.values(), *itertools.islice((h for h in top_hits if h[0] not in best), k - len(first))]
            cand_ids = [cid for cid, _ in top_hits]

            # Fetch chunk metadata & text only for these (chunked in batches of 900 for SQLite var limit)
            chunk_map: Dict[int, _ChunkMeta] = {}
            for offset in range(0, len(cand_ids), 900):
                batch = cand_ids[offset : offset + 900]
                ph = ",".join("?" for _ in batch)
                for cid, doc_id, rel_path, title, sline, eline, text in conn.execute(
                    f"SELECT chunk_id, doc_id, rel_path, title, start_line, end_line, text "
                    f"FROM chunks WHERE chunk_id IN ({ph})",
                    batch,
                ):
                    chunk_map[cid] = _ChunkMeta(
                        doc_id=doc_id,
                        rel_path=rel_path,
                        title=title,
                        start_line=sline,
                        end_line=eline,
                        lines=text.splitlines() if text else [],
                    )
        finally:
            conn.close()

        results: List[SearchResult] = []
        seen_docs: Set[str] = set()
        secondary: List[Tuple[_ChunkMeta, float]] = []

        for cid, score in top_hits:
            ch = chunk_map.get(cid)
            if ch is None:
                continue
            if folder and not _folder_matches(ch.rel_path, folder):
                continue
            if ch.doc_id in seen_docs:
                secondary.append((ch, score))
                continue
            seen_docs.add(ch.doc_id)
            start_line, snippet = _grounded_snippet(ch, q_terms, max_tokens=150)
            results.append(
                {
                    "doc_id": ch.doc_id,
                    "title": ch.title,
                    "start_line": start_line,
                    "snippet": snippet,
                    "score": round(score, 6),
                }
            )
            if len(results) >= k:
                return results

        for ch, score in secondary:
            start_line, snippet = _grounded_snippet(ch, q_terms, max_tokens=150)
            results.append(
                {
                    "doc_id": ch.doc_id,
                    "title": ch.title,
                    "start_line": start_line,
                    "snippet": snippet,
                    "score": round(score, 6),
                }
            )
            if len(results) >= k:
                break
        return results

    def read_doc(
        self,
        doc_id: str,
        start_line: int = 1,
        max_window_tokens: int = 1500,
    ) -> DocWindow:
        conn = self._connect()
        try:
            row = conn.execute(
                "SELECT total_lines, full_text FROM docs WHERE doc_id = ?",
                (doc_id,),
            ).fetchone()
        finally:
            conn.close()

        if row is None:
            raise LookupError(f"Unknown doc_id: {doc_id!r}")
        total_lines, full_text = int(row[0]), str(row[1] or "")
        lines = full_text.splitlines() if full_text else []
        if start_line < 1:
            raise ValueError(f"start_line must be >= 1, got {start_line}")
        if total_lines == 0:
            if start_line > 1:
                raise ValueError(f"start_line {start_line} exceeds total_lines {total_lines}")
            return {
                "doc_id": doc_id,
                "start_line": 1,
                "end_line": 0,
                "total_lines": 0,
                "text": "",
            }
        if start_line > total_lines:
            raise ValueError(f"start_line {start_line} exceeds total_lines {total_lines} for {doc_id!r}")

        if max_window_tokens <= 0:
            max_window_tokens = 1
        buf: List[str] = []
        idx = start_line - 1
        while idx < total_lines:
            candidate = "\n".join(buf + [lines[idx]])
            if buf and count_tokens(candidate) > max_window_tokens:
                break
            buf.append(lines[idx])
            idx += 1
            if len(buf) == 1 and count_tokens(buf[0]) > max_window_tokens:
                max_chars = max_window_tokens * 4
                clipped = buf[0][:max_chars]
                while clipped and count_tokens(clipped) > max_window_tokens:
                    clipped = clipped[:-4]
                buf[0] = clipped
                break
        return {
            "doc_id": doc_id,
            "start_line": start_line,
            "end_line": start_line + len(buf) - 1,
            "total_lines": total_lines,
            "text": "\n".join(buf),
        }

    def load_docs(self) -> List[DocRecord]:
        """Load all persisted DocRecords from SQLite without re-parsing source VDR files."""
        conn = self._connect()
        try:
            rows = conn.execute(
                "SELECT doc_id, rel_path, title, ext, doc_type, is_anchor, full_text "
                "FROM docs ORDER BY doc_id"
            ).fetchall()
        finally:
            conn.close()
        out: List[DocRecord] = []
        for doc_id, rel_path, title, ext, doc_type, is_anchor, full_text in rows:
            txt = str(full_text or "")
            out.append(
                DocRecord(
                    doc_id=str(doc_id),
                    rel_path=str(rel_path),
                    title=str(title),
                    ext=str(ext),
                    doc_type=str(doc_type),
                    is_anchor=bool(is_anchor),
                    text=txt,
                    lines=txt.splitlines() if txt else [],
                )
            )
        return out


def open_room_index_sqlite(db_path: str | Path) -> SQLiteRoomIndex:
    return SQLiteRoomIndex(db_path)


def build_or_open_vdr_index(
    documents_dir: str | Path,
    *,
    indexes_dir: Optional[Path] = None,
    refresh: bool = False,
) -> SQLiteRoomIndex:
    """Open a cached per-VDR `bm25.sqlite` if fresh, else build and persist it atomically."""
    docs_path = Path(documents_dir).expanduser().resolve()
    slug, fp = _vdr_slug_and_fingerprint(docs_path)
    base_dir = Path(indexes_dir) if indexes_dir is not None else DEFAULT_INDEXES_DIR
    db_path = base_dir / slug / "bm25.sqlite"

    if not refresh and db_path.is_file():
        try:
            idx = SQLiteRoomIndex(db_path)
            if (
                idx.meta.get("schema_version") == SQLITE_SCHEMA_VERSION
                and idx.meta.get("fingerprint") == fp
            ):
                return idx
        except Exception:
            pass

    from dealroom_harness.data import load_vdr_corpus

    docs, _ = load_vdr_corpus(docs_path)
    mem_idx = build_room_index(docs)
    save_room_index_sqlite(mem_idx, db_path, fingerprint=fp)
    return SQLiteRoomIndex(db_path)
