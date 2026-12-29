import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from pipeline.backtest import hit_rates  # noqa: E402
from pipeline.score import score_funders  # noqa: E402

CFG = {
    "peers": {"P1", "P2", "P3"}, "focus": {"P1"}, "reference": "REF",
    "weights": {"giving": 0.5, "relevance": 0.3, "overlap": 0.2},
    "giving_window_tax_years": 3, "overlap_full_score_at_peers": 4,
    "min_match_tier": "B", "giving_full_score_usd": 1_000_000,
    "overlap_min_usd_per_peer": 5000, "relevance_keywords": ["school meal"],
}


def grant(funder, recipient, year, usd, tier="A", form="990PF", purpose=""):
    return {"funder_ein": funder, "funder_name": funder, "funder_form_type": form,
            "recipient_ein_resolved": recipient, "tax_year": year, "amount_usd": usd,
            "match_tier": tier, "grant_purpose": purpose}


def by_ein(scores):
    return {s["funder_ein"]: s for s in scores}


def test_unconfirmed_and_non_private_grants_are_not_scored():
    rows = [grant("F1", "P1", 2023, 10000),
            grant("F2", "P1", 2023, 10000, tier="C"),
            grant("F3", "P1", 2023, 10000, form="990")]
    assert set(by_ein(score_funders(rows, CFG, 2023))) == {"F1"}


def test_grants_after_the_cutoff_are_invisible():
    rows = [grant("F1", "P1", 2023, 10000), grant("F1", "P2", 2025, 900000)]
    s = by_ein(score_funders(rows, CFG, 2023))["F1"]
    assert s["total_usd"] == 10000 and s["peers_funded"] == 1


def test_parts_and_evidence():
    rows = [grant("F1", "P1", 2023, 60000), grant("F1", "P2", 2023, 40000),
            grant("F1", "P3", 2022, 1000), grant("F1", "REF", 2023, 5000),
            grant("F1", "P2", 2019, 100000, purpose="School meals programme")]
    s = by_ein(score_funders(rows, CFG, 2023))["F1"]
    assert s["recent_usd"] == 101000            # 2021-2023 only
    assert s["total_usd"] == 201000             # grant to REF is not peer giving
    assert s["relevant_usd"] == 160000          # focus peer + keyword
    assert s["peers_funded"] == 3 and s["peers_counted"] == 2   # P3 under the minimum
    assert s["existing_supporter"] is True
    assert 0 <= s["score"] <= 1


def test_hit_rates():
    ranked = [{"funder_ein": str(i)} for i in range(20)]
    assert hit_rates(ranked, {"0", "1", "2", "3", "4"}) == {"top20": 0.25}
