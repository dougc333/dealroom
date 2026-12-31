"""Self-contained VDR loader, pure-stdlib document/Excel parser, BM25, and $0 Deal Map.

Zero imports from `dealroom_harness`, `tools`, or `review-app` — pure Python 3.9+ stdlib.
"""

from __future__ import annotations

from collections import Counter, defaultdict
import difflib
import email
from email import policy
import math
import os
from pathlib import Path
import re
import sqlite3
from typing import Any, Dict, Iterable, List, Optional, Sequence, Set, Tuple
import xml.etree.ElementTree as ET
import zipfile

from multiagent.types import DealTeamConfig, DisclosureEntry, SubfolderDigest, VDRDoc

REPO_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_INDEXES_DIR = REPO_ROOT / "indexes"

_WORD_RE = re.compile(r"[a-z0-9]{2,}")
_DOLLAR_RE = re.compile(
    r"\$\s*([0-9][0-9,]*(?:\.[0-9]+)?)\s*(billion|bn|b|million|mm|mn|m|thousand|k)?\b",
    re.IGNORECASE,
)
_SCHEDULE_HDR_RE = re.compile(
    r"(?:^|\n)\s*(Schedule\s+\d+\.\d+[a-z0-9()\-]*)\b([^\n]{0,120})",
    re.IGNORECASE,
)
_PROPER_ENTITY_RE = re.compile(r"\b([A-Z][A-Za-z0-9&.\-]+(?:\s+[A-Z][A-Za-z0-9&.\-]+){0,3})\b")
_RISK_LINE_RE = re.compile(
    r"\b(?:change[- ]of[- ]control|consent|novation|anti[- ]assignment|termination|"
    r"mfn|most\s+favored|ebitda|oibda|add[- ]?back|unaccrued|reserve|accrual|"
    r"shortfall|discrepancy|unreconciled|litigation|complaint|damages|settlement|"
    r"antitrust|mdl|violation|penalty|permit|untransferred|contamination|remediat|"
    r"exclusion|reservation\s+of\s+rights|retention|severance|erisa|warn|tax|"
    r"audit|uncertain|open[- ]source|lgpl|gpl|breach|default|indemnit|escrow|holdback)\b",
    re.IGNORECASE,
)
_SUMMARY_ROW_RE = re.compile(
    r"\b(?:total|subtotal|reconcil|variance|adjust|bridge|reserve|accrual|shortfall|"
    r"unrecouped|net\s+debt|working\s+capital|peg|retention|cap|exception|disputed|note)\b",
    re.IGNORECASE,
)

_STOP_ENTITIES = {
    "Schedule", "Section", "Article", "Agreement", "Company", "Buyer", "Seller",
    "Parent", "Merger", "Target", "Table", "Sheet", "Total", "Subtotal", "Date",
    "Amount", "Notes", "Description", "Status", "Category", "Summary", "Exhibit",
    "January", "February", "March", "April", "May", "June", "July", "August",
    "September", "October", "November", "December",
}


# ---------- Pure-Stdlib File Parsers (.docx, .xlsx, .pptx, .eml, .txt) ----------


def _local_tag(tag: str) -> str:
    return tag.rsplit("}", 1)[-1] if "}" in tag else tag


def parse_docx_text(path: Path) -> str:
    """Extract paragraphs and tables from a `.docx` file using stdlib zipfile + XML."""
    out: List[str] = []
    try:
        with zipfile.ZipFile(path, "r") as zf:
            if "word/document.xml" not in zf.namelist():
                return ""
            root = ET.fromstring(zf.read("word/document.xml"))
    except Exception:
        return path.read_text(encoding="utf-8", errors="ignore")

    body = next((el for el in root.iter() if _local_tag(el.tag) == "body"), root)
    for child in list(body):
        ctag = _local_tag(child.tag)
        if ctag == "p":
            runs = [t.text for t in child.iter() if _local_tag(t.tag) == "t" and t.text]
            line = "".join(runs).strip()
            if line:
                out.append(line)
        elif ctag == "tbl":
            for row in child.iter():
                if _local_tag(row.tag) != "tr":
                    continue
                cells: List[str] = []
                for tc in list(row):
                    if _local_tag(tc.tag) != "tc":
                        continue
                    c_txt = " ".join(
                        "".join(t.text for t in p.iter() if _local_tag(t.tag) == "t" and t.text).strip()
                        for p in tc.iter()
                        if _local_tag(p.tag) == "p"
                    ).strip()
                    cells.append(c_txt)
                if any(cells):
                    out.append(" | ".join(cells))
    return "\n".join(out)


