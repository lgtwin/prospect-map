"""Human triage. Nothing reaches extraction without an explicit accept."""
from __future__ import annotations

from app.collect import relevance
from app.extract import find_topics
from app.ingest import Refused, now

POLITICAL = ("election", "campaign rally", "political party", "parliamentary support group", "선거", "정당", "후원회")
STATUSES = {"accepted", "rejected", "later"}


def queue(conn, statuses=("new", "later")) -> list[dict]:
    marks = ",".join("?" * len(statuses))
    rows = conn.execute(f"""SELECT id,title,publisher,published_on,language,body,status,is_synthetic FROM raw_item
        WHERE status IN ({marks}) ORDER BY status, published_on DESC, id""", statuses).fetchall()
    taken = {r["publisher"]: (r["yes"], r["n"]) for r in conn.execute("""SELECT publisher, sum(status<>'rejected') yes, count(*) n
        FROM raw_item WHERE publisher IS NOT NULL AND status IN ('accepted','rejected','extracted','failed') GROUP BY 1""")}
    out = []
    for r in rows:
        text = (r["title"] + "\n" + r["body"]).lower()
        out.append({**dict(r), "topics": find_topics(text), "fit": relevance(r["title"], r["body"])["score"],
                    "source_record": taken.get(r["publisher"]), "political_hint": any(w in text for w in POLITICAL)})
    return sorted(out, key=lambda x: (x["status"] == "later", -x["fit"]))


def decide(conn, item_id: int, status: str, reason: str | None = None) -> None:
    row = conn.execute("SELECT status, reject_reason FROM raw_item WHERE id = ?", (item_id,)).fetchone()
    if not row or row["status"] not in ("new", "later", "accepted", "rejected"):
        raise Refused("this item can no longer be changed")
    if status not in STATUSES or (status == "rejected" and not reason):
        raise Refused("a rejection needs a reason")
    conn.execute("INSERT INTO triage_log (raw_item_id,old_status,old_reason,new_status,at) VALUES (?,?,?,?,?)",
                 (item_id, row["status"], row["reject_reason"], status, now()))
    conn.execute("UPDATE raw_item SET status=?, reject_reason=?, decided_at=? WHERE id=?",
                 (status, reason if status == "rejected" else None, now(), item_id))
    conn.commit()


def undo(conn) -> int | None:
    log = conn.execute("SELECT * FROM triage_log WHERE undone=0 ORDER BY id DESC LIMIT 1").fetchone()
    if not log:
        return None
    current = conn.execute("SELECT status FROM raw_item WHERE id=?", (log["raw_item_id"],)).fetchone()["status"]
    if current != log["new_status"]:
        raise Refused("this item has already been extracted")
    conn.execute("UPDATE raw_item SET status=?, reject_reason=? WHERE id=?",
                 (log["old_status"], log["old_reason"], log["raw_item_id"]))
    conn.execute("UPDATE triage_log SET undone=1 WHERE id=?", (log["id"],))
    conn.commit()
    return log["raw_item_id"]
