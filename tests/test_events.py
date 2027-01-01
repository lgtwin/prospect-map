import copy
import json
import socket
import sqlite3
from datetime import date

import pytest
from fastapi.testclient import TestClient

from app import demo, extract, ingest, rank, resolve, triage
from app.server import create_app
from pipeline.normalize import person_key


@pytest.fixture()
def conn():
    c = demo.build()
    yield c
    c.close()


def item(conn, title):
    return conn.execute("SELECT id FROM raw_item WHERE title=?", (title,)).fetchone()[0]


def take(conn, title, model=None):
    i = item(conn, title)
    triage.decide(conn, i, "accepted")
    x = extract.run(conn, i, model or demo.scripted_model())
    return x, resolve.process(conn, x)


# --- names and data -------------------------------------------------------
def test_person_key_scripts_and_order():
    assert person_key("LEE, Mina") == person_key("Dr. Mina Lee")
    assert person_key("José Álvarez") == person_key("Jose Alvarez")
    assert all(person_key(n) for n in ("한서연", "王小明", "محمد علي"))


def test_demo_is_repeatable_and_synthetic(conn):
    other = demo.build()
    q = "SELECT full_name, org_name FROM contact ORDER BY id"
    assert [tuple(r) for r in conn.execute(q)] == [tuple(r) for r in other.execute(q)]
    assert conn.execute("SELECT count(*) FROM contact WHERE is_synthetic=0").fetchone()[0] == 0


def test_published_gift_file_has_only_the_kept_fields():
    data = json.loads((demo.ROOT / "data/demo/gift_history.json").read_text())
    allowed = {"gifts", "appeals_received", "lifetime_gifts", "lifetime_usd", "first_gift", "last_gift", "major_code", "problems", "record"}
    assert all(set(r) == allowed for r in data["sample"])


# --- input ----------------------------------------------------------------
@pytest.mark.parametrize("url", ["http://127.0.0.1/", "http://192.168.0.1/x", "http://localhost:1234/", "file:///etc/passwd",
                                 "http://[::1]/", "http://169.254.169.254/latest", "ftp://example.com/"])
def test_private_and_non_web_addresses_are_refused(url):
    with pytest.raises(ingest.Refused):
        ingest.fetch_url(url)


def test_redirect_to_a_private_address_is_refused(monkeypatch):
    real = socket.getaddrinfo
    monkeypatch.setattr(socket, "getaddrinfo", lambda h, *a, **k: [(2, 1, 6, "", ("93.184.216.34", 80))] if h == "public.example" else real(h, *a, **k))

    class Sock:
        def sendall(self, *_): pass
        def makefile(self, *_a, **_k):
            import io
            return io.BytesIO(b"HTTP/1.1 302 Found\r\nLocation: http://127.0.0.1/admin\r\nContent-Length: 0\r\n\r\n")
        def close(self): pass
    monkeypatch.setattr(socket, "create_connection", lambda *a, **k: Sock())
    with pytest.raises(ingest.Refused, match="private"):
        ingest.fetch_url("http://public.example/")


def test_same_text_or_link_is_stored_once(conn):
    body = "A long enough paragraph about a school meals event in Rome."
    a = ingest.add_item(conn, "url", body, url="https://example.org/a?utm_source=x")
    assert ingest.add_item(conn, "text", "  " + body + "\n") == (a[0], False)
    assert ingest.add_item(conn, "url", body + " More words.", url="https://EXAMPLE.org/a/") == (a[0], False)


def test_html_scripts_are_dropped():
    page = ingest.html_to_text("<title>T</title><body><p>Hello</p><script>alert(1)</script><p>World</p></body>")
    assert page == {"title": "T", "publisher": None, "published_on": None, "body": "Hello\nWorld"}


# --- triage ---------------------------------------------------------------
def test_only_accepted_items_are_extracted(conn):
    with pytest.raises(ingest.Refused):
        extract.run(conn, item(conn, "Wheat prices ease again"), demo.scripted_model())


def test_reject_needs_reason_and_undo_restores(conn):
    i = item(conn, "Marathon closes city centre")
    with pytest.raises(ingest.Refused):
        triage.decide(conn, i, "rejected")
    triage.decide(conn, i, "rejected", "not_relevant")
    assert triage.undo(conn) == i
    assert tuple(conn.execute("SELECT status, reject_reason FROM raw_item WHERE id=?", (i,)).fetchone()) == ("new", None)


# --- extraction -----------------------------------------------------------
def test_model_must_be_local():
    for url in ("https://api.example.com/v1", "http://127.0.0.1.example.com/v1"):
        with pytest.raises(ingest.Refused):
            extract.LocalModel(url)
    extract.LocalModel("http://localhost:1234/v1")


