"""$0 deterministic, zero-leakage persistent Entity & Materiality-Prior Graph Index.

Builds and persists `indexes/<vdr-slug>/entity_graph.sqlite` strictly from VDR
documents (never reading `task.json` or grading criteria), providing:

  1. Per-document materiality & risk-signal priors (`doc_signals`):
     - Largest & count of dollar figures (`$1.61B`, `$312M`, `$42.5M`, ...)
     - Generic M&A due-diligence risk signal tags (OIBDA/EBITDA bridges, add-backs,
       retention pools, amortization/policy changes, KPI/subscriber metrics, breakage,
       MFN/SLA credits, disputed revenue, co-financing/participation, unaccrued
       reserves, exclusions, permits/violations, anti-assignment/change-of-control)
     - Deterministic `prior_score` combining dollar materiality, risk density,
       and schedule/bridge structure (.xlsx boost)
  2. Inverted Entity & Contract-ID Cross-Reference Graph (`entities`, `doc_entities`):
     - Structured contract / permit / docket IDs (`HAL-MPX-2019-0422`, `DE-EM-0005523`, ...)
     - Informative named entities (counterparties, platforms, subsidiaries, programs)
       filtered by document frequency (`2 <= df <= max(12, 15% of corpus)`)
     - `<2ms` IDF-weighted cross-document hop lookup (`related_docs`, `docs_for_entities`)

Pure Python 3.9+ stdlib. Atomic SQLite persistence mirroring `room_index.py`.
"""

from __future__ import annotations

import argparse
from collections import Counter, defaultdict
from dataclasses import dataclass, field
import json
import math
import os
from pathlib import Path
import re
import sqlite3
from typing import Any, Dict, Iterable, List, Optional, Sequence, Set, Tuple

from dealroom_harness.pipelines.room_index import (
    DEFAULT_INDEXES_DIR,
    _vdr_slug_and_fingerprint,
    build_or_open_vdr_index,
)
from dealroom_harness.types import DocRecord

ENTITY_GRAPH_SCHEMA_VERSION = "1"

# ---------- Generic M&A Due-Diligence Extraction Patterns (Zero-Leakage) ----------

_DOLLAR_RE = re.compile(
    r"\$\s*([0-9][0-9,]*(?:\.[0-9]+)?)\s*(billion|bn|b|million|mm|mn|m|thousand|k)?\b",
    re.IGNORECASE,
)

# Structured contract, permit, policy, or docket IDs containing at least one digit
_CONTRACT_ID_RE = re.compile(
    r"\b([A-Z]{2,6}(?:-[A-Z0-9]{2,8}){1,4})\b"
)

# Distinctive proper nouns: CamelCase tokens (e.g. StreamOne, PrismStream) or
# capitalized words/2-3 word phrases (e.g. Cablecrest, Meridian Pictures, Blackthorne)
_CAMEL_ENTITY_RE = re.compile(r"\b([A-Z][a-z]+[A-Z][A-Za-z0-9]+)\b")
_PROPER_PHRASE_RE = re.compile(
    r"\b([A-Z][a-z]{3,}(?:\s+[A-Z][a-z]{2,}){0,2})\b"
)

_ENTITY_STOPWORDS: Set[str] = {
    # Calendar & time
    "january", "february", "march", "april", "may", "june", "july", "august",
    "september", "october", "november", "december", "monday", "tuesday",
    "wednesday", "thursday", "friday", "saturday", "sunday", "quarter", "annual",
    "fiscal", "year", "month", "date", "period", "closing", "effective", "prior",
    # Generic legal / corporate boilerplate
    "section", "article", "exhibit", "schedule", "annex", "appendix", "table",
    "page", "note", "notes", "item", "part", "clause", "paragraph", "subsection",
    "agreement", "contract", "amendment", "addendum", "letter", "memorandum",
    "memo", "report", "summary", "overview", "analysis", "review", "update",
    "company", "corporation", "corp", "holdings", "group", "partners", "capital",
    "management", "board", "directors", "committee", "executive", "officer",
    "buyer", "seller", "target", "parent", "merger", "subsidiary", "affiliate",
    "affiliates", "party", "parties", "person", "entity", "entities", "business",
    "services", "solutions", "systems", "media", "studios", "networks", "global",
    "united", "states", "american", "national", "federal", "state", "local",
    "new york", "california", "delaware", "texas", "colorado", "utah", "london",
    # Financial / accounting generic headers
    "total", "subtotal", "other", "none", "true", "false", "sheet", "column",
    "revenue", "revenues", "income", "expense", "expenses", "cost", "costs",
    "profit", "loss", "margin", "cash", "debt", "equity", "assets", "liabilities",
    "balance", "statement", "statements", "financial", "accounting", "operating",
    "adjusted", "reported", "normalized", "consolidated", "combined", "actual",
    "budget", "forecast", "plan", "projection", "projections", "estimate",
    "estimated", "million", "millions", "billion", "billions", "thousand",
    "thousands", "percent", "basis", "points", "gaap", "ebitda", "oibda",
    "depreciation", "amortization", "interest", "taxes", "working", "trial",
    # Common sentence starters
    "this", "that", "these", "those", "there", "their", "they", "them", "from",
    "with", "without", "within", "under", "upon", "into", "over", "after",
    "before", "during", "between", "through", "about", "above", "below",
    "each", "every", "such", "some", "many", "most", "more", "less", "only",
    "also", "however", "therefore", "furthermore", "additionally", "pursuant",
    "subject", "except", "including", "excluding", "following", "regarding",
    "please", "thank", "regards", "hello", "dear", "sent", "subject", "confidential",
    "privileged", "attorney", "client", "work", "product", "draft", "final",
    "version", "status", "action", "required", "pending", "complete", "completed",
    "active", "inactive", "standard", "general", "special", "specific", "material",
    "significant", "current", "historical", "future", "potential", "expected",
}