def parse_pptx_text(path: Path) -> str:
    """Extract slide-numbered text from a `.pptx` file using stdlib zipfile + XML."""
    slides: List[str] = []
    try:
        with zipfile.ZipFile(path, "r") as zf:
            slide_names = sorted(
                n for n in zf.namelist() if n.startswith("ppt/slides/slide") and n.endswith(".xml")
            )
            for idx, sname in enumerate(slide_names, 1):
                root = ET.fromstring(zf.read(sname))
                texts = [t.text.strip() for t in root.iter() if _local_tag(t.tag) == "t" and t.text and t.text.strip()]
                if texts:
                    slides.append(f"[Slide {idx}] " + " | ".join(texts))
    except Exception:
        return ""
    return "\n".join(slides)


def parse_eml_text(path: Path) -> str:
    """Parse RFC822 `.eml` headers and text body using stdlib `email`."""
    try:
        raw = path.read_bytes()
        msg = email.message_from_bytes(raw, policy=policy.default)
        hdrs = [
            f"From: {msg.get('from', '')}",
            f"To: {msg.get('to', '')}",
            f"Date: {msg.get('date', '')}",
            f"Subject: {msg.get('subject', '')}",
            "",
        ]
        body_parts: List[str] = []
        if msg.is_multipart():
            for part in msg.walk():
                if part.get_content_type() == "text/plain":
                    try:
                        body_parts.append(str(part.get_content()))
                    except Exception:
                        payload = part.get_payload(decode=True) or b""
                        body_parts.append(payload.decode("utf-8", errors="replace"))
        else:
            try:
                body_parts.append(str(msg.get_content()))
            except Exception:
                payload = msg.get_payload(decode=True) or b""
                body_parts.append(payload.decode("utf-8", errors="replace"))
        return "\n".join(hdrs + body_parts).strip()
    except Exception:
        return path.read_text(encoding="utf-8", errors="replace")


def _col_letters_to_idx(cell_ref: str) -> int:
    letters = "".join(ch for ch in cell_ref if ch.isalpha()).upper()
    idx = 0
    for ch in letters:
        idx = idx * 26 + (ord(ch) - ord("A") + 1)
    return max(0, idx - 1)


def parse_xlsx_workbook(path: Path, *, max_rows_per_sheet: int = 400) -> List[Dict[str, Any]]:
    """Pure-stdlib `.xlsx` XML parser extracting sheets, headers, rows, and formulas."""
    sheets_out: List[Dict[str, Any]] = []
    try:
        with zipfile.ZipFile(path, "r") as zf:
            names = set(zf.namelist())
            shared: List[str] = []
            if "xl/sharedStrings.xml" in names:
                sroot = ET.fromstring(zf.read("xl/sharedStrings.xml"))
                for si in sroot:
                    if _local_tag(si.tag) == "si":
                        shared.append(
                            "".join(t.text for t in si.iter() if _local_tag(t.tag) == "t" and t.text)
                        )

            # Map r:id -> target worksheet path
            rid_to_target: Dict[str, str] = {}
            if "xl/_rels/workbook.xml.rels" in names:
                rroot = ET.fromstring(zf.read("xl/_rels/workbook.xml.rels"))
                for rel in rroot:
                    rid = rel.attrib.get("Id", "")
                    tgt = rel.attrib.get("Target", "").lstrip("/")
                    if not tgt.startswith("xl/"):
                        tgt = f"xl/{tgt}"
                    rid_to_target[rid] = tgt

            sheet_specs: List[Tuple[str, str]] = []
            if "xl/workbook.xml" in names:
                wroot = ET.fromstring(zf.read("xl/workbook.xml"))
                for el in wroot.iter():
                    if _local_tag(el.tag) == "sheet":
                        sname = el.attrib.get("name", "Sheet")
                        rid = next((v for k, v in el.attrib.items() if k.endswith("id") and k != "sheetId"), "")
                        target = rid_to_target.get(rid, "")
                        if target in names:
                            sheet_specs.append((sname, target))

            if not sheet_specs:
                for n in sorted(names):
                    if n.startswith("xl/worksheets/sheet") and n.endswith(".xml"):
                        sheet_specs.append((Path(n).stem, n))

            for sname, target in sheet_specs:
                xroot = ET.fromstring(zf.read(target))
                rows_parsed: List[List[str]] = []
                formula_errors: List[str] = []
                total_row_count = 0
                max_col = 0

                for r_el in xroot.iter():
                    if _local_tag(r_el.tag) != "row":
                        continue
                    total_row_count += 1
                    if len(rows_parsed) >= max_rows_per_sheet:
                        continue
                    row_map: Dict[int, str] = {}
                    r_num = r_el.attrib.get("r", str(total_row_count))
                    for c_el in list(r_el):
                        if _local_tag(c_el.tag) != "c":
                            continue
                        cref = c_el.attrib.get("r", "A1")
                        cidx = _col_letters_to_idx(cref)
                        ctype = c_el.attrib.get("t", "")
                        val_txt = ""
                        formula_txt = ""
                        for sub in list(c_el):
                            stag = _local_tag(sub.tag)
                            if stag == "f" and sub.text:
                                formula_txt = sub.text.strip()
                            elif stag == "v" and sub.text is not None:
                                raw_v = sub.text
                                if ctype == "s":
                                    try:
                                        val_txt = shared[int(raw_v)]
                                    except (ValueError, IndexError):
                                        val_txt = raw_v
                                else:
                                    val_txt = raw_v
                            elif stag == "is":
                                val_txt = "".join(
                                    t.text for t in sub.iter() if _local_tag(t.tag) == "t" and t.text
                                )
                        if val_txt.startswith(("#REF!", "#DIV/0!", "#VALUE!", "#NAME?", "#N/A")):
                            formula_errors.append(f"{sname}!{cref}={val_txt}")
                        if formula_txt and not val_txt:
                            val_txt = f"={formula_txt}"
                        if val_txt:
                            row_map[cidx] = val_txt.strip()
                            if cidx + 1 > max_col:
                                max_col = cidx + 1
                    if row_map:
                        width = max(row_map.keys()) + 1
                        rows_parsed.append([row_map.get(i, "") for i in range(min(width, 24))])

                headers = rows_parsed[0] if rows_parsed else []
                sheets_out.append(
                    {
                        "name": sname,
                        "total_rows": total_row_count,
                        "total_cols": max_col,
                        "headers": headers,
                        "rows": rows_parsed,
                        "formula_errors": formula_errors,
                    }
                )
    except Exception:
        return []
    return sheets_out