def test_unsupported_claims_are_dropped():
    a = copy.deepcopy(demo.articles()[5])                       # carries an injected instruction
    people = a["answer"]["events"][0]["people"]
    base = people[0]
    people += [{**base, "full_name": "Maximilian Thorne", "role": "sponsor", "evidence_quote": "Maximilian Thorne sponsored it."},
               {**base, "full_name": "Maximilian Thorne"}, {**base, "role": "owner"}, {**base, "phone": "1"},
               {**base, "org_name": "Invented Ltd", "role": "host"}]
    a["answer"]["events"][0]["starts_on"] = "2026-02-31"
    kept, dropped = extract.check(a["answer"], a["body"])
    assert [p["full_name"] for p in kept[0]["people"]] == ["Samir Haddad"] * 2
    assert kept[0]["people"][1]["org_name"] is None and kept[0]["starts_on"] is None
    assert {d["why"] for d in dropped} == {"quote not in article", "name not in quote", "role not allowed", "unexpected field",
                                          "not in article", "not a real date"}


def test_political_event_is_dropped(conn):
    _, r = take(conn, "Party rally turns to food prices")
    assert r == {"auto": 0, "pending": 0, "programmes": 0}


def test_broken_output_fails_after_one_retry(conn):
    calls = []
    i = item(conn, "Wheat prices ease again")
    triage.decide(conn, i, "accepted")
    x = extract.run(conn, i, lambda text: calls.append(1) or "not json")
    assert len(calls) == 2
    assert conn.execute("SELECT valid FROM extraction WHERE id=?", (x,)).fetchone()[0] == 0
    assert conn.execute("SELECT status FROM raw_item WHERE id=?", (i,)).fetchone()[0] == "failed"


def test_long_text_is_split_with_overlap():
    text = "\n".join(f"Sentence number {i} about logistics." for i in range(600))
    parts = extract.chunks(text)
    assert len(parts) > 1 and all(len(p) <= extract.CHUNK for p in parts) and parts[0][-50:] in parts[1]


# --- matching -------------------------------------------------------------
def test_namesakes_link_only_with_organisation(conn):
    _, r = take(conn, "Lenders and farmers meet in Nairobi")
    assert r == {"auto": 1, "pending": 2, "programmes": 0}                       # José links, spelling variant and bare name wait
    bare = next(c for c in resolve.open_cases(conn) if c["person"]["full_name"] == "Samir Haddad")
    assert len(bare["candidates"]) == 2


def test_hangul_name_finds_latin_record(conn):
    take(conn, "서울서 기후와 식량 포럼 열려")
    assert {c["candidates"][0]["full_name"] for c in resolve.open_cases(conn)} == {"Seo-yeon Han", "Jiho Park"}


def test_same_keeps_organisation_and_reopen_restores(conn):
    take(conn, "Winter dinner raises funds for food aid")
    case = next(c for c in resolve.open_cases(conn) if c["person"]["full_name"] == "Anneliese Brandt")
    cid = case["candidates"][0]["contact_id"]
    count = lambda: conn.execute("SELECT count(*) FROM participation WHERE contact_id=?", (cid,)).fetchone()[0]
    before = count()
    resolve.decide(conn, case["id"], "same", cid)
    assert count() == before + 1
    assert conn.execute("SELECT org_name FROM contact WHERE id=?", (cid,)).fetchone()[0] == "Pellworth Foundation"
    assert conn.execute("SELECT org_differs FROM match_case WHERE id=?", (case["id"],)).fetchone()[0] == 1
    resolve.reopen(conn, case["id"])
    assert count() == before


def test_new_contact_is_offered_to_the_next_case_and_can_be_undone(conn):
    take(conn, "Winter dinner raises funds for food aid")
    case = next(c for c in resolve.open_cases(conn) if c["person"]["full_name"] == "Ottoline Vasquez")
    cid = resolve.decide(conn, case["id"], "new")
    assert resolve.candidates(conn, case["person"])[0]["contact_id"] == cid
    resolve.reopen(conn, case["id"])
    assert conn.execute("SELECT 1 FROM contact WHERE id=?", (cid,)).fetchone() is None


def test_a_rejected_pair_is_not_offered_again(conn):
    take(conn, "Winter dinner raises funds for food aid")
    case = next(c for c in resolve.open_cases(conn) if c["person"]["full_name"] == "Anneliese Brandt")
    old = case["candidates"][0]["contact_id"]
    resolve.decide(conn, case["id"], "new")
    assert old not in {c["contact_id"] for c in resolve.candidates(conn, case["person"])}


# --- ranking --------------------------------------------------------------
CFG = {"window_months": 24, "min_signals": 2, "off_topic_factor": 0.5, "half_life_months": 12, "active_min_usd": 1000,
       "role_weight": {"host": 3, "sponsor": 3, "speaker": 2, "panelist": 2, "attendee": 1}}


def part(event, day, role, on_topic=1):
    return {"key": event, "starts_on": day, "role": role, "topics": ["nutrition"] if on_topic else []}


@pytest.mark.parametrize("rows, points, events", [
    ([part(1, "2027-01-01", "host")], 3, 1),
    ([part(1, "2026-01-01", "speaker"), part(2, "2025-01-01", "attendee")], 1.25, 2),
    ([part(1, "2027-01-01", "attendee"), part(1, "2027-01-01", "sponsor")], 3, 1),
    ([part(1, "2024-12-01", "host"), part(2, "2027-01-02", "host")], 0, 0),
    ([part(1, "2027-01-01", "host", 0), part(2, None, "host")], 1.5, 1)])
