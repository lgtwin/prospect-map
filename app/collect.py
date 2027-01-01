"""Collect news into Review.  python -m app.collect

Feeds and GDELT give addresses; each page is fetched once, scored by counting words, and
put in Review when it reaches the threshold. Nothing is accepted automatically.
"""
from __future__ import annotations

import json
import re
import sqlite3
import time
import urllib.robotparser
import xml.etree.ElementTree as ET
from email.utils import parsedate_to_datetime
from pathlib import Path
from urllib.parse import quote, urlsplit

from app import ingest
from app.extract import find_topics

ROOT = Path(__file__).resolve().parents[1]
CONFIG = json.loads((ROOT / "config" / "collect.json").read_text(encoding="utf-8"))


def relevance(title: str, body: str, cfg: dict = CONFIG) -> dict:
    """0-100 from the headline and the opening, where news puts who did what. Different words
    per group, capped. Whole pages are not counted: menus and essays repeat these words."""
    at = body.find(title) if title else -1
    opening = body[max(at, 0):][:len(title) + cfg["opening_chars"]]
    text = f"{title}\n{opening}".lower()
    hits = {"topic": list(find_topics(text)), "amount": re.findall(cfg["amount"], text, re.I)[:1]}
    hits |= {k: [w for w in ws if w in text] for k, ws in cfg["words"].items()}
    parts = {k: min(top, each * len(hits[k])) for k, (each, top) in cfg["points"].items()}
    return {"score": sum(parts.values()), "parts": parts}


def read_feed(data: bytes) -> list[dict]:
    if b"<!ENTITY" in data or b"<!DOCTYPE" in data:
        raise ingest.Refused("feed declares entities")
    out = []
    for el in ET.fromstring(data).iter():
        if el.tag.split("}")[-1] not in ("item", "entry"):
            continue
        f = {}
        for c in el:
            tag = c.tag.split("}")[-1]
            f.setdefault(tag, c.get("href") if tag == "link" and c.get("href") else (c.text or "").strip())
        when = f.get("pubDate") or f.get("published") or f.get("updated") or ""
        try:
            day = parsedate_to_datetime(when).date().isoformat()
        except (ValueError, TypeError):
            day = when[:10] or None
        if f.get("link"):
            out.append({"url": f["link"], "title": f.get("title", ""), "published_on": day})
    return out


def read_gdelt(data: bytes) -> list[dict]:
    try:
        found = json.loads(data).get("articles", [])
    except ValueError as exc:                       # errors come back as plain text
        raise ingest.Refused(data[:120].decode("utf-8", "replace").strip() or "empty answer") from exc
    return [{"url": a["url"], "title": a.get("title", ""), "publisher": a.get("domain"),
             "published_on": f"{a['seendate'][:4]}-{a['seendate'][4:6]}-{a['seendate'][6:8]}" if a.get("seendate") else None} for a in found]


class Polite:
    """robots.txt and a pause between requests to one site."""

    def __init__(self, get, delay: float, sleep=time.sleep, clock=time.monotonic):
        self.get, self.delay, self.sleep, self.clock, self.last, self.rules = get, delay, sleep, clock, {}, {}

    def page(self, url: str):
        p = urlsplit(url)
        if p.netloc not in self.rules:
            rules = urllib.robotparser.RobotFileParser()
            try:
                data, _, charset = self._get(f"{p.scheme}://{p.netloc}/robots.txt", p.netloc)
                rules.parse(data.decode(charset, "replace").splitlines())
            except ingest.Refused as exc:
                if not any(c in str(exc) for c in ("404", "410")):
                    raise ingest.Refused("robots.txt could not be read") from exc
                rules.parse([])
            self.rules[p.netloc] = rules
        if not self.rules[p.netloc].can_fetch("prospect-map", url):
            raise ingest.Refused("robots.txt does not allow it")
        return self._get(url, p.netloc)

    def _get(self, url: str, host: str):
        wait = self.delay - (self.clock() - self.last.get(host, -1e9))
        if wait > 0:
            self.sleep(wait)
        try:
            return self.get(url)
        except (OSError, ValueError) as exc:
            raise exc if isinstance(exc, ingest.Refused) else ingest.Refused(type(exc).__name__) from exc
        finally:
            self.last[host] = self.clock()


def collect(conn, get=ingest.fetch_raw, cfg: dict = CONFIG, sleep=time.sleep) -> dict:
    web, found, problems = Polite(get, cfg["host_delay"], sleep), [], []
    for feed in cfg["feeds"]:
        try:
            found.append([{**x, "publisher": feed["name"]} for x in read_feed(web.page(feed["url"])[0])])
        except (ingest.Refused, ET.ParseError) as exc:
            problems.append(f"{feed['name']}: {exc}")
    g = cfg["gdelt"]
    for n, q in enumerate(g["queries"]):
        if n:
            sleep(g["delay"])                       # GDELT asks for one request every 5 seconds
        try:
            found.append(read_gdelt(get(f"{g['url']}?query={quote(q)}&mode=ArtList&format=json&sort=datedesc"
                                        f"&maxrecords={g['maxrecords']}&timespan={g['timespan']}")[0]))
        except (ingest.Refused, OSError) as exc:
            problems.append(f"GDELT: {exc}")
    result = {"found": sum(map(len, found)), "review": 0, "below": 0, "known": 0, "refused": 0, "problems": problems}
    queue = [s[i] for i in range(max(map(len, found), default=0)) for s in found if i < len(s)]   # take turns between sources
    pages = 0
    for x in queue:
        url = ingest.canonical_url(x["url"])
        if conn.execute("SELECT 1 FROM seen_link WHERE url=? UNION SELECT 1 FROM raw_item WHERE url=?", (url, url)).fetchone():
            result["known"] += 1; continue
        if pages >= cfg["max_pages"]:
            break
        pages += 1
        score, outcome = None, "refused"
        try:
            data, kind, charset = web.page(url)
            if "html" not in kind:
                raise ingest.Refused("not a web page")
            page = ingest.html_to_text(data.decode(charset, "replace"))
            title = x["title"] or page["title"]
            score = relevance(title, page["body"], cfg)["score"]
            outcome = "below"
            if score >= cfg["threshold"]:
                _, created = ingest.add_item(conn, "url", page["body"], title, url, x.get("publisher") or page["publisher"],
                                             x.get("published_on") or page["published_on"])
                outcome = "review" if created else "known"
        except (ingest.Refused, LookupError):
            pass
        conn.execute("INSERT INTO seen_link VALUES (?,?,?,?)", (url, score, outcome, ingest.now()))
        conn.commit()
        result[outcome] += 1
    return result


if __name__ == "__main__":
    from db.init_db import init_db
    path = ROOT / "data" / "local" / "app.db"
    path.parent.mkdir(parents=True, exist_ok=True)
    db = init_db(path); db.row_factory = sqlite3.Row
    print(json.dumps(collect(db), ensure_ascii=False, indent=1))