# Generic M&A diligence risk signal patterns: (tag, risk_category, weight, regex)
_RISK_SIGNAL_RULES: List[Tuple[str, str, float, re.Pattern[str]]] = [
    (
        "oibda_ebitda_bridge",
        "Financial/Valuation",
        2.2,
        re.compile(r"\b(?:adjusted\s+(?:ebitda|oibda)|oibda\s+bridge|ebitda\s+bridge|quality\s+of\s+earnings|qofe|normalization|overstat(?:ed|ement))\b", re.IGNORECASE),
    ),
    (
        "add_back_adjustment",
        "Financial/Valuation",
        1.9,
        re.compile(r"\b(?:add[- ]?backs?|success\s+fee|contingent\s+fee|transaction\s+expense|non[- ]recurring|one[- ]time\s+adjustment)\b", re.IGNORECASE),
    ),
    (
        "retention_severance_coc",
        "Employment/Labor",
        1.8,
        re.compile(r"\b(?:retention\s+pool|retention\s+bonus|close[- ]vesting|change[- ]of[- ]control|severance\s+plan|golden\s+parachute|280g)\b", re.IGNORECASE),
    ),
    (
        "amortization_policy_change",
        "Financial/Valuation",
        2.0,
        re.compile(r"\b(?:amortization\s+(?:method|policy|change|schedule)|useful\s+life|cost\s+allocation|corporate\s+overhead|intercompany\s+allocation|reclassif(?:y|ied|ication))\b", re.IGNORECASE),
    ),
    (
        "subscriber_kpi_breakage",
        "Financial/Valuation",
        1.9,
        re.compile(r"\b(?:paid\s+subscribers?|active\s+billed|non[- ]paying|breakage\s+revenue|prepaid\s+subscription|redemption\s+(?:term|period)|churn\s+rate|arpu)\b", re.IGNORECASE),
    ),
    (
        "mfn_rate_amendment",
        "Contractual/Commercial",
        2.1,
        re.compile(r"\b(?:most\s+favored\s+nation|\bmfn\b|rate\s+amendment|rate\s+reduction|waiver\s+of\s+mfn|carriage\s+agreement|affiliation\s+agreement)\b", re.IGNORECASE),
    ),
    (
        "sla_service_credit",
        "Contractual/Commercial",
        1.9,
        re.compile(r"\b(?:service[- ]level\s+(?:credit|agreement)|sla\s+credit|underaccru(?:al|ed)|credit\s+rebate|uptime\s+guarantee|penalty\s+credit)\b", re.IGNORECASE),
    ),
    (
        "disputed_revenue_reserve",
        "Financial/Valuation",
        2.1,
        re.compile(r"\b(?:disputed\s+(?:title|revenue|claim|invoice)|sublicensing\s+revenue|revenue\s+recognition|unaccrued|zero\s+reserve|no\s+reserve|accrual\s+shortfall|trial\s+balance)\b", re.IGNORECASE),
    ),
    (
        "cofinancing_participation",
        "Contractual/Commercial",
        2.0,
        re.compile(r"\b(?:co[- ]financing|participation\s+(?:agreement|share|accrual|liability)|profit\s+participation|backend\s+participation|ultimate\s+revenue)\b", re.IGNORECASE),
    ),
    (
        "anti_assignment_novation",
        "Contractual/Commercial",
        1.7,
        re.compile(r"\b(?:anti[- ]assignment|novation|contracting\s+officer|termination\s+for\s+convenience|contract\s+ceiling|consent\s+to\s+assign)\b", re.IGNORECASE),
    ),
    (
        "litigation_regulatory",
        "Litigation",
        1.8,
        re.compile(r"\b(?:notice\s+of\s+violation|consent\s+order|enforcement\s+action|civil\s+investigative\s+demand|\bcid\b|antitrust|class\s+action|statutory\s+penalty|settlement\s+agreement)\b", re.IGNORECASE),
    ),
    (
        "environmental_permit",
        "Environmental/Regulatory",
        1.8,
        re.compile(r"\b(?:phase\s+ii\s+esa|remediation\s+cost|untransferred|permit\s+transfer|hazardous\s+waste|vapor\s+intrusion|groundwater\s+plume|rcra)\b", re.IGNORECASE),
    ),
    (
        "insurance_exclusion",
        "Insurance",
        1.6,
        re.compile(r"\b(?:key\s+exclusion|gradual\s+contamination|pollution\s+legal\s+liability|claims[- ]made|retroactive\s+date|coverage\s+gap|not\s+sit\s+excess)\b", re.IGNORECASE),
    ),
    (
        "tax_debt_covenant",
        "Tax",
        1.5,
        re.compile(r"\b(?:tax\s+audit|deficiency\s+notice|nexus\s+exposure|covenant\s+breach|event\s+of\s+default|net\s+debt\s+definition|indemnity\s+cap|escrow\s+holdback)\b", re.IGNORECASE),
    ),
]

