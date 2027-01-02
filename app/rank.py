"""Order contacts for research: visible signals of giving or interest, little on file."""
from __future__ import annotations

import json
from datetime import date
from pathlib import Path

CONFIG = json.loads((Path(__file__).resolve().parents[1] / "config" / "ranking.json").read_text())


def months_between(earlier: str, later: date) -> float:
    d = date.fromisoformat(earlier)
    return (later.year - d.year) * 12 + later.month - d.month + (later.day - d.day) / 31


def is_leader(title: str | None, cfg: dict) -> bool:
    t = (title or "").lower()
    return any(w in t for w in cfg["leader_titles"]) and not any(w in t for w in cfg["not_leader"])


def score(rows: list[dict], as_of: date, cfg: dict) -> tuple[float, list[dict]]:
    """rows: key, starts_on, role, topics. The strongest role counts per event.
    Topics are a hint, not a filter: a gift to another cause still counts, at less weight."""
    best: dict = {}
    for r in rows:
        if not r["starts_on"]:
            continue
        age = months_between(r["starts_on"], as_of)
        if not 0 <= age <= cfg["window_months"]:
            continue
        points = cfg["role_weight"][r["role"]] * 0.5 ** (age / cfg["half_life_months"]) * (1 if r["topics"] else cfg["off_topic_factor"])
        if r["key"] not in best or points > best[r["key"]]["points"]:
            best[r["key"]] = {**r, "points": points}
    return sum(x["points"] for x in best.values()), sorted(best.values(), key=lambda x: x["starts_on"], reverse=True)


def through_org(conn, cfg: dict) -> dict[int, list[dict]]:
    """Programmes of the organisation a contact leads. Exact organisation match only."""
    out: dict[int, list] = {}
    for r in conn.execute("""SELECT c.id contact_id, c.public_title, o.id, o.org_name, o.programme event, o.support, o.reported_on starts_on,
            o.topics, o.evidence_quote, r.title source, r.url FROM org_programme o JOIN contact c ON c.org_key=o.org_key
            JOIN raw_item r ON r.id=o.raw_item_id"""):
        if is_leader(r["public_title"], cfg):
            d = dict(r)
            out.setdefault(d.pop("contact_id"), []).append({**d, "key": f"org{r['id']}", "role": "through_org", "topics": json.loads(r["topics"])})
    return out


def gift_state(total: float, cfg: dict) -> str:
    return "none" if total <= 0 else "low" if total < cfg["active_min_usd"] else "active"


def ranked(conn, as_of: date, cfg: dict | None = None) -> list[dict]:
    cfg = cfg or CONFIG
    since = f"{as_of.year - cfg['window_months'] // 12}-{as_of.month:02d}-{as_of.day:02d}"
    people: dict[int, list] = {}
    for r in conn.execute("""SELECT p.contact_id, p.event_id, p.role, p.evidence_quote, e.name event, e.starts_on, r.title source, r.url,
            (SELECT group_concat(topic_slug) FROM event_topic t WHERE t.event_id=e.id) topics
            FROM participation p JOIN event e ON e.id=p.event_id JOIN raw_item r ON r.id=p.raw_item_id"""):
        people.setdefault(r["contact_id"], []).append({**dict(r), "key": r["event_id"], "topics": (r["topics"] or "").split(",") if r["topics"] else []})
    for cid, rows in through_org(conn, cfg).items():
        people.setdefault(cid, []).extend(rows)
    out = []
    for cid, rows in people.items():
        total, signals = score(rows, as_of, cfg)
        gave = [s for s in signals if s["role"] in cfg["giving_roles"]]
        if len(signals) < cfg["min_signals"] and not gave:
            continue
        gifts = conn.execute("SELECT coalesce(sum(amount_usd),0), count(*), max(received_on) FROM contact_gift WHERE contact_id=? AND received_on>=?",
                             (cid, since)).fetchone()
        ever = conn.execute("SELECT coalesce(sum(amount_usd),0), max(received_on) FROM contact_gift WHERE contact_id=?", (cid,)).fetchone()
        c = conn.execute("SELECT * FROM contact WHERE id=?", (cid,)).fetchone()
        never = ever[0] <= 0 and not c["reported_lifetime_usd"]
        on_priority = sum(bool(s["topics"]) and s["role"] not in ("through_org", *cfg["giving_roles"]) for s in signals)
        out.append({"never_gave": never, "priority_events": on_priority,
                    "untapped": never and bool(gave) and on_priority >= cfg["untapped_min_priority_events"], "contact_id": cid, "full_name": c["full_name"], "native_name": c["native_name"], "org_name": c["org_name"],
                    "public_title": c["public_title"], "record_kind": c["record_kind"], "score": round(total, 3),
                    "signals": signals, "gave_elsewhere": len(gave), "through_org": sum(s["role"] == "through_org" for s in signals),
                    "spoke": sum(s["role"] in ("host", "keynote", "speaker", "panelist") for s in signals),
                    "attended": sum(s["role"] == "attendee" for s in signals),
                    "recent_usd": gifts[0], "recent_gifts": gifts[1], "ever_usd": ever[0], "last_gift": ever[1],
                    "gift_state": gift_state(gifts[0], cfg), "last_event": signals[0]["starts_on"]})
    out.sort(key=lambda x: (-x["score"], x["last_event"] and -int(x["last_event"].replace("-", "")), x["contact_id"]))
    return out


def prospects(conn, as_of: date, cfg: dict | None = None) -> list[dict]:
    return [r for r in ranked(conn, as_of, cfg) if r["gift_state"] != "active"]


def sensitivity(conn, as_of: date, top: int = 10) -> list[dict]:
    base = [r["contact_id"] for r in prospects(conn, as_of)][:top]
    variants = {"all roles equal": {"role_weight": dict.fromkeys(CONFIG["role_weight"], 1)},
                "half-life 6 months": {"half_life_months": 6}, "half-life 24 months": {"half_life_months": 24},
                "at least 3 signals": {"min_signals": 3, "giving_roles": []},
                "other causes count in full": {"off_topic_factor": 1}, "other causes ignored": {"off_topic_factor": 0},
                "no links through organisations": {"role_weight": {**CONFIG["role_weight"], "through_org": 0}}}
    return [{"change": k, "same_in_top": len(set(base) & {r["contact_id"] for r in prospects(conn, as_of, {**CONFIG, **v})[:top]}),
             "top": len(base)} for k, v in variants.items()]
