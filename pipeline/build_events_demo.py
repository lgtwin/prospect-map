"""Write site/events.html and site/events.json from the synthetic demo."""
from __future__ import annotations

import json
import shutil

from app import demo, extract, rank, resolve, triage
from app.server import contact_card

SITE = demo.ROOT / "site"


def main() -> None:
    conn = demo.build()
    state = {"demo": True, "as_of": str(demo.AS_OF), "queue": triage.queue(conn), "cases": [], "waiting": 0,
             "prospects": rank.prospects(conn, demo.AS_OF)[:100]}
    cards = {p["contact_id"]: contact_card(conn, p["contact_id"]) for p in state["prospects"]}
    extracted, model = {}, demo.scripted_model()
    for item in state["queue"]:
        triage.decide(conn, item["id"], "accepted")
        x = extract.run(conn, item["id"], model)
        before = {c["id"] for c in resolve.open_cases(conn)}
        counts = resolve.process(conn, x)
        extracted[item["id"]] = {"auto": counts["auto"], "programmes": counts["programmes"], "cases": [c for c in resolve.open_cases(conn) if c["id"] not in before],
                                 "dropped": json.loads(conn.execute("SELECT dropped_json FROM extraction WHERE id=?", (x,)).fetchone()[0])}
    if conn.execute("SELECT 1 FROM contact WHERE is_synthetic<>1 UNION SELECT 1 FROM raw_item WHERE is_synthetic<>1").fetchone():
        raise SystemExit("refusing to publish: a record is not synthetic")
    (SITE / "events.json").write_text(json.dumps({"state": state, "cards": cards, "extracted": extracted},
                                                 ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    shutil.copy(demo.ROOT / "app" / "static" / "index.html", SITE / "events.html")
    print(len(state["prospects"]), "prospects,", len(extracted), "articles")


if __name__ == "__main__":
    main()
