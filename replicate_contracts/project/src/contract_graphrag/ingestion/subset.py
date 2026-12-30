"""Select the CUAD contracts used by the project.

The subset groups companies that appear in several contracts, so that
cross-document questions (shared parties, repeated clauses) have answers.
"""

import csv
from pathlib import Path

# Companies that appear in more than one CUAD contract. A contract joins the
# subset when any of these names shows up in its parties or its file name.
# Lower case, because matching is case-insensitive.
SUBSET_PARTIES: tuple[str, ...] = (
    "bellring",
    "premier nutrition",
    "cardlytics",
    "verticalnet",
    "federated",
    "excite",
    "bravatek",
    "leju",
    "yisheng",
)


def _matches(row: dict[str, str]) -> bool:
    """Tell whether a row of master_clauses.csv belongs to the subset."""
    # Search the parties and the file name together, in lower case: some
    # companies are only named in one of the two columns.
    haystack = f"{row['Parties']} {row['Filename']}".lower()
    return any(party in haystack for party in SUBSET_PARTIES)


def select_subset(cuad_dir: Path) -> list[Path]:
    """Return the sorted PDF paths of the contracts in the subset.

    The CSV and the PDF folder differ in case and extension, and the PDFs sit
    in nested folders (Part_*/<contract type>/), so files are matched by
    lower-cased stem.
    """
    # Index every PDF under full_contract_pdf/ by its lower-cased name without
    # extension. rglob walks the nested folders; the suffix check accepts both
    # ".pdf" and ".PDF".
    pdfs_by_stem = {
        p.stem.lower(): p for p in (cuad_dir / "full_contract_pdf").rglob("*") if p.suffix.lower() == ".pdf"
    }

    # Read the CUAD annotations table and keep the rows of the subset.
    # "utf-8-sig" drops the byte-order mark at the start of the file, which
    # would otherwise end up glued to the first column name.
    with open(cuad_dir / "master_clauses.csv", encoding="utf-8-sig", newline="") as f:
        rows = [row for row in csv.DictReader(f) if _matches(row)]

    # Map each selected row to its PDF. A set removes duplicates; a missing
    # PDF is an error, because a silently skipped contract would go unnoticed.
    selected = set()
    for row in rows:
        stem = Path(row["Filename"]).stem.lower()
        if stem not in pdfs_by_stem:
            raise FileNotFoundError(f"No PDF found for {row['Filename']}")
        selected.add(pdfs_by_stem[stem])

    # Sorted, so every run ingests the contracts in the same order.
    return sorted(selected)