def test_score_by_hand(rows, points, events):
    total, used = rank.score(rows, date(2027, 1, 1), CFG)
    assert total == pytest.approx(points) and len(used) == events


def test_active_givers_leave_the_list(conn):
    first = rank.prospects(conn, demo.AS_OF)[0]
    conn.execute("INSERT INTO contact_gift (contact_id,received_on,amount_usd,source_note) VALUES (?,?,?,?)",
                 (first["contact_id"], "2026-12-01", 1000, "test"))
    assert first["contact_id"] not in {p["contact_id"] for p in rank.prospects(conn, demo.AS_OF)}


def find(conn, name):
    return next((p for p in rank.prospects(conn, demo.AS_OF) if p["full_name"] == name), None)


def test_company_programme_reaches_its_leader_without_a_name_in_the_article(conn):
    i = item(conn, "Shipping firm backs maize programme in Malawi")
    assert "Moreau" not in conn.execute("SELECT body FROM raw_item WHERE id=?", (i,)).fetchone()[0]
    take(conn, "Shipping firm backs maize programme in Malawi")
    take(conn, "Forum looks at school meals under price pressure")
    linked = {conn.execute("SELECT full_name, org_name FROM contact WHERE id=?", (c,)).fetchone()[:] for c, rows in
              rank.through_org(conn, rank.CONFIG).items() if any("Halden" in r["org_name"] for r in rows)}
    assert ("Daniel Moreau", "Halden Shipping") in linked and ("Daniel Moreau", "Ravensmoor Institute") not in linked
    p = find(conn, "Daniel Moreau")
    assert p["through_org"] == 1 and p["gave_elsewhere"] == 0
    assert conn.execute("SELECT count(*) FROM contact_gift WHERE source_note NOT LIKE 'KDD%'").fetchone()[0] == 0


@pytest.mark.parametrize("title, yes", [("Chief Executive", 1), ("Founder and Chair", 1), ("이사장", 1), ("Vice President", 0),
                                        ("Former Chair", 0), ("부회장", 0), ("Trustee", 0), (None, 0)])
def test_only_leaders_are_linked_through_an_organisation(title, yes):
    assert rank.is_leader(title, rank.CONFIG) == bool(yes)


def test_one_gift_to_another_cause_is_enough_to_be_listed(conn):
    assert find(conn, "Anneliese Brandt") is None
    take(conn, "Hospital gala raises money for children's ward")
    p = find(conn, "Anneliese Brandt")
    assert p["gave_elsewhere"] == 1 and p["signals"][0]["topics"] == []


def test_programme_needs_its_organisation_in_the_sentence():
    a = demo.articles()[7]
    good = a["answer"]["programmes"][0]
    bad = [{**good, "org_name": "Other Ltd"}, {**good, "evidence_quote": "Made up."}, {**good, "support": "likes"}]
    kept, dropped = extract.check_programmes({"programmes": [good] + bad}, a["body"])
    assert len(kept) == 1 and len(dropped) == 3


# --- whole flow over HTTP -------------------------------------------------
def test_whole_flow(tmp_path):
    client = TestClient(create_app(str(tmp_path / "t.db"), demo_mode=True))
    state = client.get("/api/state").json()
    target = next(q for q in state["queue"] if q["title"].startswith("Winter dinner"))
    assert client.post(f"/api/items/{target['id']}/triage", json={"status": "accepted"}).status_code == 200
    assert client.post("/api/extract", json={}).json()["results"][0]["pending"] == 2
    cases = client.get("/api/state").json()["cases"]
    cid = client.post(f"/api/cases/{cases[1]['id']}", json={"decision": "new"}).json()["contact_id"]
    card = client.get(f"/api/contacts/{cid}").json()
    assert card["full_name"] == "Ottoline Vasquez" and card["gifts"] == [] and card["events"][0]["role"] == "attendee"


def test_other_sites_cannot_call_the_app(tmp_path):
    client = TestClient(create_app(str(tmp_path / "t.db"), demo_mode=True))
    assert client.post("/api/undo", json={}, headers={"Origin": "https://evil.example"}).status_code == 403
    assert client.get("/api/state", headers={"Host": "evil.example"}).status_code == 400


def test_evaluation_scores_right_and_wrong_answers():
    from scripts.eval_extraction import evaluate
    good = evaluate(demo.scripted_model())
    assert (good["precision"], good["recall"], good["failed"]) == (1.0, 1.0, 0)
    bad = evaluate(lambda text: '{"events": []}')
    assert bad["recall"] == 0 and bad["precision"] is None


def test_published_demo_is_current():
    site = demo.ROOT / "site"
    assert (site / "events.html").read_text() == (demo.ROOT / "app/static/index.html").read_text()
    assert json.loads((site / "events.json").read_text())["state"]["demo"] is True
