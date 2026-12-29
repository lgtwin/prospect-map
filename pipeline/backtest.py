"""Backtest the ranking: hide recent years, rank on the rest, see who gave.

Rank funders with grants up to CUTOFF, then check which of them made a confirmed
grant to a focus peer in the following years. The ranking is compared with the
base rate (what a random pick would hit) and with simpler rankings.

Two tests:
  all funders   includes funders that already gave to a focus peer (easier)
  new only      funders with no focus-peer grant up to the cutoff (harder, and
                closer to real prospecting)

Run:  python -m pipeline.backtest school-meals
"""
from __future__ import annotations

import itertools
import json
import random
import sys
from pathlib import Path

from pipeline.score import ROOT, load_config, load_grants, score_funders, scoreable

CUTOFF = 2023
OUTCOME_YEARS = (2024, 2025)
KS = (20, 50, 100)


def outcome_funders(rows, cfg) -> set[str]:
    return {r["funder_ein"] for r in rows
            if r["tax_year"] in OUTCOME_YEARS and scoreable(r, cfg)
            and r["recipient_ein_resolved"] in cfg["focus"]}


def hit_rates(ranked: list[dict], hits: set[str]) -> dict:
    return {f"top{k}": round(sum(s["funder_ein"] in hits for s in ranked[:k]) / k, 3)
            for k in KS if len(ranked) >= k}


def random_band(pool: list[dict], hits: set[str], k: int = 20, draws: int = 2000) -> dict:
    rng = random.Random(7)
    rates = sorted(sum(s["funder_ein"] in hits for s in rng.sample(pool, k)) / k
                   for _ in range(draws))
    return {"mean": round(sum(rates) / draws, 3),
            "p95": round(rates[int(draws * 0.95)], 3), "max": round(rates[-1], 3)}


def evaluate(pool: list[dict], hits: set[str]) -> dict:
    base = sum(s["funder_ein"] in hits for s in pool) / len(pool)
    by = lambda key: sorted(pool, key=lambda s: (-s[key], s["funder_ein"]))
    return {
        "funders": len(pool),
        "base_rate": round(base, 3),
        "random_top20": random_band(pool, hits),
        "combined_score": hit_rates(pool, hits),
        "peers_funded_count": hit_rates(sorted(pool, key=lambda s: (-s["peers_funded"], -s["recent_usd"], s["funder_ein"])), hits),
        "giving_only": hit_rates(by("giving"), hits),
        "relevance_only": hit_rates(by("relevance"), hits),
        "overlap_only": hit_rates(by("overlap"), hits),
    }


def held_out(rows, cfg, names: dict) -> list[dict]:
    """Treat one organisation as "us": hide every grant to it, rank funders on
    the remaining peers, then see whether the top of the list funds it."""
    as_of = max(r["tax_year"] for r in rows)
    results = []
    for target in sorted(cfg["peers"] | {cfg["reference"]}):
        sub = dict(cfg, peers=cfg["peers"] - {target}, focus=cfg["focus"] - {target},
                   reference="")
        visible = [r for r in rows if r["recipient_ein_resolved"] != target]
        ranked = score_funders(visible, sub, as_of, order="weighted")
        hits = {r["funder_ein"] for r in rows
                if r["recipient_ein_resolved"] == target and scoreable(r, cfg)}
        if not ranked:
            continue
        base = sum(s["funder_ein"] in hits for s in ranked) / len(ranked)
        by_count = sorted(ranked, key=lambda s: (-s["peers_funded"], -s["recent_usd"], s["funder_ein"]))
        by_giving = sorted(ranked, key=lambda s: (-s["recent_usd"], s["funder_ein"]))
        rate_by_count = {}
        for label, test in (("1", lambda n: n == 1), ("2", lambda n: n == 2),
                            ("3", lambda n: n == 3), ("4+", lambda n: n >= 4)):
            group = [s for s in ranked if test(s["peers_funded"])]
            if group:
                rate_by_count[label] = {"funders": len(group), "rate": round(
                    sum(s["funder_ein"] in hits for s in group) / len(group), 3)}
        results.append({"target": names.get(target, target), "funders_ranked": len(ranked),
                        "target_funders_in_pool": sum(s["funder_ein"] in hits for s in ranked),
                        "base_rate": round(base, 3),
                        "random_top20_p95": random_band(ranked, hits)["p95"],
                        "combined_score": hit_rates(ranked, hits),
                        "peers_funded_count": hit_rates(by_count, hits),
                        "giving_only": hit_rates(by_giving, hits),
                        "rate_by_peers_funded": rate_by_count})
    return results


def sensitivity(rows, cfg, hits, new_only: bool) -> list[dict]:
    base_top = None
    results = []
    steps = [0.0, 0.2, 0.3, 0.4, 0.5, 0.6, 0.8, 1.0]
    for g, r in itertools.product(steps, steps):
        o = round(1 - g - r, 2)
        if o < 0:
            continue
        scored = score_funders(rows, cfg, CUTOFF, {"giving": g, "relevance": r, "overlap": o}, order="weighted")
        if new_only:
            scored = [s for s in scored if not s["funds_focus_peer"]]
        top = {s["funder_ein"] for s in scored[:20]}
        results.append({"giving": g, "relevance": r, "overlap": o,
                        "top20": hit_rates(scored, hits).get("top20"), "_top": top})
    chosen = cfg["weights"]
    for x in results:
        if (x["giving"], x["relevance"], x["overlap"]) == (chosen["giving"], chosen["relevance"], chosen["overlap"]):
            base_top = x["_top"]
    for x in results:
        top = x.pop("_top")
        x["same_as_chosen_top20"] = len(top & base_top) if base_top else None
    return results


def main(slug: str) -> None:
    cfg = load_config(slug)
    rows = load_grants(slug)
    peers_file = json.loads((ROOT / "config" / "peers.json").read_text())
    names = {p["ein"]: p["name"] for t in peers_file["topics"] for p in t["peers"]}
    names[cfg["reference"]] = peers_file["existing_supporter_reference"]["name"]
    hits = outcome_funders(rows, cfg)
    ranked = score_funders(rows, cfg, CUTOFF, order="weighted")
    new_only = [s for s in ranked if not s["funds_focus_peer"]]
    sens_all = sensitivity(rows, cfg, hits, new_only=False)
    sens_new = sensitivity(rows, cfg, hits, new_only=True)
    spread = lambda xs: {"min": min(x["top20"] for x in xs), "max": max(x["top20"] for x in xs)}
    report = {
        "topic": slug, "cutoff_tax_year": CUTOFF, "outcome_tax_years": list(OUTCOME_YEARS),
        "outcome": "confirmed grant to a focus peer in the outcome years",
        "all_funders": evaluate(ranked, hits),
        "new_only": evaluate(new_only, hits),
        "held_out": held_out(rows, cfg, names),
        "sensitivity_of_first_hypothesis": {"weight_sets": len(sens_all),
                        "all_funders_top20_range": spread(sens_all),
                        "new_only_top20_range": spread(sens_new),
                        "all_funders": sens_all, "new_only": sens_new},
    }
    path = ROOT / "data" / "out" / f"backtest_{slug}.json"
    path.write_text(json.dumps(report, indent=2) + "\n")
    brief = {k: v for k, v in report.items() if k != "sensitivity_of_first_hypothesis"}
    brief["sensitivity_of_first_hypothesis"] = {k: v for k, v in report["sensitivity_of_first_hypothesis"].items() if k.endswith("range") or k == "weight_sets"}
    print(json.dumps(brief, indent=2))


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else "school-meals")
