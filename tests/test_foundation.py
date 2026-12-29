import sqlite3
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from db.init_db import init_db  # noqa: E402
from pipeline.normalize import is_merge_candidate, name_key, normalize_ein  # noqa: E402


@pytest.fixture()
def conn(tmp_path):
    connection = init_db(tmp_path / "test.db")
    yield connection
    connection.close()


def test_schema_applies_twice_without_error(tmp_path):
    init_db(tmp_path / "a.db").close()
    init_db(tmp_path / "a.db").close()


def test_donor_totals_are_computed_from_gifts(conn):
    conn.execute("INSERT INTO donor (id, name, stage) VALUES (1, 'Demo Donor', 'stewarding')")
    conn.execute("INSERT INTO donor (id, name, stage) VALUES (2, 'No Gifts Yet', 'identified')")
    conn.execute("INSERT INTO campaign (id, name, starts_on, ends_on, goal_usd) "
                 "VALUES (1, 'Spring', '2026-03-01', '2026-05-31', 1000)")
    conn.executemany(
        "INSERT INTO gift (donor_id, campaign_id, received_on, amount_usd) VALUES (?, ?, ?, ?)",
        [(1, 1, '2026-03-10', 300), (1, 1, '2026-04-02', 200), (1, None, '2025-12-01', 50)],
    )
    rows = {r[0]: r[1:] for r in conn.execute(
        "SELECT donor_id, lifetime_usd, gift_count, last_gift_on FROM donor_totals")}
    assert rows[1] == (550, 3, '2026-04-02')
    assert rows[2] == (0, 0, None)

    assert conn.execute(
        "SELECT campaign_usd FROM donor_campaign_totals WHERE donor_id = 1").fetchone()[0] == 500
    assert conn.execute(
        "SELECT raised_usd, pct_of_goal FROM campaign_progress").fetchone() == (500, 50.0)


def test_overlap_counts_only_confirmed_grants_to_peers(conn):
    conn.execute("INSERT INTO source (id, kind, url, retrieved_at) "
                 "VALUES (1, 'manual', 'test://fixture', '2026-12-29T00:00:00Z')")
    conn.execute("INSERT INTO topic (id, slug, name, keywords) VALUES (1, 't', 'T', '[]')")
    orgs = [(1, 'Funder', 'FUNDER', 'foundation'), (2, 'Peer A', 'PEER A', 'charity'),
            (3, 'Peer B', 'PEER B', 'charity'), (4, 'Not A Peer', 'NOT A PEER', 'charity')]
    conn.executemany("INSERT INTO org (id, name, name_key, kind) VALUES (?, ?, ?, ?)", orgs)
    conn.executemany("INSERT INTO topic_peer (topic_id, org_id) VALUES (1, ?)", [(2,), (3,)])
    grants = [(1, 2, 2023, 1000, 1), (1, 3, 2023, 500, 1),
              (1, 3, 2024, 700, 0),      # unconfirmed match: ignored
              (1, 4, 2023, 9000, 1)]     # recipient is not a peer: ignored
    conn.executemany(
        "INSERT INTO grant_record (funder_org_id, recipient_org_id, tax_year, amount_usd, "
        "confirmed, source_id) VALUES (?, ?, ?, ?, ?, 1)", grants)
    assert conn.execute(
        "SELECT peers_funded, amount_usd FROM funder_overlap").fetchone() == (2, 1500)


def test_rows_without_a_source_are_rejected(conn):
    conn.execute("INSERT INTO org (id, name, name_key, kind) VALUES (1, 'A', 'A', 'foundation')")
    conn.execute("INSERT INTO org (id, name, name_key, kind) VALUES (2, 'B', 'B', 'charity')")
    with pytest.raises(sqlite3.IntegrityError):
        conn.execute("INSERT INTO grant_record (funder_org_id, recipient_org_id, tax_year, "
                     "amount_usd) VALUES (1, 2, 2023, 100)")


def test_normalize_ein():
    assert normalize_ein("94-2278431") == "942278431"
    assert normalize_ein(12345678) == "012345678"
    assert normalize_ein("") is None
    assert normalize_ein("1234567890") is None


def test_name_key_drops_legal_forms_but_keeps_identity_words():
    assert name_key("The Example Foundation, Inc.") == "EXAMPLE FOUNDATION"
    assert name_key("Smith & Jones Co.") == "SMITH AND JONES"
    assert name_key("Smith Foundation") != name_key("Smith Trust")


def test_merge_candidate_needs_same_state():
    assert is_merge_candidate("Example Family Foundation", "NY",
                              "Example Family Foundation Inc", "NY")
    assert not is_merge_candidate("Example Family Foundation", "NY",
                                  "Example Family Foundation", "CA")
    assert not is_merge_candidate("Example Family Foundation", None,
                                  "Example Family Foundation", "NY")