def _xlsx_sheets_to_text(sheets: Sequence[Dict[str, Any]]) -> str:
    lines: List[str] = []
    for sh in sheets:
        lines.append(f"=== Sheet: {sh['name']} ({sh['total_rows']} rows x {sh['total_cols']} cols) ===")
        for idx, row in enumerate(sh.get("rows") or [], 1):
            lines.append(f"R{idx}: " + " | ".join(str(c) for c in row if str(c).strip()))
    return "\n".join(lines)


# ---------- Helper Utilities ----------


def _folder_parts(rel_path: str) -> Tuple[str, str]:
    parts = [p for p in rel_path.replace("\\", "/").split("/") if p]
    if len(parts) <= 1:
        return "(root)", "(root)"
    top = parts[0]
    sub = f"{parts[0]}/{parts[1]}" if len(parts) >= 3 else parts[0]
    return top, sub


def _parse_dollar(num_s: str, unit_s: Optional[str]) -> float:
    try:
        v = float(num_s.replace(",", ""))
    except ValueError:
        return 0.0
    u = (unit_s or "").strip().lower()
    if u in ("billion", "bn", "b"):
        return v * 1_000_000_000.0
    if u in ("million", "mm", "mn", "m"):
        return v * 1_000_000.0
    if u in ("thousand", "k"):
        return v * 1_000.0
    return v


def _max_dollar(text: str) -> float:
    best = 0.0
    for m in _DOLLAR_RE.finditer(text or ""):
        best = max(best, _parse_dollar(m.group(1), m.group(2)))
    return best


def _norm_ws(s: str) -> str:
    s = (
        (s or "")
        .replace("\u2018", "'")
        .replace("\u2019", "'")
        .replace("\u201c", '"')
        .replace("\u201d", '"')
        .replace("\u2013", "-")
        .replace("\u2014", "-")
    )
    return " ".join(s.split())


def verify_quote_exact(quote: str, doc_text: str) -> bool:
    """Verify a quote appears verbatim (up to whitespace/quote normalization) in `doc_text`."""
    nq = _norm_ws(quote)
    if len(nq) < 12:
        return False
    nt = _norm_ws(doc_text)
    if nq in nt:
        return True
    return nq.lower() in nt.lower()


# ---------- Self-Contained VDR Repository (Loader + BM25 + Excel + Deal Map) ----------