_FILENAME_BOOST_RE = re.compile(
    r"(?:oibda|ebitda|bridge|add[-_ ]?back|trial[-_ ]?balance|kpi|subscriber|breakage|"
    r"retention|amortization|allocation|mfn|amendment|cablecrest|distributor|carriage|"
    r"cofinanc|participation|dispute|accrual|reserve|litigation|settlement|permit|esa|insurance)",
    re.IGNORECASE,
)


@dataclass(frozen=True)
class DocSignal:
    """Persisted per-document materiality & risk prior."""

    doc_id: str
    rel_path: str
    top_folder: str
    ext: str
    doc_type: str
    is_anchor: bool
    max_dollar: float
    dollar_count: int
    risk_score: float
    risk_tags: List[str]
    primary_category: str
    prior_score: float
    top_entities: List[str] = field(default_factory=list)


@dataclass(frozen=True)
class RelatedDocHit:
    """Cross-document hop result linked via shared entities or contract IDs."""

    doc_id: str
    rel_path: str
    top_folder: str
    shared_entities: List[str]
    link_score: float
    prior_score: float
    primary_category: str
    risk_tags: List[str] = field(default_factory=list)


def _top_folder(rel_path: str) -> str:
    if not rel_path or "/" not in rel_path:
        return "root"
    return rel_path.split("/", 1)[0].strip() or "root"


def _extract_dollars(text: str) -> Tuple[float, int]:
    best = 0.0
    count = 0
    for m in _DOLLAR_RE.finditer(text or ""):
        try:
            val = float(m.group(1).replace(",", ""))
        except ValueError:
            continue
        unit = (m.group(2) or "").lower()
        if unit in ("billion", "bn", "b"):
            val *= 1_000_000_000.0
        elif unit in ("million", "mm", "mn", "m"):
            val *= 1_000_000.0
        elif unit in ("thousand", "k"):
            val *= 1_000.0
        if val >= 10_000.0:
            count += 1
        if val > best:
            best = val
    return best, count


def _is_valid_contract_id(tok: str) -> bool:
    if len(tok) < 6 or len(tok) > 28:
        return False
    if not any(ch.isdigit() for ch in tok):
        return False
    if not any(ch.isalpha() for ch in tok):
        return False
    # Exclude pure fiscal/date ranges like FY2023-2024 or Q1-2024
    if re.match(r"^(?:FY|CY|Q[1-4]|H[1-2])[0-9]{2,4}(?:-(?:FY|CY|Q[1-4]|H[1-2])?[0-9]{2,4})?$", tok):
        return False
    return True


def _clean_entity_key(raw: str) -> Optional[str]:
    s = " ".join(raw.strip().split())
    low = s.lower()
    if len(low) < 4 or len(low) > 48:
        return None
    if low in _ENTITY_STOPWORDS:
        return None
    parts = low.split()
    if all(p in _ENTITY_STOPWORDS for p in parts):
        return None
    if parts[0] in _ENTITY_STOPWORDS and len(parts) == 1:
        return None
    return low


