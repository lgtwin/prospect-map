"""Broad co-funding analysis over the whole dataset.

Instead of hand-picking peer organisations, let the data choose them: for a
target organisation, find the recipients whose funders most often also fund the
target, then rank other foundations by how many of those recipients they fund.

Time split: peers and scores use grants up to CUTOFF only. The outcome is a
foundation's first confirmed grant to the target after CUTOFF.

Run:  python -m pipeline.broad            (needs network access to the dataset)
"""
from __future__ import annotations

import csv
import json
import math
from pathlib import Path

import duckdb

from pipeline.sources import funder_graph as fg

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "data" / "out"
CUTOFF = 2021
MIN_FUNDERS, MIN_SHARED, SMOOTH = 20, 3, 20
FOCUS_MAX = 50
MAJOR_USD = 25000
KS = (20, 50, 100, 500)
PEER_COUNTS = (20, 50, 100)


def load(con, files=None) -> None:
    sources = list(files) if files is not None else fg.parquet_urls()
    con.execute("""
        CREATE TABLE g AS
        SELECT funder_ein f, recipient_ein_resolved r, tax_year y, amount_usd usd,
               funder_name, recipient_bmf_name rname, recipient_ntee_code ntee
        FROM read_parquet(?, hive_partitioning = 0, union_by_name = true)
        WHERE amount_type = 'paid' AND match_tier IN ('A','B')
          AND upper(funder_form_type) LIKE '%PF%'
          AND recipient_ein_resolved IS NOT NULL AND amount_usd > 0
    """, [sources])
    con.execute("CREATE TABLE names AS SELECT f, any_value(funder_name) name FROM g GROUP BY f")
    con.execute("CREATE TABLE rinfo AS SELECT r, any_value(rname) name, any_value(ntee) ntee FROM g GROUP BY r")


def pairs(con, table: str, upto: int | None) -> None:
    where = f"WHERE y <= {int(upto)}" if upto else ""
    con.execute(f"CREATE OR REPLACE TABLE {table} AS SELECT f, r, sum(usd) usd FROM g {where} GROUP BY f, r")
    con.execute(f"CREATE OR REPLACE TABLE {table}_f AS SELECT f, count(*) breadth, sum(usd) total FROM {table} GROUP BY f")


def data_peers(con, table: str, target: str, limit: int):
    """Recipients whose funders most often also fund the target."""
    return con.execute(f"""
        WITH tf AS (SELECT f FROM {table} WHERE r = ?),
        s AS (SELECT p.r, count(*) n, count(tf.f) a
              FROM {table} p LEFT JOIN tf ON p.f = tf.f
              WHERE p.r <> ? GROUP BY p.r HAVING count(*) >= {MIN_FUNDERS} AND count(tf.f) >= {MIN_SHARED})
        SELECT r, n, a, a * 1.0 / (n + {SMOOTH}) rate FROM s ORDER BY rate DESC, a DESC, r LIMIT {int(limit)}
    """, [target, target]).fetchall()


def rank_candidates(con, table: str, target: str, peers: list[str], hand: list[str]):
    """Foundations that do not fund the target in `table`, with ranking features."""
    con.execute("CREATE OR REPLACE TEMP TABLE dp AS SELECT unnest(?) r", [peers])
    con.execute("CREATE OR REPLACE TEMP TABLE hp AS SELECT unnest(?) r", [hand or ["-"]])
    return con.execute(f"""
        WITH tf AS (SELECT f FROM {table} WHERE r = ?)
        SELECT s.f, s.breadth, s.total,
               (SELECT count(*) FROM {table} p JOIN dp USING (r) WHERE p.f = s.f) dc,
               (SELECT count(*) FROM {table} p JOIN hp USING (r) WHERE p.f = s.f) hc
        FROM {table}_f s WHERE s.f NOT IN (SELECT f FROM tf)
    """, [target]).fetchall()


