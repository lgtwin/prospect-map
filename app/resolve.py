"""Link extracted people to existing contacts. Names alone never merge."""
from __future__ import annotations

import json

from rapidfuzz import fuzz

from app.ingest import Refused, now
from pipeline.normalize import org_key, person_key

NAME_MIN = 82


def candidates(conn, person: dict) -> list[dict]:
    keys = {person_key(person["full_name"])} | ({person_key(person["native_name"])} if person.get("native_name") else set())
    okey = org_key(person.get("org_name"))
    blocked = {r[0] for k in keys for r in conn.execute(
        "SELECT contact_id FROM not_same WHERE name_key=? AND org_key=?", (k, okey))}
    aliases = {}
    for r in conn.execute("SELECT contact_id, alias_key FROM contact_alias"):
        aliases.setdefault(r[0], []).append(r[1])
    out = []
    for c in conn.execute("SELECT * FROM contact"):
        if c["id"] in blocked:
            continue
        mine = [c["name_key"]] + aliases.get(c["id"], []) + ([person_key(c["native_name"])] if c["native_name"] else [])
        name = max(fuzz.ratio(a, b) for a in keys for b in mine)
        if name < NAME_MIN:
            continue
        comparable = okey and c["org_key"] and okey.isascii() == c["org_key"].isascii()
        org = fuzz.token_sort_ratio(okey, c["org_key"]) if comparable else None
        out.append({"contact_id": c["id"], "full_name": c["full_name"], "native_name": c["native_name"],
                    "org_name": c["org_name"], "public_title": c["public_title"], "record_kind": c["record_kind"],
                    "name_score": round(name), "org_score": None if org is None else round(org),
                    "exact": name == 100 and bool(okey) and okey == c["org_key"]})
    return sorted(out, key=lambda x: (-x["exact"], -x["name_score"], -(x["org_score"] or 0), x["contact_id"]))[:5]


def _event(conn, ev: dict, item_id: int) -> int:
    key = person_key(ev["name"]) or ev["name"]
    row = conn.execute("SELECT id FROM event WHERE name_key=? AND starts_on IS ?", (key, ev["starts_on"])).fetchone()
    eid = row[0] if row else conn.execute("""INSERT INTO event (name,name_key,starts_on,city,country,host_org,event_kind,
        raw_item_id) VALUES (?,?,?,?,?,?,?,?)""", (ev["name"], key, ev["starts_on"], ev["city"], ev["country"],
        ev["host_org"], ev["event_kind"], item_id)).lastrowid
    for t in ev["topics"]:
        conn.execute("INSERT OR IGNORE INTO event_topic VALUES (?,?,?)", (eid, t["slug"], t["evidence_quote"]))
    return eid


def _participate(conn, case_id: int, contact_id: int) -> None:
    case = conn.execute("""SELECT m.*, x.raw_item_id FROM match_case m JOIN extraction x ON x.id=m.extraction_id
                           WHERE m.id=?""", (case_id,)).fetchone()
    p = json.loads(case["person_json"])
    conn.execute("""INSERT OR IGNORE INTO participation (contact_id,event_id,role,evidence_quote,raw_item_id,match_id)
        VALUES (?,?,?,?,?,?)""", (contact_id, case["event_id"], p["role"], p["evidence_quote"], case["raw_item_id"], case_id))


def process(conn, extraction_id: int) -> dict:
    x = conn.execute("SELECT * FROM extraction WHERE id=?", (extraction_id,)).fetchone()
    if not x["valid"]:
        raise Refused("this extraction failed")
    if conn.execute("SELECT 1 FROM match_case WHERE extraction_id=?", (extraction_id,)).fetchone():
        raise Refused("already processed")
    result, output = {"auto": 0, "pending": 0, "programmes": 0}, json.loads(x["output_json"])
    reported = conn.execute("SELECT coalesce(published_on, substr(created_at,1,10)) FROM raw_item WHERE id=?", (x["raw_item_id"],)).fetchone()[0]
    for p in output["programmes"]:
        result["programmes"] += conn.execute("""INSERT OR IGNORE INTO org_programme (org_name,org_key,programme,support,country,
            reported_on,topics,evidence_quote,raw_item_id) VALUES (?,?,?,?,?,?,?,?,?)""", (p["org_name"], org_key(p["org_name"]),
            p["programme"], p["support"], p["country"], reported, json.dumps(p["topics"]), p["evidence_quote"], x["raw_item_id"])).rowcount
    for ev in output["events"]:
        eid = _event(conn, ev, x["raw_item_id"])
        for p in ev["people"]:
            found = candidates(conn, p)
            exact = [c for c in found if c["exact"]]
            auto = len(exact) == 1
            cid = exact[0]["contact_id"] if auto else None
            case = conn.execute("""INSERT INTO match_case (extraction_id,event_id,person_json,candidates_json,decision,
                contact_id,decided_at) VALUES (?,?,?,?,?,?,?)""", (extraction_id, eid, json.dumps(p, ensure_ascii=False),
                json.dumps(found, ensure_ascii=False), "auto" if auto else "pending", cid, now() if auto else None)).lastrowid
            if auto:
                _participate(conn, case, cid)
            result["auto" if auto else "pending"] += 1
    conn.commit()
    return result


