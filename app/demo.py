"""Demo database: real de-identified gift histories under invented names.

Real:     gift months and amounts, appeals received, lifetime totals
          (data/demo/gift_history.json, KDD Cup 1998, CC BY 4.0), moved 29 years later.
Invented: every name, organisation, title, event and article.
Attendance is drawn without looking at giving, so the demo cannot be used to
claim that attendance predicts gifts.
"""
from __future__ import annotations

import json
import random
import sqlite3
from datetime import date, timedelta
from pathlib import Path

from app import extract, ingest, resolve, triage
from db.init_db import init_db
from pipeline.normalize import org_key, person_key

ROOT = Path(__file__).resolve().parents[1]
AS_OF, SHIFT_YEARS, SEED = date(2027, 1, 1), 29, 2027

FIRST = "Adela Amara Anton Beatriz Bruno Camille Clara Dario Edith Elias Farah Felix Greta Hana Hugo Ines Ivo Jonas Julia Kaito Karin Lamine Leila Livia Lucas Magnus Marta Mateo Nadia Nils Noor Oscar Paola Petra Rafael Renata Rosa Samir Selma Simon Sofia Stefan Tariq Teresa Thea Tomas Ursula Vera Viktor Yara Yusuf Zofia".split()
LAST = "Abreu Achterberg Aldana Bakkali Belmonte Bjornstad Brandt Calloway Castellan Dahlgren Delacourt Dimitrov Eklund Escobedo Fairbairn Falk Ferrante Galanis Grell Haddad Halvorsen Ibarra Ilic Jelinek Kallio Karam Kestrel Lindqvist Lorenzi Madaki Marchetti Mensah Montclair Nakagawa Nasser Novotny Okonjo Oyelaran Palmgren Petrescu Quintero Rahmani Rossetti Sandoval Savic Sorensen Takahara Tremblay Urquhart Valdez Verhoeven Wexford Yilmaz Zielinski".split()
ORG_A = "Halden Brightwater Corvane Meridel Ostrava-Lund Pellworth Quarrylane Ravensmoor Silverbeck Tarnfield Umberlake Veldhaven Wyncastle Yarrowgate Zephyrine Ashcombe Beldray Cindermoor".split()
ORG_B = ["Family Office", "Foods Cooperative", "Shipping", "Capital", "Foundation", "Logistics", "Institute"]
TITLES = ["Chair", "Trustee", "Managing Partner", "Founder", "Director", "Board Member", "Chief Executive"]

# (name, native name, organisation, title): cases that real matching has to handle
SPECIAL = [
    ("Daniel Moreau", None, "Halden Shipping", "Chief Executive"),
    ("Daniel Moreau", None, "Ravensmoor Institute", "Director"),
    ("Mina Lee", "이미나", "Tarnfield Capital", "Managing Partner"),
    ("Mina Lee", "이민아", "Beldray Foundation", "Trustee"),
    ("Samir Haddad", None, "Corvane Logistics", "Founder"),
    ("Samir Haddad", None, "Ashcombe Family Office", "Chair"),
    ("Seo-yeon Han", "한서연", "Veldhaven Foundation", "Chair"),
    ("Jiho Park", "박지호", "Silverbeck Foods Cooperative", "Founder"),
    ("José Álvarez", None, "Meridel Foundation", "Trustee"),
    ("Mohammed Al-Rashid", None, "Yarrowgate Capital", "Chair"),
    ("Anneliese Brandt", None, "Pellworth Foundation", "Director"),
]


class Scripted:
    """Stands in for the local model: returns the prepared answer for an article."""
    name = "scripted-demo"

    def __init__(self, answers: dict[str, dict]):
        self.answers = answers

    def __call__(self, article: str) -> str:
        return json.dumps(next(a for body, a in self.answers.items() if article.strip() in body), ensure_ascii=False)


def _shift(ym: str) -> str:
    return f"{int(ym[:4]) + SHIFT_YEARS}-{ym[5:]}-15"


def load_contacts(conn, limit: int | None = None) -> None:
    rng = random.Random(SEED)
    data = json.loads((ROOT / "data" / "demo" / "gift_history.json").read_text())
    used = {(s[0]) for s in SPECIAL}
    for i, rec in enumerate(data["sample"][:limit]):
        if i < len(SPECIAL):
            name, native, org, title = SPECIAL[i]
        else:
            native = None
            while True:
                name = f"{rng.choice(FIRST)} {rng.choice(LAST)}"
                if name not in used:
                    used.add(name); break
            org, title = f"{rng.choice(ORG_A)} {rng.choice(ORG_B)}", rng.choice(TITLES)
        cid = conn.execute("""INSERT INTO contact (external_id,full_name,native_name,name_key,org_name,org_key,public_title,
            record_kind,reported_lifetime_usd,data_issues,is_synthetic) VALUES (?,?,?,?,?,?,?,'existing',?,?,1)""",
            (rec["record"], name, native, person_key(name), org, org_key(org), title, rec["lifetime_usd"],
             json.dumps(rec["problems"]))).lastrowid
        conn.executemany("INSERT INTO contact_gift (contact_id,received_on,amount_usd,source_note) VALUES (?,?,?,?)",
                         [(cid, _shift(m), usd, "KDD Cup 1998, shifted 29 years") for m, usd in rec["gifts"]])
    conn.commit()


