"""Who keeps appearing at the same events as key donors? Attendance only, not acquaintance."""
from __future__ import annotations

from datetime import date

from app.rank import CONFIG, months_between


def shared(conn, as_of: date, cfg: dict | None = None) -> dict[int, dict]:
    """For each contact who is not a key donor: shared events, donors met repeatedly,
    and how the total compares with what the size of each guest list alone would give."""
    cfg = cfg or CONFIG
    co = cfg["co_attendance"]
    guests: dict[int, set[int]] = {}
    info: dict[int, dict] = {}
    for r in conn.execute("SELECT DISTINCT p.event_id, p.contact_id, e.name, e.starts_on FROM participation p JOIN event e ON e.id=p.event_id"):
        if r["starts_on"] and 0 <= months_between(r["starts_on"], as_of) <= cfg["window_months"]:
            guests.setdefault(r["event_id"], set()).add(r["contact_id"])
            info[r["event_id"]] = {"name": r["name"], "starts_on": r["starts_on"]}
    people = set().union(*guests.values()) if guests else set()
    names = {r["id"]: r for r in conn.execute("""SELECT c.id, c.full_name, c.org_name, max(coalesce(c.reported_lifetime_usd,0),
        (SELECT coalesce(sum(amount_usd),0) FROM contact_gift g WHERE g.contact_id=c.id)) usd FROM contact c""")}
    donors = {p for p in people if names[p]["usd"] >= co["key_donor_min_usd"]}
    went = {p: {e for e, g in guests.items() if p in g} for p in people}
    out = {}
    for p in people - donors:
        met = {d: went[p] & went[d] for d in donors if went[p] & went[d]}
        if not met:
            continue
        events = set().union(*met.values())
        # Chance: p's events are kept; each donor's seats are spread in proportion to guest-list size.
        seats = sum(len(g) for g in guests.values())
        expected = sum(len(went[d]) * len(guests[e]) / seats for d in donors for e in went[p])
        seen = sum(len(v) for v in met.values())
        again = sorted((d for d in met if len(met[d]) >= co["repeat_events"]), key=lambda d: (-len(met[d]), names[d]["full_name"]))
        out[p] = {"shared_events": len(events), "meetings": seen, "expected": round(expected, 1),
                  "ratio": round(seen / expected, 1),
                  "share": round(sum(len(guests[e] & donors) / (len(guests[e]) - 1) for e in events) / len(went[p]), 2),
                  "repeat": [{"contact_id": d, "full_name": names[d]["full_name"], "org_name": names[d]["org_name"],
                              "events": sorted((info[e] for e in met[d]), key=lambda x: x["starts_on"], reverse=True)} for d in again]}
    return out