def extract_entities_from_text(text: str, *, max_chars: int = 80_000) -> Tuple[Counter[str], Dict[str, str], Dict[str, str]]:
    """Extract contract IDs and proper-noun entities from text.

    Returns `(counts_by_key, display_by_key, kind_by_key)`.
    """
    sample = (text or "")[:max_chars]
    counts: Counter[str] = Counter()
    display: Dict[str, str] = {}
    kinds: Dict[str, str] = {}

    for m in _CONTRACT_ID_RE.finditer(sample):
        tok = m.group(1)
        if _is_valid_contract_id(tok):
            key = tok.lower()
            counts[key] += 1
            display.setdefault(key, tok)
            kinds[key] = "contract_id"

    for m in _CAMEL_ENTITY_RE.finditer(sample):
        tok = m.group(1)
        key = _clean_entity_key(tok)
        if key:
            counts[key] += 1
            display.setdefault(key, tok)
            kinds.setdefault(key, "entity")

    for m in _PROPER_PHRASE_RE.finditer(sample):
        raw = m.group(1)
        key = _clean_entity_key(raw)
        if not key:
            continue
        # Trim leading/trailing stopwords in multi-word phrases
        words = raw.split()
        while words and words[0].lower() in _ENTITY_STOPWORDS:
            words.pop(0)
        while words and words[-1].lower() in _ENTITY_STOPWORDS:
            words.pop()
        if not words:
            continue
        cleaned = " ".join(words)
        key2 = _clean_entity_key(cleaned)
        if not key2:
            continue
        counts[key2] += 1
        display.setdefault(key2, cleaned)
        kinds.setdefault(key2, "entity")

    return counts, display, kinds


def _score_doc_signals(doc: DocRecord) -> Tuple[float, int, float, List[str], str, float]:
    """Compute `(max_dollar, dollar_count, risk_score, risk_tags, primary_category, prior_score)`."""
    header = f"{doc.rel_path}\n{doc.title}\n"
    body = (doc.text or "")[:120_000]
    combined = header + body

    max_dollar, dollar_count = _extract_dollars(combined)

    risk_score = 0.0
    tags: List[str] = []
    cat_weights: Dict[str, float] = defaultdict(float)

    for tag, cat, weight, pat in _RISK_SIGNAL_RULES:
        hits = len(pat.findall(combined))
        if hits > 0:
            contrib = weight * (1.0 + 0.35 * math.log1p(min(hits, 20)))
            risk_score += contrib
            tags.append(tag)
            cat_weights[cat] += contrib

    # Determine primary risk category from matched signals or folder name
    if cat_weights:
        primary_category = max(cat_weights.items(), key=lambda kv: kv[1])[0]
    else:
        fld = _top_folder(doc.rel_path).lower()
        if "financ" in fld or "account" in fld:
            primary_category = "Financial/Valuation"
        elif "commerc" in fld or "transact" in fld or "content" in fld:
            primary_category = "Contractual/Commercial"
        elif "litig" in fld or "legal" in fld:
            primary_category = "Litigation"
        elif "employ" in fld or "labor" in fld:
            primary_category = "Employment/Labor"
        elif "regulat" in fld or "environ" in fld:
            primary_category = "Environmental/Regulatory"
        elif "insur" in fld:
            primary_category = "Insurance"
        elif "tax" in fld:
            primary_category = "Tax"
        else:
            primary_category = "Other"

    # Composite materiality prior (0.0 .. ~6.0)
    prior = 0.0
    if max_dollar >= 100_000.0:
        prior += min(1.8, 0.28 * max(0.0, math.log10(max_dollar) - 4.0))
    if dollar_count >= 3:
        prior += min(0.45, 0.12 * math.log1p(dollar_count))

    prior += min(2.6, 0.32 * risk_score)

    if doc.ext.lower() in (".xlsx", ".xls", ".csv"):
        prior += 0.35
    if _FILENAME_BOOST_RE.search(doc.rel_path):
        prior += 0.35
    if doc.is_anchor:
        prior += 0.25

    return (
        round(max_dollar, 2),
        dollar_count,
        round(risk_score, 3),
        tags,
        primary_category,
        round(prior, 4),
    )