VERB = {"host": "hosted the event", "sponsor": "sponsored the event", "donor": "gave to the appeal",
        "keynote": "gave the keynote address", "speaker": "gave a talk",
        "panelist": "joined the panel", "attendee": "attended"}
THEMES = [("School Meals Roundtable", "school-meals", "The programme was about school meals in rural districts."),
          ("Forum on Drought and Food", "climate-resilience", "Sessions covered drought and early warning."),
          ("Smallholder Markets Seminar", "smallholder-farmers", "The seminar looked at smallholder access to markets."),
          ("Nutrition Partners Conference", "nutrition", "Speakers presented work on nutrition for young children."),
          ("Humanitarian Logistics Forum", "supply-chain", "The forum dealt with logistics in emergencies."),
          ("Chamber Music Benefit", None, "The evening raised money for a concert hall.")]
CITIES = [("Rome", "Italy"), ("Geneva", "Switzerland"), ("Seoul", "South Korea"), ("Nairobi", "Kenya"), ("London", "United Kingdom")]


def past_events(conn) -> None:
    """25 past events, sent through the same triage, extraction and matching."""
    rng = random.Random(SEED + 1)
    people = conn.execute("SELECT id, full_name, org_name, public_title FROM contact").fetchall()
    keen = rng.sample(people[len(SPECIAL):], 45)
    for n in range(25):
        theme, slug, line = THEMES[n % len(THEMES)]
        day = AS_OF - timedelta(days=rng.randint(40, 900))
        (city, country), name = rng.choice(CITIES), f"{theme} {n + 1}"
        guests = {p["id"]: p for p in rng.sample(keen, 7) + rng.sample(people[len(SPECIAL):], 2)}
        sentences, out = [], []
        for p in guests.values():
            role = rng.choices(list(VERB), [1, 1, 1, 1, 3, 3, 6])[0]
            s = f"{p['full_name']}, {p['public_title']} of {p['org_name']}, {VERB[role]}."
            sentences.append(s)
            out.append({"full_name": p["full_name"], "native_name": None, "org_name": p["org_name"],
                        "public_title": p["public_title"], "role": role, "evidence_quote": s})
        body = f"{name} took place in {city} on {day}. {line}\n" + "\n".join(sentences)
        answer = {"programmes": [], "events": [{"name": name, "event_kind": "forum", "starts_on": str(day), "city": city, "country": country,
                  "host_org": None, "is_political": False,
                  "topics": [{"slug": slug, "evidence_quote": line}] if slug else [], "people": out}]}
        item, _ = ingest.add_item(conn, "text", body, name, publisher="Demo Wire", published_on=str(day), synthetic=1)
        triage.decide(conn, item, "accepted")
        resolve.process(conn, extract.run(conn, item, Scripted({body: answer})))


PROGRAMMES = [("maize yields", "Malawi"), ("school feeding", "Nepal"), ("nutrition clinics", "Chad"),
              ("village libraries", "Peru"), ("drought insurance", "Zambia"), ("cold storage logistics", "Ghana")]


def past_programmes(conn) -> None:
    """Company and foundation programmes reported without naming any person."""
    rng = random.Random(SEED + 2)
    orgs = [r[0] for r in conn.execute("SELECT DISTINCT org_name FROM contact WHERE external_id > 'R0011' ORDER BY org_name")]
    for (what, country), org in zip(PROGRAMMES, rng.sample(orgs, len(PROGRAMMES))):
        day = str(AS_OF - timedelta(days=rng.randint(40, 700)))
        quote = f"{org} will fund a programme on {what} in {country}."
        item, _ = ingest.add_item(conn, "text", quote + " The first phase lasts three years.", f"{org} backs work in {country}",
                                  publisher="Demo Wire", published_on=day, synthetic=1)
        triage.decide(conn, item, "accepted")
        answer = {"events": [], "programmes": [{"org_name": org, "programme": f"Programme on {what}", "support": "funds",
                                                "country": country, "evidence_quote": quote}]}
        resolve.process(conn, extract.run(conn, item, Scripted({quote + " The first phase lasts three years.": answer})))


LISTED = [("Greyfell Holdings", "labour"), ("Tarrowmere Trading", "sanctions")]


NEVER_GAVE = 10


