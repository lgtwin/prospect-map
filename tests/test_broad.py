import sys
from pathlib import Path

import duckdb

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from pipeline import broad  # noqa: E402


def make(con):
    """T is the target. R1's funders usually also fund T; R2's never do."""
    rows = []
    for i in range(30):
        f = f"A{i:02d}"
        rows.append((f, "R1", 2020, 100))
        if i < 12:
            rows.append((f, "T", 2020, 100))      # train funders of T
        elif i < 18:
            rows.append((f, "T", 2023, 100))      # first grant after the cutoff
    for i in range(30):
        rows.append((f"B{i:02d}", "R2", 2020, 100))
        rows.append((f"B{i:02d}", f"X{i:02d}", 2020, 100))   # B funders are broader
    con.execute("CREATE TABLE g (f VARCHAR, r VARCHAR, y INTEGER, usd BIGINT)")
    con.executemany("INSERT INTO g VALUES (?,?,?,?)", rows)
    broad.pairs(con, "tr", 2021)


def test_data_peers_pick_the_recipient_that_shares_funders():
    con = duckdb.connect(); make(con)
    peers = broad.data_peers(con, "tr", "T", 10)
    assert [p[0] for p in peers] == ["R1"]
    assert peers[0][1:3] == (30, 12)


def test_candidates_exclude_existing_funders_and_future_grants_stay_hidden():
    con = duckdb.connect(); make(con)
    rows = broad.rank_candidates(con, "tr", "T", ["R1"], [])
    ids = {r[0] for r in rows}
    assert len(ids) == 48 and "A00" not in ids and "A12" in ids
    result = broad.evaluate(con, "T", [])
    assert result["new_funders_after_cutoff"] == 6
    assert result["data_peers_20"]["top20"] == 6      # all six are among the 18 R1 funders left
    assert result["breadth_only"]["top20"] == 0