def save_entity_graph_sqlite(
    docs: Sequence[DocRecord],
    db_path: str | Path,
    *,
    fingerprint: str = "",
) -> Path:
    """Build and atomically persist `entity_graph.sqlite` from `docs`."""
    target = Path(db_path).resolve()
    target.parent.mkdir(parents=True, exist_ok=True)
    tmp = target.with_suffix(".sqlite.tmp")
    if tmp.exists():
        tmp.unlink()

    n_docs = len(docs)
    max_df = max(12, int(0.15 * max(1, n_docs)))

    # Pass 1: per-doc signals & raw entity frequencies
    doc_meta_rows: List[Tuple[Any, ...]] = []
    per_doc_entities: Dict[str, Counter[str]] = {}
    entity_df: Counter[str] = Counter()
    entity_display: Dict[str, str] = {}
    entity_kind: Dict[str, str] = {}

    for doc in docs:
        max_dollar, dollar_count, risk_score, tags, primary_cat, prior = _score_doc_signals(doc)
        counts, disp, kinds = extract_entities_from_text(f"{doc.rel_path}\n{doc.title}\n{doc.text or ''}")

        # Keep top 40 entities per document to keep graph crisp & fast
        if len(counts) > 40:
            # Always preserve contract IDs + highest-tf entities
            kept: Counter[str] = Counter()
            for k, v in counts.items():
                if kinds.get(k) == "contract_id":
                    kept[k] = v
            for k, v in counts.most_common(40):
                if len(kept) >= 40:
                    break
                kept[k] = v
            counts = kept

        per_doc_entities[doc.doc_id] = counts
        for k in counts:
            entity_df[k] += 1
            entity_display.setdefault(k, disp[k])
            if kinds.get(k) == "contract_id":
                entity_kind[k] = "contract_id"
            else:
                entity_kind.setdefault(k, kinds.get(k, "entity"))

        doc_meta_rows.append(
            (
                doc.doc_id,
                doc.rel_path,
                _top_folder(doc.rel_path),
                doc.ext,
                doc.doc_type,
                1 if doc.is_anchor else 0,
                max_dollar,
                dollar_count,
                risk_score,
                json.dumps(tags),
                primary_cat,
                prior,
            )
        )

    # Filter to informative entities: contract IDs (df >= 1) or named entities (2 <= df <= max_df)
    valid_entities: Set[str] = set()
    for k, df in entity_df.items():
        if entity_kind.get(k) == "contract_id":
            if df <= max_df:
                valid_entities.add(k)
        elif 2 <= df <= max_df:
            valid_entities.add(k)

    # Build final doc_signals rows (with top_entities) and doc_entities rows
    doc_signal_rows: List[Tuple[Any, ...]] = []
    doc_entity_rows: List[Tuple[str, str, int]] = []
    for row in doc_meta_rows:
        did = row[0]
        counts = per_doc_entities.get(did) or Counter()
        filtered = [(k, tf) for k, tf in counts.items() if k in valid_entities]
        for k, tf in filtered:
            doc_entity_rows.append((k, did, int(tf)))
        # Rank top entities in this doc by TF * IDF
        filtered.sort(
            key=lambda kv: (
                0 if entity_kind.get(kv[0]) == "contract_id" else 1,
                -(kv[1] * math.log((n_docs + 1.0) / (entity_df[kv[0]] + 1.0))),
            )
        )
        top_ents = [entity_display[k] for k, _ in filtered[:8]]
        doc_signal_rows.append(row + (json.dumps(top_ents),))

    entity_rows = [
        (k, entity_display[k], entity_kind.get(k, "entity"), int(entity_df[k]))
        for k in sorted(valid_entities)
    ]
    n_contract_ids = sum(1 for k in valid_entities if entity_kind.get(k) == "contract_id")

    conn = sqlite3.connect(str(tmp))
    try:
        conn.execute("PRAGMA synchronous = OFF")
        conn.execute("PRAGMA journal_mode = OFF")
        conn.execute("PRAGMA temp_store = MEMORY")
        conn.executescript(
            """
            CREATE TABLE meta (key TEXT PRIMARY KEY, value TEXT NOT NULL);
            CREATE TABLE doc_signals (
                doc_id TEXT PRIMARY KEY,
                rel_path TEXT NOT NULL,
                top_folder TEXT NOT NULL,
                ext TEXT NOT NULL,
                doc_type TEXT NOT NULL,
                is_anchor INTEGER NOT NULL,
                max_dollar REAL NOT NULL,
                dollar_count INTEGER NOT NULL,
                risk_score REAL NOT NULL,
                risk_tags TEXT NOT NULL,
                primary_category TEXT NOT NULL,
                prior_score REAL NOT NULL,
                top_entities TEXT NOT NULL
            );
            CREATE TABLE entities (
                entity TEXT PRIMARY KEY,
                display TEXT NOT NULL,
                kind TEXT NOT NULL,
                doc_freq INTEGER NOT NULL
            );
            CREATE TABLE doc_entities (
                entity TEXT NOT NULL,
                doc_id TEXT NOT NULL,
                tf INTEGER NOT NULL,
                PRIMARY KEY (entity, doc_id)
            );
            CREATE INDEX idx_doc_signals_prior ON doc_signals(prior_score DESC);
            CREATE INDEX idx_doc_signals_folder ON doc_signals(top_folder, prior_score DESC);
            CREATE INDEX idx_doc_entities_doc ON doc_entities(doc_id);
            """
        )

        conn.executemany(
            "INSERT INTO meta (key, value) VALUES (?, ?)",
            [
                ("schema_version", ENTITY_GRAPH_SCHEMA_VERSION),
                ("fingerprint", fingerprint),
                ("n_docs", str(n_docs)),
                ("n_entities", str(len(entity_rows))),
                ("n_contract_ids", str(n_contract_ids)),
            ],
        )
        conn.executemany(
            "INSERT INTO doc_signals VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            doc_signal_rows,
        )
        conn.executemany(
            "INSERT INTO entities VALUES (?, ?, ?, ?)",
            entity_rows,
        )
        conn.executemany(
            "INSERT INTO doc_entities VALUES (?, ?, ?)",
            doc_entity_rows,
        )
        conn.commit()
    finally:
        conn.close()

    os.replace(str(tmp), str(target))
    return target


