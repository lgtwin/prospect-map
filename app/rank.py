"""Order contacts for research: often present, little or nothing on file."""
from __future__ import annotations

import json
from datetime import date
from pathlib import Path

CONFIG = json.loads((Path(__file__).resolve().parents[1] / "config" / "ranking.json").read_text())


def months_between(earlier: str, later: date) -> float:
    d = date.fromisoformat(earlier)
    return (later.year - d.year) * 12 + later.month - d.month + (later.day - d.day) / 31


def score(rows: list[dict], as_of: date, cfg: dict) -> tuple[float, list[dict]]:
    """rows: event_id, starts_on, role, on_topic. One role counts per event."""
    best: dict[int, dict] = {}
    for r in rows:
        if not r["starts_on"]:
            continue
        age = months_between(r["starts_on"], as_of)
        if not 0 <= age <= cfg["window_months"] or not r["on_topic"]:
            continue
        points = cfg["role_weight"][r["role"]] * 0.5 ** (age / cfg["half_life_months"])
        if r["event_id"] not in best or points > best[r["event_id"]]["points"]:
            best[r["event_id"]] = {**r, "points": points}
    return sum(x["points"] for x in best.values()), sorted(best.values(), key=lambda x: x["starts_on"], reverse=True)


def gift_state(total: float, cfg: dict) -> str:
    return "none" if total <= 0 else "low" if total < cfg["active_min_usd"] else "active"


def ranked(conn, as_of: date, cfg: dict | None = None) -> list[dict]:
    cfg = cfg or CONFIG
    since = f"{as_of.year - cfg['window_months'] // 12}-{as_of.month:02d}-{as_of.day:02d}"
    people: dict[int, list] = {}
    for r in conn.execute("""SELECT p.contact_id, p.event_id, p.role, p.evidence_quote, e.name event, e.starts_on, r.title source, r.url,
            EXISTS (SELECT 1 FROM event_topic t WHERE t.event_id=e.id) on_topic
            FROM participation p JOIN event e ON e.id=p.event_id JOIN raw_item r ON r.id=p.raw_item_id"""):
        people.setdefault(r["contact_id"], []).append(dict(r))
    out = []
    for cid, rows in people.items():
        total, events = score(rows, as_of, cfg)
        if len(events) < cfg["min_events"]:
            continue
        gifts = conn.execute("SELECT coalesce(sum(amount_usd),0), count(*), max(received_on) FROM contact_gift WHERE contact_id=? AND received_on>=?",
                             (cid, since)).fetchone()
        ever = conn.execute("SELECT coalesce(sum(amount_usd),0), max(received_on) FROM contact_gift WHERE contact_id=?", (cid,)).fetchone()
        c = conn.execute("SELECT * FROM contact WHERE id=?", (cid,)).fetchone()
        out.append({"contact_id": cid, "full_name": c["full_name"], "native_name": c["native_name"], "org_name": c["org_name"],
                    "public_title": c["public_title"], "record_kind": c["record_kind"], "score": round(total, 3),
                    "events": events, "lead_roles": sum(e["role"] != "attendee" for e in events),
                    "recent_usd": gifts[0], "recent_gifts": gifts[1], "ever_usd": ever[0], "last_gift": ever[1],
                    "gift_state": gift_state(gifts[0], cfg), "last_event": events[0]["starts_on"]})
    out.sort(key=lambda x: (-x["score"], x["last_event"] and -int(x["last_event"].replace("-", "")), x["contact_id"]))
    return out


def prospects(conn, as_of: date, cfg: dict | None = None) -> list[dict]:
    return [r for r in ranked(conn, as_of, cfg) if r["gift_state"] != "active"]


def sensitivity(conn, as_of: date, top: int = 10) -> list[dict]:
    base = [r["contact_id"] for r in prospects(conn, as_of)][:top]
    variants = {"all roles equal": {"role_weight": dict.fromkeys(CONFIG["role_weight"], 1)},
                "half-life 6 months": {"half_life_months": 6}, "half-life 24 months": {"half_life_months": 24},
                "at least 3 events": {"min_events": 3}}
    return [{"change": k, "same_in_top": len(set(base) & {r["contact_id"] for r in prospects(conn, as_of, {**CONFIG, **v})[:top]}),
             "top": len(base)} for k, v in variants.items()]