class VDRRepository:
    """Self-contained Virtual Data Room corpus, BM25 index, and Excel/Disclosure inspector."""

    def __init__(self, documents_dir: str | Path, config: Optional[DealTeamConfig] = None) -> None:
        self.documents_dir = Path(documents_dir).expanduser().resolve()
        if not self.documents_dir.is_dir():
            raise FileNotFoundError(f"VDR documents directory not found: {self.documents_dir}")
        self.config = config or DealTeamConfig()
        self.sqlite_path = self._find_existing_sqlite()
        self.docs: List[VDRDoc] = self._load_docs()
        self.docs_by_id: Dict[str, VDRDoc] = {d.doc_id: d for d in self.docs}

        # Lightweight in-memory BM25 fallback when SQLite chunk index is not backing this VDR
        self._mem_bm25_ready = False
        self._doc_tf: List[Counter[str]] = []
        self._doc_len: List[int] = []
        self._avg_dl: float = 1.0
        self._idf: Dict[str, float] = {}

        # $0 Deal Map artifacts
        self.spine_doc_ids: List[str] = []
        self.breadcrumb_doc_ids: List[str] = []
        self.disclosure_index: List[DisclosureEntry] = []
        self.subfolder_digests: Dict[str, SubfolderDigest] = {}

    def _find_existing_sqlite(self) -> Optional[Path]:
        """Reuse read-only `indexes/<slug>/bm25.sqlite` when available for <2s startup."""
        parent = self.documents_dir.parent
        grand = parent.parent
        slug_candidates = [
            f"{grand.name}__{parent.name}",
            parent.name,
        ]
        for slug in slug_candidates:
            cand = DEFAULT_INDEXES_DIR / slug / "bm25.sqlite"
            if cand.is_file():
                try:
                    conn = sqlite3.connect(f"file:{cand}?mode=ro", uri=True)
                    cnt = conn.execute("SELECT COUNT(*) FROM docs").fetchone()[0]
                    conn.close()
                    if cnt > 0:
                        return cand
                except Exception:
                    continue
        return None

    def _load_docs(self) -> List[VDRDoc]:
        if self.sqlite_path is not None:
            conn = sqlite3.connect(f"file:{self.sqlite_path}?mode=ro", uri=True)
            try:
                rows = conn.execute(
                    "SELECT doc_id, rel_path, title, ext, full_text FROM docs ORDER BY doc_id ASC"
                ).fetchall()
            finally:
                conn.close()
            out: List[VDRDoc] = []
            for did, rel, title, ext, full_text in rows:
                rel_s = str(rel or did)
                top, sub = _folder_parts(rel_s)
                txt = str(full_text or "")
                out.append(
                    VDRDoc(
                        doc_id=str(did),
                        rel_path=rel_s,
                        top_folder=top,
                        subfolder=sub,
                        title=str(title or Path(rel_s).name),
                        ext=str(ext or Path(rel_s).suffix).lower(),
                        text=txt,
                        lines=txt.splitlines(),
                    )
                )
            return out

        # Standalone filesystem parse
        out = []
        for dirpath, dirnames, filenames in os.walk(self.documents_dir):
            dirnames[:] = sorted(d for d in dirnames if not d.startswith("."))
            for fname in sorted(filenames):
                if fname.startswith(".") or fname == "task.json":
                    continue
                fpath = Path(dirpath) / fname
                rel_s = fpath.relative_to(self.documents_dir).as_posix()
                ext = fpath.suffix.lower()
                sheets: List[Dict[str, Any]] = []
                if ext == ".docx":
                    txt = parse_docx_text(fpath)
                elif ext == ".xlsx":
                    sheets = parse_xlsx_workbook(fpath)
                    txt = _xlsx_sheets_to_text(sheets)
                elif ext == ".pptx":
                    txt = parse_pptx_text(fpath)
                elif ext == ".eml":
                    txt = parse_eml_text(fpath)
                else:
                    txt = fpath.read_text(encoding="utf-8", errors="ignore")
                top, sub = _folder_parts(rel_s)
                out.append(
                    VDRDoc(
                        doc_id=rel_s,
                        rel_path=rel_s,
                        top_folder=top,
                        subfolder=sub,
                        title=fpath.stem,
                        ext=ext,
                        text=txt,
                        lines=txt.splitlines(),
                        sheets=sheets,
                    )
                )
        return out

    # ---------- Search, Read, Excel Inspection & Disclosure Tools ----------

    def _ensure_mem_bm25(self) -> None:
        if self._mem_bm25_ready:
            return
        df: Counter[str] = Counter()
        for d in self.docs:
            toks = _WORD_RE.findall(f"{d.doc_id} {d.title} {d.text[:30000]}".lower())
            tf = Counter(toks)
            self._doc_tf.append(tf)
            self._doc_len.append(len(toks))
            for term in tf:
                df[term] += 1
        n = max(1, len(self.docs))
        self._avg_dl = max(1.0, sum(self._doc_len) / float(n))
        self._idf = {
            term: math.log(1.0 + (n - freq + 0.5) / (freq + 0.5))
            for term, freq in df.items()
        }
        self._mem_bm25_ready = True

    def search(
        self,
        query: str,
        *,
        folder: Optional[str] = None,
        k: int = 8,
    ) -> List[Dict[str, Any]]:
        """BM25 search over the VDR (uses SQLite chunk index if present, else in-memory BM25)."""
        q_terms = list(dict.fromkeys(_WORD_RE.findall((query or "").lower())))
        if not q_terms:
            return []

        if self.sqlite_path is not None:
            try:
                return self._search_sqlite(q_terms, folder=folder, k=k)
            except Exception:
                pass

        self._ensure_mem_bm25()
        k1, b = 1.5, 0.75
        scored: List[Tuple[float, int]] = []
        fld_low = (folder or "").strip().lower()
        for idx, doc in enumerate(self.docs):
            if fld_low and not doc.doc_id.lower().startswith(fld_low):
                continue
            tf = self._doc_tf[idx]
            dl = self._doc_len[idx]
            s = 0.0
            for t in q_terms:
                f = tf.get(t, 0)
                if f <= 0:
                    continue
                idf = self._idf.get(t, 0.0)
                s += idf * (f * (k1 + 1.0)) / (f + k1 * (1.0 - b + b * dl / self._avg_dl))
            if s > 0:
                scored.append((s, idx))
        scored.sort(key=lambda x: -x[0])

        hits: List[Dict[str, Any]] = []
        for score, idx in scored[:k]:
            d = self.docs[idx]
            best_ln = 1
            snippet = d.text[:260].replace("\n", " ")
            for lno, ln in enumerate(d.lines[:400], 1):
                low_ln = ln.lower()
                if any(t in low_ln for t in q_terms):
                    best_ln = lno
                    snippet = " ".join(d.lines[max(0, lno - 1) : min(len(d.lines), lno + 2)])[:280]
                    break
            hits.append(
                {
                    "doc_id": d.doc_id,
                    "start_line": best_ln,
                    "score": round(score, 3),
                    "snippet": snippet,
                }
            )
        return hits

    def _search_sqlite(
        self,
        q_terms: Sequence[str],
        *,
        folder: Optional[str],
        k: int,
    ) -> List[Dict[str, Any]]:
        conn = sqlite3.connect(f"file:{self.sqlite_path}?mode=ro", uri=True)
        try:
            n_chunks = int(dict(conn.execute("SELECT key, value FROM meta").fetchall()).get("n_chunks", "1") or 1)
            qmarks = ",".join("?" for _ in q_terms)
            postings = conn.execute(
                f"SELECT term, df, postings_json FROM terms WHERE term IN ({qmarks})",
                list(q_terms),
            ).fetchall()
            if not postings:
                return []

            import json as _json

            chunk_scores: Dict[int, float] = defaultdict(float)
            k1 = 1.5
            for _term, df, p_json in postings:
                idf = math.log(1.0 + (n_chunks - int(df) + 0.5) / (int(df) + 0.5))
                for cid, tf in _json.loads(p_json):
                    chunk_scores[int(cid)] += idf * (tf * (k1 + 1.0)) / (tf + k1)

            top_cids = [cid for cid, _ in sorted(chunk_scores.items(), key=lambda kv: -kv[1])[: max(k * 6, 40)]]
            cq = ",".join("?" for _ in top_cids)
            crows = conn.execute(
                f"SELECT chunk_id, doc_id, start_line, text FROM chunks WHERE chunk_id IN ({cq})",
                top_cids,
            ).fetchall()
        finally:
            conn.close()

        cmap = {int(r[0]): (str(r[1]), int(r[2]), str(r[3])) for r in crows}
        fld_low = (folder or "").strip().lower()
        hits: List[Dict[str, Any]] = []
        seen_docs: Set[str] = set()
        for cid in top_cids:
            if cid not in cmap:
                continue
            did, sline, txt = cmap[cid]
            if fld_low and not did.lower().startswith(fld_low):
                continue
            if did in seen_docs:
                continue
            seen_docs.add(did)
            hits.append(
                {
                    "doc_id": did,
                    "start_line": sline,
                    "score": round(chunk_scores[cid], 3),
                    "snippet": txt.replace("\n", " ")[:280],
                }
            )
            if len(hits) >= k:
                break
        return hits

    def closest(self, name: str, n: int = 5) -> List[str]:
        """The real doc_ids most like `name`: by spelling of the file name, then by the words they share."""
        low = str(name).rsplit("/", 1)[-1].lower()
        by_name: Dict[str, List[str]] = {}
        for did in self.docs_by_id:
            by_name.setdefault(did.rsplit("/", 1)[-1].lower(), []).append(did)
        words = set(re.findall(r"[a-z]{4,}|\d{4}", low.rsplit(".", 1)[0]))
        shared = {x: sum(w in x for w in words) for x in by_name}
        near = difflib.get_close_matches(low, by_name, n=n, cutoff=0.6)
        near += [x for x in sorted(by_name, key=lambda x: (-shared[x], x)) if shared[x] and x not in near]
        return [did for x in near[:n] for did in by_name[x]][:n]

    def unknown_file(self, name: str) -> str:
        near = self.closest(name)
        hint = "Closest real files: " + ", ".join(f"`{d}`" for d in near) + "." if near else "Use `search_vdr` to find real files."
        return f"ERROR: Unknown doc_id `{name}`. {hint} A name that isn't in the room says nothing about the deal: don't report it as missing."

    def read_window(self, doc_id: str, *, start_line: int = 1, max_lines: Optional[int] = None) -> str:
        """Read a bounded line window of `doc_id`."""
        doc = self.docs_by_id.get(doc_id)
        if doc is None:
            return self.unknown_file(doc_id)
        span = max_lines or self.config.doc_window_lines
        total = max(1, len(doc.lines))
        s = max(1, min(start_line, total))
        e = min(total, s + span - 1)
        numbered = [f"{lno:>4}: {doc.lines[lno - 1]}" for lno in range(s, e + 1)]
        body = "\n".join(numbered)
        if len(body) > 9000:
            body = body[:9000] + "\n...[window truncated]..."
        return f"DOCUMENT: {doc.doc_id} (lines {s}-{e} of {total})\n{body}"

    def inspect_excel(self, doc_id: str, *, sheet: Optional[str] = None) -> str:
        """Programmatically inspect an `.xlsx` workbook: sheets, headers, summary rows & Python sums."""
        doc = self.docs_by_id.get(doc_id)
        if doc is None:
            return self.unknown_file(doc_id)
        disk_path = self.documents_dir / doc.rel_path
        sheets = doc.sheets
        if not sheets and disk_path.is_file() and doc.ext == ".xlsx":
            sheets = parse_xlsx_workbook(disk_path, max_rows_per_sheet=500)
            doc.sheets = sheets

        if not sheets:
            # Fallback to text lines
            return self.read_window(doc_id, start_line=1, max_lines=100)

        out = [f"EXCEL WORKBOOK: {doc.doc_id} ({len(sheets)} sheet(s))"]
        target_low = (sheet or "").strip().lower()
        for sh in sheets:
            sname = str(sh["name"])
            if target_low and target_low not in sname.lower():
                continue
            rows: List[List[str]] = sh.get("rows") or []
            hdrs = [h for h in (sh.get("headers") or []) if h]
            out.append(
                f"\n--- Sheet `{sname}` ({sh['total_rows']} rows x {sh['total_cols']} cols) ---"
            )
            if hdrs:
                out.append("Headers: " + " | ".join(hdrs[:14]))
            if sh.get("formula_errors"):
                out.append("Formula Errors: " + ", ".join(sh["formula_errors"][:8]))

            if target_low:
                # Detailed mode for requested sheet: show up to 65 rows + Python column sums
                for r_idx, r in enumerate(rows[:65], 1):
                    out.append(f"  R{r_idx}: " + " | ".join(c for c in r if c))
                col_sums: Dict[str, float] = defaultdict(float)
                col_counts: Dict[str, int] = defaultdict(int)
                raw_hdrs = sh.get("headers") or []
                for r in rows[1:]:
                    for c_i, val in enumerate(r):
                        if c_i >= len(raw_hdrs) or not raw_hdrs[c_i]:
                            continue
                        cleaned = val.replace("$", "").replace(",", "").strip()
                        try:
                            num = float(cleaned)
                            col_sums[raw_hdrs[c_i]] += num
                            col_counts[raw_hdrs[c_i]] += 1
                        except ValueError:
                            continue
                sums_fmt = [
                    f"{col}=sum({col_sums[col]:,.2f} over {col_counts[col]} rows)"
                    for col in col_sums
                    if col_counts[col] >= 2 and abs(col_sums[col]) > 0
                ]
                if sums_fmt:
                    out.append("Python Column Sums (first 500 rows): " + " ; ".join(sums_fmt[:8]))
            else:
                # Overview mode: first 5 rows + summary/reconciliation/total rows
                shown: Set[int] = set()
                for r_idx in range(min(5, len(rows))):
                    shown.add(r_idx)
                    out.append(f"  R{r_idx + 1}: " + " | ".join(c for c in rows[r_idx] if c)[:260])
                extra = 0
                for r_idx, r in enumerate(rows):
                    if r_idx in shown:
                        continue
                    joined = " | ".join(c for c in r if c)
                    if _SUMMARY_ROW_RE.search(joined):
                        out.append(f"  R{r_idx + 1} [key]: " + joined[:260])
                        extra += 1
                        if extra >= 12:
                            break
        txt = "\n".join(out)
        return txt[:9500] + ("\n...[truncated]..." if len(txt) > 9500 else "")

    def check_disclosure(self, query: str) -> str:
        """Instant $0 lookup against the parsed Disclosure Schedule Index."""
        if not self.disclosure_index:
            return "DISCLOSURE SCHEDULES: (no formal Disclosure Schedules indexed in this VDR)"
        q_toks = set(_WORD_RE.findall((query or "").lower()))
        matches: List[Tuple[int, DisclosureEntry]] = []
        for entry in self.disclosure_index:
            hay = f"{entry.schedule_id} {entry.heading} {' '.join(entry.entities)} {entry.excerpt}".lower()
            overlap = sum(1 for t in q_toks if t in hay)
            if overlap > 0:
                matches.append((overlap, entry))
        matches.sort(key=lambda x: -x[0])
        if not matches:
            return (
                f"DISCLOSURE SCHEDULE CHECK for `{query}`: NO matching entry found across "
                f"{len(self.disclosure_index)} indexed schedules (potential undisclosed omission)."
            )
        lines = [f"DISCLOSURE SCHEDULE MATCHES for `{query}`:"]
        for _, ent in matches[:6]:
            d_str = f" | dollars={', '.join(ent.dollar_figures[:4])}" if ent.dollar_figures else ""
            lines.append(
                f"- {ent.schedule_id} ({ent.doc_id}): {ent.heading}{d_str}\n"
                f"  excerpt: {ent.excerpt[:280]}"
            )
        return "\n".join(lines)

    # ---------- $0 Deal Map & Subfolder Structural Digest Builder ----------

    def build_deal_map(self) -> Dict[str, Any]:
        """Run $0 deterministic Deal Spine locator, Disclosure Indexer, and Subfolder Compressor."""
        # 1. Core Deal Spine & Disclosure Schedules
        spine_scored: List[Tuple[int, str]] = []
        breadcrumbs: List[str] = []
        for d in self.docs:
            low_id = d.doc_id.lower()
            name = low_id.rsplit("/", 1)[-1]
            score = 0
            if any(k in name for k in ("disclosure-schedule", "disclosure_schedule")):
                score += 12
            if any(k in name for k in ("merger", "agreement-and-plan", "stock-purchase", "executed-loi", "loi", "cim", "information-memorandum")):
                score += 10
            if any(k in name for k in ("oibda-bridge", "ebitda-bridge", "qoe", "net-debt-bridge", "working-capital", "retention-pool")):
                score += 8
            if low_id.startswith(("2.", "2.0", "02")):
                score += 3
            if score >= 8:
                spine_scored.append((score, d.doc_id))

            if d.ext in (".eml", ".pptx") or "minutes" in name or "/1.2 " in low_id:
                breadcrumbs.append(d.doc_id)

        spine_scored.sort(key=lambda x: (-x[0], x[1]))
        self.spine_doc_ids = [did for _, did in spine_scored[:14]]
        self.breadcrumb_doc_ids = breadcrumbs
        self.disclosure_index = self._index_disclosure_schedules()

        # 2. Subfolder Structural Digests ($0)
        by_sub: Dict[str, List[VDRDoc]] = defaultdict(list)
        for d in self.docs:
            by_sub[d.subfolder].append(d)

        orig_total = 0
        digest_total = 0
        for sub in sorted(by_sub.keys()):
            dig = self._compress_subfolder(sub, by_sub[sub])
            self.subfolder_digests[sub] = dig
            orig_total += dig.orig_chars
            digest_total += len(dig.digest_text)

        ratio = round(orig_total / float(max(1, digest_total)), 1)
        return {
            "total_docs": len(self.docs),
            "subfolders": len(self.subfolder_digests),
            "spine_docs": len(self.spine_doc_ids),
            "disclosure_schedules_indexed": len(self.disclosure_index),
            "breadcrumbs_count": len(self.breadcrumb_doc_ids),
            "orig_chars": orig_total,
            "digest_chars": digest_total,
            "compression_ratio": ratio,
        }

    def _index_disclosure_schedules(self) -> List[DisclosureEntry]:
        entries: List[DisclosureEntry] = []
        ds_docs = [
            self.docs_by_id[did]
            for did in self.spine_doc_ids
            if "disclosure" in did.lower() or "schedule" in did.lower()
        ]
        if not ds_docs:
            ds_docs = [d for d in self.docs if "disclosure-schedule" in d.doc_id.lower()][:4]

        seen_sched: Set[Tuple[str, str]] = set()
        for doc in ds_docs:
            matches = list(_SCHEDULE_HDR_RE.finditer(doc.text))
            for i, m in enumerate(matches):
                sid = " ".join(m.group(1).split())
                key = (doc.doc_id, sid.lower())
                if key in seen_sched:
                    continue
                seen_sched.add(key)
                heading = " ".join((m.group(2) or "").split()).strip(" :-—")
                seg_end = matches[i + 1].start() if i + 1 < len(matches) else min(len(doc.text), m.end() + 3000)
                seg = doc.text[m.start() : min(seg_end, m.start() + 3000)]

                ents: List[str] = []
                for em in _PROPER_ENTITY_RE.finditer(seg):
                    cand = em.group(1).strip()
                    if cand not in _STOP_ENTITIES and len(cand) >= 4 and cand not in ents:
                        ents.append(cand)
                        if len(ents) >= 10:
                            break
                dollars = [dm.group(0).strip() for dm in _DOLLAR_RE.finditer(seg)][:6]
                entries.append(
                    DisclosureEntry(
                        schedule_id=sid,
                        doc_id=doc.doc_id,
                        heading=heading[:100],
                        entities=ents,
                        dollar_figures=dollars,
                        excerpt=" ".join(seg.split())[:360],
                    )
                )
        return entries

    def _compress_subfolder(self, subfolder: str, docs: Sequence[VDRDoc]) -> SubfolderDigest:
        """Compress a subfolder into high-signal outlier/risk rankings + boilerplate factoring."""
        orig_chars = sum(len(d.text) for d in docs)
        xlsx_cnt = sum(1 for d in docs if d.ext in (".xlsx", ".xls", ".csv"))
        eml_cnt = sum(1 for d in docs if d.ext == ".eml")

        # Score every doc in this subfolder by risk density + max dollar + file type
        scored_docs: List[Tuple[float, float, int, VDRDoc]] = []
        stem_groups: Dict[str, List[VDRDoc]] = defaultdict(list)

        for d in docs:
            sample = d.text[:25000]
            risk_hits = len(_RISK_LINE_RE.findall(sample))
            max_d = _max_dollar(sample)
            d_score = math.log10(max(1.0, max_d)) if max_d >= 50_000 else 0.0
            ext_boost = 2.0 if d.ext in (".xlsx", ".eml") else (1.5 if "minutes" in d.doc_id.lower() else 0.0)
            total_s = d_score + 0.45 * min(25, risk_hits) + ext_boost
            scored_docs.append((total_s, max_d, risk_hits, d))

            fname = d.doc_id.rsplit("/", 1)[-1].lower()
            stem = "-".join(fname.split("-")[:3])
            stem_groups[stem].append(d)

        scored_docs.sort(key=lambda x: (-x[0], x[3].doc_id))
        top_docs = [x[3].doc_id for x in scored_docs[:10]]

        lines = [
            f"=== SUBFOLDER: {subfolder} ({len(docs)} files: {xlsx_cnt} xlsx, {eml_cnt} eml) ==="
        ]

        # Note sibling template clusters (>3 files sharing prefix) so specialist doesn't waste turns
        multi_clusters = [(st, grp) for st, grp in stem_groups.items() if len(grp) >= 4]
        if multi_clusters:
            cl_desc = ", ".join(f"`{st}*` ({len(grp)} files)" for st, grp in sorted(multi_clusters, key=lambda kv: -len(kv[1]))[:5])
            lines.append(f"Template/Sibling Families: {cl_desc}")

        lines.append("Top Priority Files & Risk Signals:")
        for score, max_d, rhits, d in scored_docs[:14]:
            d_fmt = (
                f"${max_d / 1e9:.2f}B"
                if max_d >= 1e9
                else (f"${max_d / 1e6:.1f}M" if max_d >= 1e6 else (f"${max_d / 1e3:.0f}K" if max_d >= 1e3 else ""))
            )
            # Pull 1-2 highest-signal lines from the document
            key_line = ""
            for ln in d.lines[:160]:
                s_ln = ln.strip()
                if len(s_ln) >= 25 and (_RISK_LINE_RE.search(s_ln) or _DOLLAR_RE.search(s_ln)):
                    key_line = s_ln[:180]
                    break
            meta_bits = [f"ext={d.ext}"]
            if d_fmt:
                meta_bits.append(f"max={d_fmt}")
            if rhits:
                meta_bits.append(f"signals={rhits}")
            preview = f" — {key_line}" if key_line else ""
            lines.append(f"- `{d.doc_id}` ({', '.join(meta_bits)}){preview}")

        digest_text = "\n".join(lines)[: self.config.digest_chars_per_subfolder]
        return SubfolderDigest(
            subfolder=subfolder,
            top_folder=docs[0].top_folder if docs else "(root)",
            doc_count=len(docs),
            xlsx_count=xlsx_cnt,
            eml_count=eml_cnt,
            orig_chars=orig_chars,
            digest_text=digest_text,
            high_signal_docs=top_docs,
        )