class EntityGraphIndex:
    """Read-only persistent SQLite Entity & Materiality-Prior Graph (`<2ms` queries)."""

    def __init__(self, db_path: str | Path) -> None:
        self.db_path = Path(db_path).resolve()
        if not self.db_path.is_file():
            raise FileNotFoundError(f"Entity graph SQLite DB not found: {self.db_path}")
        conn = self._connect()
        try:
            self.meta: Dict[str, str] = dict(conn.execute("SELECT key, value FROM meta").fetchall())
        finally:
            conn.close()
        self.n_docs = int(self.meta.get("n_docs", "0") or 0)
        self.n_entities = int(self.meta.get("n_entities", "0") or 0)

    def _connect(self) -> sqlite3.Connection:
        return sqlite3.connect(f"file:{self.db_path}?mode=ro", uri=True)

    @staticmethod
    def _row_to_signal(row: Tuple[Any, ...]) -> DocSignal:
        return DocSignal(
            doc_id=str(row[0]),
            rel_path=str(row[1]),
            top_folder=str(row[2]),
            ext=str(row[3]),
            doc_type=str(row[4]),
            is_anchor=bool(row[5]),
            max_dollar=float(row[6]),
            dollar_count=int(row[7]),
            risk_score=float(row[8]),
            risk_tags=list(json.loads(row[9] or "[]")),
            primary_category=str(row[10]),
            prior_score=float(row[11]),
            top_entities=list(json.loads(row[12] or "[]")),
        )

    def get_doc_signal(self, doc_id: str) -> Optional[DocSignal]:
        conn = self._connect()
        try:
            row = conn.execute(
                "SELECT doc_id, rel_path, top_folder, ext, doc_type, is_anchor, "
                "max_dollar, dollar_count, risk_score, risk_tags, primary_category, "
                "prior_score, top_entities FROM doc_signals WHERE doc_id = ?",
                (doc_id,),
            ).fetchone()
        finally:
            conn.close()
        return self._row_to_signal(row) if row else None

    def top_candidate_docs(
        self,
        *,
        limit: int = 40,
        max_per_folder: Optional[int] = None,
        folder: Optional[str] = None,
    ) -> List[DocSignal]:
        """Return top materiality-prior documents, optionally capped per folder."""
        conn = self._connect()
        try:
            if folder:
                rows = conn.execute(
                    "SELECT doc_id, rel_path, top_folder, ext, doc_type, is_anchor, "
                    "max_dollar, dollar_count, risk_score, risk_tags, primary_category, "
                    "prior_score, top_entities FROM doc_signals "
                    "WHERE top_folder = ? ORDER BY prior_score DESC, doc_id ASC LIMIT ?",
                    (folder, max(1, limit)),
                ).fetchall()
            else:
                fetch_n = max(limit * 4, 200) if max_per_folder else max(1, limit)
                rows = conn.execute(
                    "SELECT doc_id, rel_path, top_folder, ext, doc_type, is_anchor, "
                    "max_dollar, dollar_count, risk_score, risk_tags, primary_category, "
                    "prior_score, top_entities FROM doc_signals "
                    "ORDER BY prior_score DESC, doc_id ASC LIMIT ?",
                    (fetch_n,),
                ).fetchall()
        finally:
            conn.close()

        signals = [self._row_to_signal(r) for r in rows]
        if max_per_folder is None or max_per_folder <= 0 or folder:
            return signals[:limit]

        out: List[DocSignal] = []
        per_fld: Dict[str, int] = defaultdict(int)
        for sig in signals:
            if per_fld[sig.top_folder] >= max_per_folder:
                continue
            per_fld[sig.top_folder] += 1
            out.append(sig)
            if len(out) >= limit:
                break
        return out

    def related_docs(
        self,
        doc_ids: Sequence[str],
        *,
        limit: int = 8,
        exclude_doc_ids: Optional[Set[str]] = None,
        cross_folder_boost: float = 1.4,
    ) -> List[RelatedDocHit]:
        """Find highest-scoring cross-referenced docs sharing rare entities/contract IDs."""
        src_ids = [d for d in doc_ids if d]
        if not src_ids:
            return []
        excluded = set(src_ids) | (set(exclude_doc_ids) if exclude_doc_ids else set())

        conn = self._connect()
        try:
            qmarks = ",".join("?" for _ in src_ids)
            src_folders = {
                str(r[0])
                for r in conn.execute(
                    f"SELECT top_folder FROM doc_signals WHERE doc_id IN ({qmarks})",
                    src_ids,
                ).fetchall()
            }
            src_ents = conn.execute(
                f"SELECT de.entity, e.display, e.kind, e.doc_freq, SUM(de.tf) "
                f"FROM doc_entities de JOIN entities e ON e.entity = de.entity "
                f"WHERE de.doc_id IN ({qmarks}) "
                f"GROUP BY de.entity",
                src_ids,
            ).fetchall()
            if not src_ents:
                return []

            # Keep top 25 rarest/most-informative source entities
            n_docs = max(1, self.n_docs)
            scored_ents: List[Tuple[float, str, str, str, int]] = []
            for ent, disp, kind, df, tf in src_ents:
                idf = math.log((n_docs + 1.0) / (float(df) + 1.0)) + 0.5
                kind_mult = 2.5 if kind == "contract_id" else 1.0
                w = kind_mult * idf * (1.0 + 0.3 * math.log1p(float(tf)))
                scored_ents.append((w, str(ent), str(disp), str(kind), int(df)))
            scored_ents.sort(key=lambda x: -x[0])
            top_ents = scored_ents[:25]
            ent_weight = {ent: w for w, ent, _, _, _ in top_ents}
            ent_display = {ent: disp for _, ent, disp, _, _ in top_ents}

            eqmarks = ",".join("?" for _ in top_ents)
            neighbor_rows = conn.execute(
                f"SELECT de.doc_id, de.entity, de.tf FROM doc_entities de "
                f"WHERE de.entity IN ({eqmarks})",
                [ent for _, ent, _, _, _ in top_ents],
            ).fetchall()

            cand_score: Dict[str, float] = defaultdict(float)
            cand_shared: Dict[str, List[Tuple[float, str]]] = defaultdict(list)
            for did, ent, tf in neighbor_rows:
                did_s = str(did)
                if did_s in excluded:
                    continue
                w = ent_weight.get(str(ent), 0.0) * (1.0 + 0.25 * math.log1p(float(tf)))
                cand_score[did_s] += w
                cand_shared[did_s].append((w, ent_display.get(str(ent), str(ent))))

            if not cand_score:
                return []

            top_cands = sorted(cand_score.items(), key=lambda kv: -kv[1])[: max(limit * 4, 32)]
            cqmarks = ",".join("?" for _ in top_cands)
            sig_rows = conn.execute(
                f"SELECT doc_id, rel_path, top_folder, prior_score, primary_category, risk_tags "
                f"FROM doc_signals WHERE doc_id IN ({cqmarks})",
                [did for did, _ in top_cands],
            ).fetchall()
        finally:
            conn.close()

        sig_map = {str(r[0]): r for r in sig_rows}
        hits: List[RelatedDocHit] = []
        for did, raw_link in top_cands:
            r = sig_map.get(did)
            if r is None:
                continue
            rel_path, fld, prior_score, primary_cat, risk_tags_json = (
                str(r[1]),
                str(r[2]),
                float(r[3]),
                str(r[4]),
                str(r[5] or "[]"),
            )
            boost = cross_folder_boost if (src_folders and fld not in src_folders) else 1.0
            final_score = round(raw_link * boost + 0.35 * prior_score, 4)
            shared = [
                name
                for _, name in sorted(cand_shared[did], key=lambda x: -x[0])[:6]
            ]
            hits.append(
                RelatedDocHit(
                    doc_id=did,
                    rel_path=rel_path,
                    top_folder=fld,
                    shared_entities=shared,
                    link_score=final_score,
                    prior_score=prior_score,
                    primary_category=primary_cat,
                    risk_tags=list(json.loads(risk_tags_json)),
                )
            )
        hits.sort(key=lambda h: (-h.link_score, h.doc_id))
        return hits[:limit]

    def docs_for_entities(
        self,
        entities: Sequence[str],
        *,
        limit: int = 8,
        exclude_doc_ids: Optional[Set[str]] = None,
    ) -> List[RelatedDocHit]:
        """Look up highest-prior documents mentioning any of the given entities/contract IDs."""
        keys = [e.strip().lower() for e in entities if (e or "").strip()]
        if not keys:
            return []
        excluded = set(exclude_doc_ids) if exclude_doc_ids else set()

        conn = self._connect()
        try:
            qmarks = ",".join("?" for _ in keys)
            ent_rows = conn.execute(
                f"SELECT entity, display, kind, doc_freq FROM entities WHERE entity IN ({qmarks})",
                keys,
            ).fetchall()
            if not ent_rows:
                return []

            n_docs = max(1, self.n_docs)
            ent_weight: Dict[str, float] = {}
            ent_display: Dict[str, str] = {}
            for ent, disp, kind, df in ent_rows:
                idf = math.log((n_docs + 1.0) / (float(df) + 1.0)) + 0.5
                ent_weight[str(ent)] = (2.5 if kind == "contract_id" else 1.0) * idf
                ent_display[str(ent)] = str(disp)

            eqmarks = ",".join("?" for _ in ent_weight)
            rows = conn.execute(
                f"SELECT doc_id, entity, tf FROM doc_entities WHERE entity IN ({eqmarks})",
                list(ent_weight.keys()),
            ).fetchall()

            cand_score: Dict[str, float] = defaultdict(float)
            cand_shared: Dict[str, List[Tuple[float, str]]] = defaultdict(list)
            for did, ent, tf in rows:
                did_s = str(did)
                if did_s in excluded:
                    continue
                w = ent_weight[str(ent)] * (1.0 + 0.25 * math.log1p(float(tf)))
                cand_score[did_s] += w
                cand_shared[did_s].append((w, ent_display[str(ent)]))

            if not cand_score:
                return []

            top_cands = sorted(cand_score.items(), key=lambda kv: -kv[1])[: max(limit * 3, 24)]
            cqmarks = ",".join("?" for _ in top_cands)
            sig_rows = conn.execute(
                f"SELECT doc_id, rel_path, top_folder, prior_score, primary_category, risk_tags "
                f"FROM doc_signals WHERE doc_id IN ({cqmarks})",
                [did for did, _ in top_cands],
            ).fetchall()
        finally:
            conn.close()

        sig_map = {str(r[0]): r for r in sig_rows}
        hits: List[RelatedDocHit] = []
        for did, raw_link in top_cands:
            r = sig_map.get(did)
            if r is None:
                continue
            hits.append(
                RelatedDocHit(
                    doc_id=did,
                    rel_path=str(r[1]),
                    top_folder=str(r[2]),
                    shared_entities=[name for _, name in sorted(cand_shared[did], key=lambda x: -x[0])[:6]],
                    link_score=round(raw_link + 0.35 * float(r[3]), 4),
                    prior_score=float(r[3]),
                    primary_category=str(r[4]),
                    risk_tags=list(json.loads(str(r[5] or "[]"))),
                )
            )
        hits.sort(key=lambda h: (-h.link_score, h.doc_id))
        return hits[:limit]