def never_givers(conn) -> None:
    """Invented people with no gift on file who turn up in later event reports."""
    rng = random.Random(SEED + 3)
    used = {r[0] for r in conn.execute("SELECT full_name FROM contact")}
    regulars = [(r["full_name"], r["public_title"], r["org_name"]) for r in conn.execute("""SELECT DISTINCT c.full_name, c.public_title, c.org_name
        FROM participation p JOIN contact c ON c.id=p.contact_id ORDER BY c.id""")]
    people, givers = [], set()
    while len(people) < NEVER_GAVE:
        name = f"{rng.choice(FIRST)} {rng.choice(LAST)}"
        if name in used:
            continue
        used.add(name)
        org, title = f"{rng.choice(ORG_A)} {rng.choice(ORG_B)}", rng.choice(TITLES)
        conn.execute("""INSERT INTO contact (external_id,full_name,name_key,org_name,org_key,public_title,record_kind,data_issues,is_synthetic)
            VALUES (?,?,?,?,?,?,'existing','[]',1)""", (f"N{len(people) + 1:04d}", name, person_key(name), org, org_key(org), title))
        people.append((name, title, org))
    for n in range(12):
        theme, slug, line = THEMES[n % len(THEMES)]
        day = AS_OF - timedelta(days=rng.randint(40, 600))
        (city, country), name = rng.choice(CITIES), f"{theme} {n + 26}"
        sentences, out = [], []
        for who, title, org in rng.sample(people, 4) + rng.sample(regulars, 5):
            role = rng.choices(list(VERB), [1, 1, 1, 1, 3, 3, 6])[0]
            if (who, title, org) in people[:4] and who not in givers:    # placed on purpose: gave at another cause's event
                role = "donor"; givers.add(who)
            s = f"{who}, {title} of {org}, {VERB[role]}."
            sentences.append(s)
            out.append({"full_name": who, "native_name": None, "org_name": org, "public_title": title, "role": role, "evidence_quote": s})
        body = f"{name} took place in {city} on {day}. {line}\n" + "\n".join(sentences)
        answer = {"programmes": [], "events": [{"name": name, "event_kind": "forum", "starts_on": str(day), "city": city, "country": country,
                  "host_org": None, "is_political": False, "topics": [{"slug": slug, "evidence_quote": line}] if slug else [], "people": out}]}
        item, _ = ingest.add_item(conn, "text", body, name, publisher="Demo Wire", published_on=str(day), synthetic=1)
        triage.decide(conn, item, "accepted")
        resolve.process(conn, extract.run(conn, item, Scripted({body: answer})))


def links(conn) -> None:
    """Invented links and an invented watch list, placed on a few listed prospects."""
    from app import rank
    for name, reason in LISTED:
        conn.execute("INSERT INTO watch_entity (name,name_key,reason,source_url,is_synthetic) VALUES (?,?,?,?,1)",
                     (name, org_key(name), reason, "https://example.org/invented-list"))
    top = rank.prospects(conn, AS_OF)
    orgs = [top[i]["org_name"] for i in (1, 4, 6, 8)]
    add = [(orgs[0], "Greyfell Holdings", "owner", None), (orgs[1], "Corrisande Partners", "partner", None),
           ("Corrisande Partners", "Tarrowmere Trading", "board", None), (orgs[2], "Greyfell Holdings", "shareholder", "2024-06-30"),
           (orgs[3], "Larkspur Cooperative", "partner", None)]
    conn.executemany("""INSERT INTO org_link (from_org,from_key,to_org,to_key,kind,ended_on,source_url,is_synthetic) VALUES (?,?,?,?,?,?,?,1)""",
                     [(a, org_key(a), b, org_key(b), k, end, "https://example.org/invented-filing") for a, b, k, end in add])
    conn.execute("INSERT INTO person_link (contact_id,org_name,org_key,kind,ended_on,source_url,is_synthetic) VALUES (?,?,?,?,?,?,1)",
                 (top[10]["contact_id"], "Tarrowmere Trading", org_key("Tarrowmere Trading"), "board", "2023-12-31", "https://example.org/invented-filing"))
    conn.commit()


def articles() -> list[dict]:
    return json.loads((ROOT / "data" / "demo" / "articles.json").read_text(encoding="utf-8"))


def new_articles(conn) -> None:
    for a in articles():
        ingest.add_item(conn, "text", a["body"], a["title"], publisher=a["publisher"],
                        published_on=a["published_on"], synthetic=1)


def scripted_model() -> Scripted:
    return Scripted({a["body"]: a["answer"] for a in articles()})


def build(path: str | Path = ":memory:") -> sqlite3.Connection:
    conn = init_db(path)
    conn.row_factory = sqlite3.Row
    if not conn.execute("SELECT 1 FROM contact LIMIT 1").fetchone():
        load_contacts(conn); past_events(conn); past_programmes(conn); links(conn); never_givers(conn); new_articles(conn)
    return conn
