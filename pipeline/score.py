"""Rank private foundations as prospects for one topic.

Ranking: how many peer organisations the funder supports, then how much it paid
to them in the recent window. The held-out test in pipeline/backtest.py is the
reason for this order (see docs/VALIDATION.md).

Kept beside each funder as evidence, not as rank:
  giving     recent giving to peers, scaled 0-1
  relevance  share of its peer giving that went to focus peers or named the topic
  pattern    "major" (a large total to at least one peer), "broad_small"
             (several peers, small totals: typical of employee-matching
             programmes) or "mid"
weighted_score is the first hypothesis (0.5 giving, 0.3 relevance, 0.2 overlap).
It is still computed so the backtest can show how it compares.
Only confirmed grants (match tier A or B) from Form 990-PF filers are used.

Run:  python -m pipeline.score school-meals
"""
from __future__ import annotations

import csv
import json
import math
import sys
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TIER_RANK = {"A": 0, "B": 1, "C": 2, "D": 3, "U": 4}


def load_config(slug: str) -> dict:
    peers = json.loads((ROOT / "config" / "peers.json").read_text())
    scoring = json.loads((ROOT / "config" / "scoring.json").read_text())
    topic = next(t for t in peers["topics"] if t["slug"] == slug)
    return {
        "peers": {p["ein"] for p in topic["peers"]},
        "focus": {p["ein"] for p in topic["peers"] if p.get("focus")},
        "reference": peers["existing_supporter_reference"]["ein"],
        **scoring,
    }


def load_grants(slug: str) -> list[dict]:
    with (ROOT / "data" / "out" / f"grants_{slug}.csv").open(encoding="utf-8") as fh:
        rows = list(csv.DictReader(fh))
    for r in rows:
        r["tax_year"] = int(r["tax_year"])
        r["amount_usd"] = int(float(r["amount_usd"] or 0))
    return rows


def scoreable(row: dict, cfg: dict) -> bool:
    confirmed = TIER_RANK.get(row["match_tier"], 9) <= TIER_RANK[cfg["min_match_tier"]]
    private = "PF" in (row["funder_form_type"] or "").upper()
    return confirmed and private


def pattern(per_peer: dict, cfg: dict) -> str:
    largest = max(per_peer.values())
    if largest >= cfg["pattern_major_usd_per_peer"]:
        return "major"
    if len(per_peer) >= 2 and largest < cfg["pattern_small_usd_per_peer"]:
        return "broad_small"
    return "mid"


def score_funders(rows: list[dict], cfg: dict, as_of_tax_year: int,
                  weights: dict | None = None, order: str = "overlap") -> list[dict]:
    """Score every funder using only grants with tax_year <= as_of_tax_year."""
    w = weights or cfg["weights"]
    window_start = as_of_tax_year - cfg["giving_window_tax_years"] + 1
    keywords = [k.lower() for k in cfg["relevance_keywords"]]
    funders: dict[str, dict] = {}
    for r in rows:
        if r["tax_year"] > as_of_tax_year or not scoreable(r, cfg):
            continue
        f = funders.setdefault(r["funder_ein"], {
            "funder_ein": r["funder_ein"], "funder_name": r["funder_name"],
            "per_peer": defaultdict(int), "recent_usd": 0, "total_usd": 0,
            "relevant_usd": 0, "reference_usd": 0, "last_tax_year": 0, "grants": 0})
        if r["recipient_ein_resolved"] == cfg["reference"]:
            f["reference_usd"] += r["amount_usd"]
            continue
        if r["recipient_ein_resolved"] not in cfg["peers"]:
            continue
        f["grants"] += 1
        f["per_peer"][r["recipient_ein_resolved"]] += r["amount_usd"]
        f["total_usd"] += r["amount_usd"]
        f["last_tax_year"] = max(f["last_tax_year"], r["tax_year"])
        if r["tax_year"] >= window_start:
            f["recent_usd"] += r["amount_usd"]
        purpose = (r.get("grant_purpose") or "").lower()
        if r["recipient_ein_resolved"] in cfg["focus"] or any(k in purpose for k in keywords):
            f["relevant_usd"] += r["amount_usd"]

    out = []
    cap = math.log10(1 + cfg["giving_full_score_usd"])
    for f in funders.values():
        if f["total_usd"] <= 0:
            continue
        peers_counted = [e for e, usd in f["per_peer"].items()
                         if usd >= cfg["overlap_min_usd_per_peer"]]
        giving = min(1.0, math.log10(1 + f["recent_usd"]) / cap)
        relevance = f["relevant_usd"] / f["total_usd"]
        overlap = min(1.0, len(peers_counted) / cfg["overlap_full_score_at_peers"])
        out.append({
            "funder_ein": f["funder_ein"], "funder_name": f["funder_name"],
            "peers_funded": len(f["per_peer"]), "recent_usd": f["recent_usd"],
            "pattern": pattern(f["per_peer"], cfg),
            "weighted_score": round(w["giving"] * giving + w["relevance"] * relevance + w["overlap"] * overlap, 4),
            "giving": round(giving, 4), "relevance": round(relevance, 4), "overlap": round(overlap, 4),
            "total_usd": f["total_usd"], "relevant_usd": f["relevant_usd"],
            "largest_peer_usd": max(f["per_peer"].values()),
            "peers_counted": len(peers_counted),
            "funds_focus_peer": bool(set(f["per_peer"]) & cfg["focus"]),
            "existing_supporter": f["reference_usd"] > 0,
            "last_tax_year": f["last_tax_year"], "grants": f["grants"],
        })
    if order == "weighted":
        out.sort(key=lambda s: (-s["weighted_score"], -s["recent_usd"], s["funder_ein"]))
    else:
        out.sort(key=lambda s: (-s["peers_funded"], -s["recent_usd"], s["funder_ein"]))
    for i, s in enumerate(out, 1):
        s["rank"] = i
    return out


def main(slug: str) -> None:
    cfg = load_config(slug)
    rows = load_grants(slug)
    as_of = max(r["tax_year"] for r in rows)
    scores = score_funders(rows, cfg, as_of)
    path = ROOT / "data" / "out" / f"scores_{slug}.csv"
    with path.open("w", newline="", encoding="utf-8") as fh:
        writer = csv.DictWriter(fh, fieldnames=list(scores[0]))
        writer.writeheader()
        writer.writerows(scores)
    print(f"{len(scores)} funders scored -> {path.relative_to(ROOT)}")


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else "school-meals")