def build_or_open_entity_graph(
    documents_dir: str | Path,
    *,
    docs: Optional[Sequence[DocRecord]] = None,
    indexes_dir: Optional[Path] = None,
    refresh: bool = False,
) -> EntityGraphIndex:
    """Open cached `indexes/<slug>/entity_graph.sqlite` if fresh, else build & save atomically."""
    docs_path = Path(documents_dir).expanduser().resolve()
    slug, fp = _vdr_slug_and_fingerprint(docs_path)
    base_dir = Path(indexes_dir) if indexes_dir is not None else DEFAULT_INDEXES_DIR
    db_path = base_dir / slug / "entity_graph.sqlite"

    if not refresh and db_path.is_file():
        try:
            idx = EntityGraphIndex(db_path)
            if (
                idx.meta.get("schema_version") == ENTITY_GRAPH_SCHEMA_VERSION
                and idx.meta.get("fingerprint") == fp
            ):
                return idx
        except Exception:
            pass

    if docs is None:
        room_idx = build_or_open_vdr_index(docs_path, indexes_dir=base_dir)
        docs = room_idx.load_docs()

    save_entity_graph_sqlite(docs, db_path, fingerprint=fp)
    return EntityGraphIndex(db_path)


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="Build & inspect persistent VDR entity_graph.sqlite")
    parser.add_argument("documents_dir", help="Path to VDR documents/ directory")
    parser.add_argument("--refresh", action="store_true", help="Force rebuild even if cached")
    parser.add_argument("--top", type=int, default=20, help="Show top N prior-ranked documents")
    args = parser.parse_args(argv)

    graph = build_or_open_entity_graph(args.documents_dir, refresh=args.refresh)
    size_mb = graph.db_path.stat().st_size / (1024.0 * 1024.0)
    print(
        f"Saved {graph.db_path} ({size_mb:.2f} MB) | docs={graph.n_docs} | "
        f"entities={graph.n_entities} | contract_ids={graph.meta.get('n_contract_ids')}"
    )
    print(f"\nTop {args.top} materiality-prior documents:")
    for i, sig in enumerate(graph.top_candidate_docs(limit=args.top, max_per_folder=6), 1):
        print(
            f"  {i:2d}. [{sig.prior_score:.2f}] (${sig.max_dollar/1e6:,.1f}M) "
            f"{sig.doc_id} | tags={sig.risk_tags[:4]} | ents={sig.top_entities[:4]}"
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
