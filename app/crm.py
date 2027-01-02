"""Exchange records with a CRM as CSV files.

python -m app.crm import contacts.csv [gifts.csv]
python -m app.crm export out_folder

Contacts need: external_id, full_name. Optional: native_name, org_name, public_title, lifetime_usd.
Gifts need: external_id, received_on, amount_usd. The external id is the key in both directions, so a
CRM such as Salesforce can update the same record instead of adding a second one.
"""
from __future__ import annotations

import csv
import io
import json
import sys
from datetime import date
from pathlib import Path

from app import rank
from app.ingest import Refused
from pipeline.normalize import org_key, person_key

CONTACT = ["external_id", "full_name", "org_name", "public_title", "giving_status", "untapped", "affinity_score",
           "events_24m", "priority_events_24m", "gifts_elsewhere_24m", "priority_themes", "last_event_on", "sources"]
ACTIVITY = ["external_id", "full_name", "event", "event_on", "city", "role", "themes", "evidence", "source"]


def _rows(text: str, need: set[str]) -> list[dict]:
    reader = csv.DictReader(io.StringIO(text.lstrip("\ufeff")))
    missing = need - set(reader.fieldnames or [])
    if missing:
        raise Refused("columns missing: " + ", ".join(sorted(missing)))
    return [{k: (v or "").strip() for k, v in r.items() if k} for r in reader]


def load(conn, contacts: str, gifts: str | None = None) -> dict:
    """All rows or none. A contact already on file is updated; repeated gift files add nothing."""
    people, done = _rows(contacts, {"external_id", "full_name"}), {"added": 0, "updated": 0, "gifts": 0}
    given = _rows(gifts, {"external_id", "received_on", "amount_usd"}) if gifts else []
    try:
        for n, r in enumerate(people, 2):
            if not r["external_id"] or not person_key(r["full_name"]):
                raise Refused(f"contacts line {n}: id or name missing")
            try:
                life = float(r["lifetime_usd"]) if r.get("lifetime_usd") else None
            except ValueError as exc:
                raise Refused(f"contacts line {n}: lifetime_usd is not a number") from exc
            org = r.get("org_name") or None
            values = (r["full_name"], r.get("native_name") or None, person_key(r["full_name"]), org, org_key(org), r.get("public_title") or None, life)
            old = conn.execute("SELECT id FROM contact WHERE external_id=?", (r["external_id"],)).fetchone()
            if old:
                conn.execute("""UPDATE contact SET full_name=?, native_name=?, name_key=?, org_name=?, org_key=?, public_title=?,
                    reported_lifetime_usd=? WHERE id=?""", (*values, old[0]))
            else:
                conn.execute("""INSERT INTO contact (full_name,native_name,name_key,org_name,org_key,public_title,reported_lifetime_usd,
                    external_id,record_kind,data_issues,is_synthetic) VALUES (?,?,?,?,?,?,?,?,'existing','[]',0)""", (*values, r["external_id"]))
            done["updated" if old else "added"] += 1
        before: dict = {}
        for r in conn.execute("SELECT contact_id, received_on, amount_usd FROM contact_gift"):
            before[tuple(r)] = before.get(tuple(r), 0) + 1
        for n, r in enumerate(given, 2):
            who = conn.execute("SELECT id FROM contact WHERE external_id=?", (r["external_id"],)).fetchone()
            try:
                day, usd = date.fromisoformat(r["received_on"]).isoformat(), float(r["amount_usd"])
            except ValueError as exc:
                raise Refused(f"gifts line {n}: date or amount not readable") from exc
            if not who or usd <= 0:
                raise Refused(f"gifts line {n}: " + ("amount must be above 0" if who else "contact not on file"))
            if before.get((who[0], day, usd), 0):
                before[(who[0], day, usd)] -= 1
                continue
            conn.execute("INSERT INTO contact_gift (contact_id,received_on,amount_usd,source_note) VALUES (?,?,?,'CRM import')", (who[0], day, usd))
            done["gifts"] += 1
    except Exception:
        conn.rollback()
        raise
    conn.commit()
    return done


def _safe(v):
    """Text a spreadsheet would run as a formula is kept as text."""
    return "'" + v if isinstance(v, str) and v[:1] in ("=", "+", "-", "@", "\t", "\r") else v


def _csv(fields: list[str], rows: list[dict]) -> str:
    out = io.StringIO()
    w = csv.DictWriter(out, fields, lineterminator="\n")
    w.writeheader()
    w.writerows({k: _safe(r[k]) for k in fields} for r in rows)
    return out.getvalue()


def _id(r) -> str:
    return r["external_id"] or f"PM-{r['id']}"           # people first seen in the news


def contacts_csv(conn, as_of: date) -> str:
    rows = []
    for p in rank.prospects(conn, as_of):
        c = conn.execute("SELECT id, external_id FROM contact WHERE id=?", (p["contact_id"],)).fetchone()
        rows.append({"external_id": _id(c), "full_name": p["full_name"], "org_name": p["org_name"] or "", "public_title": p["public_title"] or "",
                     "giving_status": "never gave" if p["never_gave"] else "no recent gift" if p["recent_usd"] <= 0 else "low",
                     "untapped": "yes" if p["untapped"] else "no", "affinity_score": p["score"], "events_24m": p["spoke"] + p["attended"] + p["gave_elsewhere"],
                     "priority_events_24m": p["priority_events"], "gifts_elsewhere_24m": p["gave_elsewhere"],
                     "priority_themes": "; ".join(sorted({t for s in p["signals"] for t in s["topics"]})), "last_event_on": p["last_event"],
                     "sources": " ".join(dict.fromkeys(s["url"] or s["source"] for s in p["signals"]))})
    return _csv(CONTACT, rows)


def activities_csv(conn) -> str:
    rows = conn.execute("""SELECT c.id, c.external_id, c.full_name, e.name event, coalesce(e.starts_on,'') event_on, coalesce(e.city,'') city, p.role,
        coalesce((SELECT group_concat(topic_slug,'; ') FROM event_topic t WHERE t.event_id=e.id),'') themes, p.evidence_quote evidence,
        coalesce(r.url, r.title) source FROM participation p JOIN contact c ON c.id=p.contact_id JOIN event e ON e.id=p.event_id
        JOIN raw_item r ON r.id=p.raw_item_id ORDER BY c.id, e.starts_on""")
    return _csv(ACTIVITY, [{**dict(r), "external_id": _id(r)} for r in rows])


def main(argv: list[str]) -> None:
    from db.init_db import init_db
    import sqlite3
    path = Path(__file__).resolve().parents[1] / "data" / "local" / "app.db"
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = init_db(path)
    conn.row_factory = sqlite3.Row
    if len(argv) in (2, 3) and argv[0] == "import":
        print(json.dumps(load(conn, *(Path(p).read_text(encoding="utf-8-sig") for p in argv[1:]))))
    elif len(argv) == 2 and argv[0] == "export":
        out = Path(argv[1])
        out.mkdir(parents=True, exist_ok=True)
        (out / "contacts.csv").write_text(contacts_csv(conn, date.today()), encoding="utf-8-sig")
        (out / "activities.csv").write_text(activities_csv(conn), encoding="utf-8-sig")
        print("written to", out)
    else:
        raise SystemExit(__doc__)


if __name__ == "__main__":
    main(sys.argv[1:])