def hits(rows, key, positives: set[str]) -> dict:
    ranked = sorted(rows, key=key)
    return {f"top{k}": sum(r[0] in positives for r in ranked[:k]) for k in KS}


def focused(con, source: str, table: str) -> None:
    """Same pairs, keeping only foundations that fund 2 to FOCUS_MAX recipients.
    Very broad funders (mostly employee-matching programmes) fund almost
    everything, so they dominate any overlap measure."""
    con.execute(f"""CREATE OR REPLACE TABLE {table} AS SELECT p.* FROM {source} p
                    JOIN {source}_f s USING (f) WHERE s.breadth BETWEEN 2 AND {FOCUS_MAX}""")
    con.execute(f"CREATE OR REPLACE TABLE {table}_f AS SELECT f, count(*) breadth, sum(usd) total FROM {table} GROUP BY f")


def evaluate(con, target: str, hand: list[str], table: str = "tr", min_usd: int = 0) -> dict:
    train_funders = {r[0] for r in con.execute(f"SELECT f FROM {table} WHERE r = ?", [target]).fetchall()}
    first = con.execute("SELECT f, min(y), sum(usd) FILTER (WHERE y > ?) FROM g WHERE r = ? GROUP BY f",
                        [CUTOFF, target]).fetchall()
    positives = {f for f, y, usd in first if y > CUTOFF and (usd or 0) >= min_usd}
    result = {"train_funders": len(train_funders)}
    for count in PEER_COUNTS:
        peers = [p[0] for p in data_peers(con, table, target, count)]
        rows = rank_candidates(con, table, target, peers, hand)
        active = {r[0] for r in rows}
        pos = positives & active
        result.update({"candidates": len(rows), "new_funders_after_cutoff": len(pos),
                       "expected_random": {f"top{k}": round(k * len(pos) / len(rows), 2) for k in KS}})
        result[f"data_peers_{count}"] = hits(rows, lambda r: (-r[3], -r[2], r[0]), pos)
        if count == PEER_COUNTS[0]:
            result["hand_picked_peers"] = hits(rows, lambda r: (-r[4], -r[2], r[0]), pos)
            result["breadth_only"] = hits(rows, lambda r: (-r[1], r[0]), pos)
            result["giving_only"] = hits(rows, lambda r: (-r[2], r[0]), pos)
    return result


