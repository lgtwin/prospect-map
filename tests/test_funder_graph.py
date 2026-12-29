import sys
from pathlib import Path

import duckdb
import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from pipeline.sources import funder_graph as fg  # noqa: E402

PEER = "331215331"


@pytest.fixture()
def fixture_file(tmp_path):
    """A small Parquet file with the same columns the adapter reads."""
    con = duckdb.connect()
    con.execute("""
        CREATE TABLE g AS SELECT * FROM (VALUES
          ('111111111','Alpha Family Foundation','990PF','331215331','MARYS MEALS USA INC','NJ',2023,50000,'school feeding',1.0,'A','obj1','paid',2024),
          ('222222222','Big Gift Fund','990','331215331','MARYS MEALS USA','NJ',2023,900000,'general',1.0,'A','obj2','paid',2024),
          ('111111111','Alpha Family Foundation','990PF','331215331','MARYS MEALS USA INC','NJ',2024,60000,'school feeding',0.92,'D','obj3','paid',2025),
          ('111111111','Alpha Family Foundation','990PF','331215331','MARYS MEALS USA INC','NJ',2024,70000,'future',1.0,'A','obj4','approved_future',2025),
          ('333333333','Other Foundation','990PF','999999999','SOMEONE ELSE','CA',2023,10000,'x',1.0,'A','obj5','paid',2024),
          ('111111111','Alpha Family Foundation','990PF','331215331','MARYS MEALS USA INC','NJ',2018,5000,'old',1.0,'A','obj6','paid',2019)
        ) AS t(funder_ein, funder_name, funder_form_type, recipient_ein_resolved,
               recipient_name_raw, recipient_state, tax_year, amount_usd, grant_purpose,
               match_confidence, match_tier, object_id, amount_type, filing_year)
    """)
    path = tmp_path / "grants.parquet"
    con.execute(f"COPY g TO '{path}' (FORMAT PARQUET)")
    con.close()
    return str(path)


def test_only_paid_grants_to_listed_peers_since_year(fixture_file):
    con = duckdb.connect()
    rows = fg.grants_to_peers(con, [PEER], since_tax_year=2020, files=[fixture_file])
    assert sorted(r["object_id"] for r in rows) == ["obj1", "obj2", "obj3"]


def test_confirmed_and_private_foundation_flags(fixture_file):
    con = duckdb.connect()
    rows = {r["object_id"]: r for r in
            fg.grants_to_peers(con, [PEER], since_tax_year=2020, files=[fixture_file])}
    assert fg.is_confirmed(rows["obj1"]) and not fg.is_confirmed(rows["obj3"])
    assert fg.is_private_foundation(rows["obj1"])
    assert not fg.is_private_foundation(rows["obj2"])   # Form 990 filer: intermediary


def test_records_carry_source_and_version(fixture_file):
    con = duckdb.connect()
    rows = fg.grants_to_peers(con, [PEER], since_tax_year=2020, files=[fixture_file])
    records = fg.to_records(rows, retrieved_at="2026-12-29T00:00:00Z")
    assert all(r.source.version == fg.DATASET_VERSION for r in records)
    assert {r.funder_ein for r in records} == {"111111111", "222222222"}
    assert all(r.recipient_ein == PEER for r in records)


def test_invalid_ein_is_refused():
    with pytest.raises(ValueError):
        fg.grants_to_peers(duckdb.connect(), ["not-an-ein-123456789012"], 2020, files=["x"])


def test_remote_urls_are_pinned_to_one_version():
    urls = fg.parquet_urls()
    assert len(urls) == 8 and all(fg.DATASET_VERSION in u for u in urls)