def open_cases(conn) -> list[dict]:
    """Pending cases with candidates looked up now, so contacts added a moment
    ago are offered too."""
    rows = conn.execute("""SELECT m.id, m.person_json, e.name event, e.starts_on, r.title source, r.url FROM match_case m
        JOIN event e ON e.id=m.event_id JOIN extraction x ON x.id=m.extraction_id JOIN raw_item r ON r.id=x.raw_item_id
        WHERE m.decision='pending' ORDER BY m.id""").fetchall()
    return [{"id": r["id"], "person": (p := json.loads(r["person_json"])), "event": r["event"], "starts_on": r["starts_on"],
             "source": r["source"], "url": r["url"], "candidates": candidates(conn, p)} for r in rows]


def decide(conn, case_id: int, decision: str, contact_id: int | None = None) -> int:
    case = conn.execute("SELECT * FROM match_case WHERE id=?", (case_id,)).fetchone()
    if not case or case["decision"] != "pending":
        raise Refused("this case is already decided")
    p = json.loads(case["person_json"])
    offered = candidates(conn, p)
    created = differs = 0
    if decision == "same":
        if contact_id not in {c["contact_id"] for c in offered}:
            raise Refused("choose one of the listed contacts")
        c = conn.execute("SELECT * FROM contact WHERE id=?", (contact_id,)).fetchone()
        differs = int(bool(p.get("org_name")) and org_key(p["org_name"]) != (c["org_key"] or ""))
        conn.execute("INSERT OR IGNORE INTO contact_alias VALUES (?,?,?)", (contact_id, p["full_name"], person_key(p["full_name"])))
    elif decision == "new":
        contact_id = conn.execute("""INSERT INTO contact (full_name,native_name,name_key,org_name,org_key,public_title,
            record_kind,is_synthetic) SELECT ?,?,?,?,?,?,'prospect',r.is_synthetic FROM extraction x JOIN raw_item r
            ON r.id=x.raw_item_id WHERE x.id=?""", (p["full_name"], p.get("native_name"), person_key(p["full_name"]),
            p.get("org_name"), org_key(p.get("org_name")), p.get("public_title"), case["extraction_id"])).lastrowid
        created = 1
        for c in offered:
            conn.execute("INSERT OR IGNORE INTO not_same VALUES (?,?,?)",
                         (person_key(p["full_name"]), org_key(p.get("org_name")), c["contact_id"]))
    else:
        raise Refused("choose same or new")
    conn.execute("UPDATE match_case SET decision=?,contact_id=?,created_contact=?,org_differs=?,decided_at=? WHERE id=?",
                 (decision, contact_id, created, differs, now(), case_id))
    _participate(conn, case_id, contact_id)
    conn.commit()
    return contact_id


def reopen(conn, case_id: int) -> None:
    """Undo a link, including an automatic one."""
    case = conn.execute("SELECT * FROM match_case WHERE id=?", (case_id,)).fetchone()
    if not case or case["decision"] == "pending":
        raise Refused("nothing to undo")
    p, cid = json.loads(case["person_json"]), case["contact_id"]
    if case["created_contact"] and conn.execute(
            "SELECT 1 FROM participation WHERE contact_id=? AND match_id IS NOT ?", (cid, case_id)).fetchone():
        raise Refused("later records already use this contact")
    conn.execute("DELETE FROM participation WHERE match_id=?", (case_id,))
    for other in conn.execute("""SELECT id FROM match_case WHERE contact_id=? AND event_id=? AND id<>?
                                 AND decision<>'pending'""", (cid, case["event_id"], case_id)).fetchall():
        _participate(conn, other[0], cid)              # another article may support the same fact
    if case["decision"] == "same":
        used = conn.execute("SELECT 1 FROM match_case WHERE contact_id=? AND id<>? AND decision='same'", (cid, case_id)).fetchone()
        main = conn.execute("SELECT name_key FROM contact WHERE id=?", (cid,)).fetchone()[0]
        if not used and person_key(p["full_name"]) != main:
            conn.execute("DELETE FROM contact_alias WHERE contact_id=? AND alias_key=? AND alias=?",
                         (cid, person_key(p["full_name"]), p["full_name"]))
    conn.execute("UPDATE match_case SET decision='pending',contact_id=NULL,created_contact=0,org_differs=0,decided_at=NULL WHERE id=?", (case_id,))
    if case["created_contact"]:
        conn.execute("DELETE FROM contact WHERE id=?", (cid,))
        conn.execute("DELETE FROM not_same WHERE name_key=? AND org_key=?", (person_key(p["full_name"]), org_key(p.get("org_name"))))
    conn.commit()
