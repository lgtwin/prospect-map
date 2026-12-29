"""Collect every paid grant made to the peer organisations of one topic.

Writes data/out/grants_<topic>.csv and data/out/summary_<topic>.json.
Run:  python -m pipeline.collect school-meals
"""
from __future__ import annotations

import csv
import json
import sys
from collections import Counter, defaultdict
from datetime import datetime, timezone
from pathlib import Path

import duckdb

from pipeline.sources import funder_graph as fg

ROOT = Path(__file__).resolve().parents[1]
SINCE_TAX_YEAR = 2018

FIELDS = ["funder_ein", "funder_name", "funder_form_type", "recipient_ein_resolved",
          "recipient_name_raw", "recipient_state", "tax_year", "amount_usd",
          "grant_purpose", "match_confidence", "match_tier", "object_id"]


def load_topic(slug: str) -> tuple[dict, dict]:
    config = json.loads((ROOT / "config" / "peers.json").read_text())
    topic = next(t for t in config["topics"] if t["slug"] == slug)
    return topic, config["existing_supporter_reference"]


def summarise(rows: list[dict], topic: dict, reference: dict) -> dict:
    names = {p["ein"]: p["name"] for p in topic["peers"]}
    names[reference["ein"]] = reference["name"]
    per_recipient = defaultdict(lambda: {"grants": 0, "paid_usd": 0, "funders": set()})
    for r in rows:
        s = per_recipient[r["recipient_ein_resolved"]]
        s["grants"] += 1
        s["paid_usd"] += int(r["amount_usd"] or 0)
        s["funders"].add(r["funder_ein"])
    return {
        "topic": topic["slug"],
        "dataset_version": fg.DATASET_VERSION,
        "collected_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "since_tax_year": SINCE_TAX_YEAR,
        "rows": len(rows),
        "by_match_tier": dict(Counter(r["match_tier"] for r in rows)),
        "by_funder_form_type": dict(Counter(r["funder_form_type"] for r in rows)),
        "by_tax_year": dict(sorted(Counter(int(r["tax_year"]) for r in rows).items())),
        "recipients": [
            {"ein": ein, "name": names.get(ein, ""), "grants": s["grants"],
             "paid_usd": s["paid_usd"], "funders": len(s["funders"])}
            for ein, s in sorted(per_recipient.items())
        ],
    }


def main(slug: str) -> None:
    topic, reference = load_topic(slug)
    eins = [p["ein"] for p in topic["peers"]] + [reference["ein"]]
    con = duckdb.connect()
    con.execute("INSTALL httpfs")
    con.execute("LOAD httpfs")
    rows = fg.grants_to_peers(con, eins, SINCE_TAX_YEAR)
    rows.sort(key=lambda r: (r["funder_ein"], r["recipient_ein_resolved"], r["tax_year"], str(r["object_id"])))

    out = ROOT / "data" / "out"
    out.mkdir(parents=True, exist_ok=True)
    with (out / f"grants_{slug}.csv").open("w", newline="", encoding="utf-8") as fh:
        writer = csv.DictWriter(fh, fieldnames=FIELDS)
        writer.writeheader()
        writer.writerows({k: r.get(k) for k in FIELDS} for r in rows)
    summary = summarise(rows, topic, reference)
    (out / f"summary_{slug}.json").write_text(json.dumps(summary, indent=2) + "\n")
    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else "school-meals")
