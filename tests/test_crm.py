import csv
import io
import json
import os
import subprocess
import sys

import pytest
from fastapi.testclient import TestClient

from app import crm, demo, extract, ingest, rank, resolve, triage
from app.server import create_app
from db.init_db import init_db

CONTACTS = "external_id,full_name,org_name,public_title,lifetime_usd\nC1,Ana Duarte,Meridel Foundation,Chair,\nC2,Ivo Falk,Halden Capital,Founder,500\n"
GIFTS = "external_id,received_on,amount_usd\nC2,2020-05-01,500\n"


@pytest.fixture()
def conn(tmp_path):
    import sqlite3
    c = init_db(tmp_path / "t.db")
    c.row_factory = sqlite3.Row
    yield c
    c.close()


def read(text):
    return list(csv.DictReader(io.StringIO(text)))


def event(conn, n, people, line="Sessions covered drought and food aid."):
    """One report through the normal steps: people is a list of (name, org, role)."""
    lines = [f"{who} of {org} took part as {role}." for who, org, role in people]
    body = f"Forum {n} took place on 2026-0{n}-10. {line}\n" + "\n".join(lines)
    out = {"programmes": [], "events": [{"name": f"Forum {n}", "event_kind": "forum", "starts_on": f"2026-0{n}-10", "city": "Rome", "country": "Italy",
           "host_org": None, "is_political": False, "topics": [], "people": [{"full_name": w, "native_name": None, "org_name": o, "public_title": None,
           "role": r, "evidence_quote": q} for (w, o, r), q in zip(people, lines)]}]}
    i, _ = ingest.add_item(conn, "text", body, f"Forum {n}", published_on=f"2026-0{n}-11")
    triage.decide(conn, i, "accepted")
    return resolve.process(conn, extract.run(conn, i, demo.Scripted({body: out})))


def test_existing_crm_record_comes_back_with_events_and_themes(conn):
    assert crm.load(conn, CONTACTS, GIFTS) == {"added": 2, "updated": 0, "gifts": 1}
    both = [("Ana Duarte", "Meridel Foundation", "donor"), ("Ivo Falk", "Halden Capital", "donor")]
    assert event(conn, 3, both)["auto"] == 2
    for n in (4, 5, 6):
        event(conn, n, [(w, o, "attendee") for w, o, _ in both])
    rows = {r["external_id"]: r for r in read(crm.contacts_csv(conn, demo.AS_OF))}
    ana, ivo = rows["C1"], rows["C2"]
    assert (ana["giving_status"], ana["untapped"], ana["priority_events_24m"], ana["gifts_elsewhere_24m"]) == ("never gave", "yes", "3", "1")
    assert ana["priority_themes"] == "climate-resilience; emergency-food"
    assert (ivo["giving_status"], ivo["untapped"]) == ("no recent gift", "no")
    acts = read(crm.activities_csv(conn))
    assert len(acts) == 8 and {a["role"] for a in acts} == {"donor", "attendee"} and all(a["evidence"] for a in acts)


def test_untapped_needs_a_gift_elsewhere_and_three_events_on_priority_themes(conn):
    crm.load(conn, CONTACTS)
    event(conn, 3, [("Ana Duarte", "Meridel Foundation", "attendee")])
    event(conn, 4, [("Ana Duarte", "Meridel Foundation", "attendee")])
    event(conn, 5, [("Ana Duarte", "Meridel Foundation", "donor")])
    assert not rank.prospects(conn, demo.AS_OF)[0]["untapped"]                 # a gift is not attendance
    event(conn, 6, [("Ana Duarte", "Meridel Foundation", "speaker")])
    assert rank.prospects(conn, demo.AS_OF)[0]["untapped"]


def test_regular_guest_who_gave_nowhere_is_not_untapped(conn):
    crm.load(conn, CONTACTS)
    for n in (3, 4, 5):
        event(conn, n, [("Ana Duarte", "Meridel Foundation", "attendee")])
    assert not rank.prospects(conn, demo.AS_OF)[0]["untapped"]
    event(conn, 6, [("Ana Duarte", "Meridel Foundation", "donor")], "An evening for a concert hall.")
    assert rank.prospects(conn, demo.AS_OF)[0]["untapped"]


def test_lifetime_total_without_listed_gifts_is_not_never_gave(conn):
    crm.load(conn, CONTACTS)                                                     # C2 reports 500 in total, no gift file
    event(conn, 3, [("Ivo Falk", "Halden Capital", "donor")])
    assert not rank.prospects(conn, demo.AS_OF)[0]["never_gave"]


def test_import_twice_updates_and_a_bad_line_changes_nothing(conn):
    crm.load(conn, CONTACTS, GIFTS)
    assert crm.load(conn, CONTACTS.replace("Chair", "Trustee"), GIFTS) == {"added": 0, "updated": 2, "gifts": 0}
    with pytest.raises(ingest.Refused, match="gifts line 2"):
        crm.load(conn, "external_id,full_name\nC3,New Person\n", "external_id,received_on,amount_usd\nC3,yesterday,5\n")
    assert conn.execute("SELECT count(*) FROM contact").fetchone()[0] == 2
    with pytest.raises(ingest.Refused, match="columns missing: full_name"):
        crm.load(conn, "external_id\nC4\n")


def test_formulas_are_not_exported_live():
    assert crm._safe("=HYPERLINK(1)") == "'=HYPERLINK(1)" and crm._safe(-1.5) == -1.5


def test_demo_offers_downloads_and_untapped_people(tmp_path):
    app = TestClient(create_app(str(tmp_path / "d.db"), demo_mode=True))
    r = app.get("/api/export/contacts.csv")
    rows = read(r.text.lstrip("\ufeff"))
    assert r.status_code == 200 and "attachment" in r.headers["content-disposition"]
    assert any(x["untapped"] == "yes" and x["giving_status"] == "never gave" for x in rows)
    assert app.get("/api/export/activities.csv").status_code == 200 and app.get("/api/export/other.csv").status_code == 400


def test_themes_follow_the_organisation():
    code = ("import json; from app import extract as e; p, s = e.instructions(); t = s['properties']['events']['items']['properties']['topics']['items'];"
            "print(json.dumps([list(e.TOPICS), t['properties']['slug']['enum'], 'refugee-protection' in p, 'school-meals' in p, e.find_topics('A forum on asylum')]))")
    out = subprocess.run([sys.executable, "-c", code], cwd=demo.ROOT, capture_output=True, text=True, check=True,
                         env={**os.environ, "TOPICS_FILE": str(demo.ROOT / "config/examples/refugees.json")}).stdout
    topics, allowed, listed, old, found = json.loads(out)
    assert topics == allowed and listed and not old and found == {"refugee-protection": 1}
