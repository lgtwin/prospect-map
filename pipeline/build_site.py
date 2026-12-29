"""Build site/data.json for the static pages.

Run:  python -m pipeline.build_site school-meals
"""
from __future__ import annotations

import json
import sys
from collections import defaultdict

from pipeline.score import ROOT, TIER_RANK, load_config, load_grants, score_funders, scoreable
from pipeline.sources.funder_graph import DATASET_VERSION


def main(slug: str) -> None:
    cfg = load_config(slug)
    rows = load_grants(slug)
    as_of = max(r["tax_year"] for r in rows)
    ranked = score_funders(rows, cfg, as_of)
    peers_file = json.loads((ROOT / "config" / "peers.json").read_text())
    topic = next(t for t in peers_file["topics"] if t["slug"] == slug)
    reference = peers_file["existing_supporter_reference"]
    orgs = [{"ein": p["ein"], "name": p["name"], "focus": bool(p.get("focus")), "reference": False}
            for p in topic["peers"]]
    orgs.append({"ein": reference["ein"], "name": reference["name"], "focus": False, "reference": True})

    grants = defaultdict(list)
    leads = defaultdict(int)
    for r in rows:
        if "PF" not in (r["funder_form_type"] or "").upper():
            continue
        if scoreable(r, cfg):
            grants[r["funder_ein"]].append([r["recipient_ein_resolved"], r["tax_year"], r["amount_usd"],
                                            (r.get("grant_purpose") or "")[:140], r["match_tier"],
                                            str(r.get("object_id") or "")])
        elif TIER_RANK.get(r["match_tier"], 9) > TIER_RANK[cfg["min_match_tier"]]:
            leads[r["funder_ein"]] += 1

    funders = []
    for s in ranked:
        g = sorted(grants[s["funder_ein"]], key=lambda x: (-x[1], -x[2]))
        funders.append({
            "ein": s["funder_ein"], "name": s["funder_name"], "rank": s["rank"],
            "peers": s["peers_funded"], "recent": s["recent_usd"], "total": s["total_usd"],
            "relevance": s["relevance"], "pattern": s["pattern"],
            "existing": s["existing_supporter"], "active": s["last_tax_year"] >= as_of - 3,
            "last": s["last_tax_year"], "leads": leads[s["funder_ein"]], "grants": g,
        })
    backtest = json.loads((ROOT / "data" / "out" / f"backtest_{slug}.json").read_text())
    ref_row = next(x for x in backtest["held_out"] if x["target"] == reference["name"])
    data = {
        "topic": topic["name"], "dataset_version": DATASET_VERSION, "as_of_tax_year": as_of,
        "window_start": as_of - cfg["giving_window_tax_years"] + 1,
        "orgs": orgs, "funders": funders,
        "validation": {"rate_by_peers_funded": ref_row["rate_by_peers_funded"],
                       "base_rate": ref_row["base_rate"],
                       "top20": ref_row["peers_funded_count"]["top20"]},
    }
    out = ROOT / "site" / "data.json"
    out.write_text(json.dumps(data, separators=(",", ":")))
    print(f"{len(funders)} funders -> {out.relative_to(ROOT)} ({out.stat().st_size // 1024} KB)")


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else "school-meals")