def main() -> None:
    cfg = json.loads((ROOT / "config" / "peers.json").read_text())
    ref = cfg["existing_supporter_reference"]
    hand = {p["ein"]: p["name"] for p in cfg["topics"][0]["peers"]}
    targets = {ref["ein"]: ref["name"], **hand}

    con = duckdb.connect()
    con.execute("INSTALL httpfs"); con.execute("LOAD httpfs")
    load(con)
    pairs(con, "tr", CUTOFF)
    pairs(con, "al", None)
    focused(con, "tr", "trf")
    focused(con, "al", "alf")
    size = con.execute("SELECT (SELECT count(*) FROM g), (SELECT count(*) FROM al), "
                       "(SELECT count(*) FROM al_f), (SELECT count(DISTINCT r) FROM al)").fetchone()

    report = {"dataset_version": fg.DATASET_VERSION, "cutoff_tax_year": CUTOFF,
              "confirmed_private_foundation_grants": size[0], "funder_recipient_pairs": size[1],
              "foundations": size[2], "recipients": size[3],
              "rules": {"min_funders": MIN_FUNDERS, "min_shared_funders": MIN_SHARED, "smoothing": SMOOTH},
              "time_split": {}, "time_split_focused": {}, "time_split_focused_major": {}}
    report["rules"].update({"focused_max_recipients": FOCUS_MAX, "major_usd_after_cutoff": MAJOR_USD})
    for ein, name in targets.items():
        others = [e for e in targets if e != ein]
        report["time_split"][name] = evaluate(con, ein, others)
        report["time_split_focused"][name] = evaluate(con, ein, others, "trf")
        report["time_split_focused_major"][name] = evaluate(con, ein, others, "trf", MAJOR_USD)

    # Data-chosen peers and sector view for the reference organisation, all years.
    peers = data_peers(con, "al", ref["ein"], 100)
    info = dict((r, (n, t)) for r, n, t in con.execute("SELECT r, name, ntee FROM rinfo").fetchall())
    n_all, w_all = size[2], con.execute("SELECT count(*) FROM al WHERE r = ?", [ref["ein"]]).fetchone()[0]
    base = w_all / n_all
    OUT.mkdir(parents=True, exist_ok=True)
    with (OUT / "data_peers_wfp_usa.csv").open("w", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh)
        w.writerow(["recipient_ein", "name", "ntee", "funders", "shared_with_target", "share", "lift", "hand_picked"])
        for r, n, a, _ in peers:
            w.writerow([r, info[r][0], info[r][1], n, a, round(a / n, 4), round(a / n / base, 1), r in hand])
    sectors = con.execute("""
        WITH tf AS (SELECT f FROM al WHERE r = ?),
        fs AS (SELECT DISTINCT p.f, coalesce(left(i.ntee, 1), '?') sector FROM al p JOIN rinfo i USING (r) WHERE p.r <> ?)
        SELECT sector, count(*) n, count(tf.f) a FROM fs LEFT JOIN tf ON fs.f = tf.f GROUP BY sector ORDER BY sector
    """, [ref["ein"], ref["ein"]]).fetchall()
    report["reference"] = {"name": ref["name"], "foundations_funding_it": w_all, "base_rate": round(base, 5),
                           "sectors": [{"ntee_major": s, "foundations": n, "also_fund_reference": a,
                                        "rate": round(a / n, 5), "lift": round(a / n / base, 2)} for s, n, a in sectors]}

    fpeers = data_peers(con, "alf", ref["ein"], 100)
    fn = con.execute("SELECT count(*) FROM alf_f").fetchone()[0]
    fw = con.execute("SELECT count(*) FROM alf WHERE r = ?", [ref["ein"]]).fetchone()[0]
    report["reference"].update({"focused_foundations": fn, "focused_foundations_funding_it": fw})
    with (OUT / "data_peers_wfp_usa_focused.csv").open("w", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh)
        w.writerow(["recipient_ein", "name", "ntee", "funders", "shared_with_target", "share", "lift", "hand_picked"])
        for r, n, a, _ in fpeers:
            w.writerow([r, info[r][0], info[r][1], n, a, round(a / n, 4), round(a / n / (fw / fn), 1), r in hand])
    top = [p[0] for p in fpeers[:50]]
    rows = rank_candidates(con, "alf", ref["ein"], top, list(hand))
    names = dict(con.execute("SELECT f, name FROM names").fetchall())
    rows.sort(key=lambda r: (-r[3], -r[2], r[0]))
    with (OUT / "prospects_data_peers.csv").open("w", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh)
        w.writerow(["rank", "funder_ein", "funder_name", "data_peers_funded", "hand_picked_peers_funded",
                    "recipients_funded", "total_usd"])
        for i, r in enumerate(rows[:500], 1):
            w.writerow([i, r[0], names.get(r[0], ""), r[3], r[4], r[1], int(r[2])])
    with (OUT / "wfp_usa_foundation_funders.csv").open("w", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh)
        w.writerow(["funder_ein", "funder_name", "first_tax_year", "last_tax_year", "total_usd"])
        for row in con.execute("SELECT f, min(y), max(y), sum(usd) FROM g WHERE r = ? GROUP BY f ORDER BY 4 DESC",
                               [ref["ein"]]).fetchall():
            w.writerow([row[0], names.get(row[0], ""), row[1], row[2], int(row[3])])
    (OUT / "broad_report.json").write_text(json.dumps(report, indent=2) + "\n")
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
