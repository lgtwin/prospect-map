"""Adapter for funder-graph (open IRS Form 990 / 990-PF grant data).

Reads the published Parquet files with DuckDB. The dataset version is pinned
so a run can be repeated with the same input.

Dataset: https://funders.opengrants.io  (Apache-2.0; source data is US federal work)
"""
from __future__ import annotations

from datetime import datetime, timezone
from typing import Iterable, Sequence

from pipeline.normalize import normalize_ein
from pipeline.sources.base import GrantRecord, SourceRef

DATASET_VERSION = "2026.09.0"
BASE_URL = f"https://data.opengrants.io/funder-graph/{DATASET_VERSION}"
FILING_YEARS = range(2019, 2027)

# Tiers A (EIN reported by the filer) and B (exact name and place) are treated
# as confirmed. C and D are name-similarity matches and stay as leads.
CONFIRMED_TIERS = ("A", "B")

_COLUMNS = """
    funder_ein, funder_name, funder_form_type, recipient_ein_resolved,
    recipient_name_raw, recipient_state, tax_year, amount_usd, grant_purpose,
    match_confidence, match_tier, object_id
"""


def parquet_urls(base_url: str = BASE_URL, years: Iterable[int] = FILING_YEARS) -> list[str]:
    return [f"{base_url}/grants/filing_year={y}/part-0000.parquet" for y in years]


def grants_to_peers(
    con,
    recipient_eins: Sequence[str],
    since_tax_year: int,
    files: Sequence[str] | None = None,
) -> list[dict]:
    """Return paid grants made to any of the given recipients.

    `con` is a DuckDB connection. `files` defaults to the pinned remote
    Parquet files; tests pass a local file with the same columns.
    """
    eins = [normalize_ein(e) for e in recipient_eins]
    if not eins or any(e is None for e in eins):
        raise ValueError("every recipient needs a valid EIN")
    sources = list(files) if files is not None else parquet_urls()
    placeholders = ", ".join("?" for _ in eins)
    query = f"""
        SELECT {_COLUMNS}
        FROM read_parquet(?, hive_partitioning = 1, union_by_name = true)
        WHERE recipient_ein_resolved IN ({placeholders})
          AND amount_type = 'paid'
          AND tax_year >= ?
    """
    cursor = con.execute(query, [sources, *eins, since_tax_year])
    names = [d[0] for d in cursor.description]
    return [dict(zip(names, row)) for row in cursor.fetchall()]


def to_records(rows: Iterable[dict], retrieved_at: str | None = None) -> list[GrantRecord]:
    """Convert raw rows into the common GrantRecord shape."""
    stamp = retrieved_at or datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    source = SourceRef("funder_graph", BASE_URL, stamp, DATASET_VERSION)
    records = []
    for row in rows:
        records.append(GrantRecord(
            funder_ein=normalize_ein(row["funder_ein"]),
            funder_name=row.get("funder_name"),
            recipient_ein=normalize_ein(row.get("recipient_ein_resolved")),
            recipient_name=row["recipient_name_raw"],
            recipient_state=row.get("recipient_state"),
            tax_year=int(row["tax_year"]),
            amount_usd=int(row["amount_usd"] or 0),
            purpose=row.get("grant_purpose"),
            match_confidence=row.get("match_confidence"),
            filing_object_id=str(row["object_id"]) if row.get("object_id") else None,
            source=source,
        ))
    return records


def is_confirmed(row: dict) -> bool:
    return row.get("match_tier") in CONFIRMED_TIERS


def is_private_foundation(row: dict) -> bool:
    """True for Form 990-PF filers. Form 990 filers that make grants are mostly
    donor-advised fund sponsors, community foundations and giving platforms."""
    form = (row.get("funder_form_type") or "").upper()
    return "PF" in form
