"""Extraction with a model on this machine, and the checks on its output."""
from __future__ import annotations

import json
import os
import re
import time
import urllib.request
from datetime import date
from pathlib import Path
from urllib.parse import urlsplit

from app.ingest import Refused, now
from pipeline.normalize import org_key, person_key

ROOT = Path(__file__).resolve().parents[1]
PROMPT_VERSION = "extract_v2"
TOPICS = json.loads(Path(os.environ.get("TOPICS_FILE") or ROOT / "config" / "topics.json").read_text(encoding="utf-8"))
ROLES = {"host", "sponsor", "donor", "keynote", "speaker", "panelist", "attendee"}
KINDS = {"seminar", "forum", "fundraiser", "committee", "conference", "other"}
PERSON_FIELDS = {"full_name", "native_name", "org_name", "public_title", "role", "evidence_quote"}
SUPPORT = {"funds", "runs", "partners"}
PROGRAMME_FIELDS = {"org_name", "programme", "support", "country", "evidence_quote"}
CHUNK, OVERLAP = 6000, 200


def find_topics(text: str) -> dict[str, int]:
    low = text.lower()
    counts = {slug: sum(low.count(w.lower()) for w in words) for slug, words in TOPICS.items()}
    return {k: v for k, v in counts.items() if v}


def instructions() -> tuple[str, dict]:
    """Prompt and schema with the topics of the organisation using the tool."""
    prompt = (ROOT / "prompts" / "extract_v2.txt").read_text(encoding="utf-8")
    prompt = re.sub(r"Allowed topics: .*", lambda _: "Allowed topics: " + ", ".join(TOPICS) + ".", prompt)
    schema = json.loads((ROOT / "prompts" / "extract_schema.json").read_text(encoding="utf-8"))
    schema["properties"]["events"]["items"]["properties"]["topics"]["items"]["properties"]["slug"]["enum"] = list(TOPICS)
    return prompt, schema


class LocalModel:
    """OpenAI-compatible server on this machine, such as LM Studio."""

    def __init__(self, base=None, name=None):
        self.base = (base or os.environ.get("LOCAL_MODEL_URL", "http://127.0.0.1:1234/v1")).rstrip("/")
        self.name = name or os.environ.get("LOCAL_MODEL_NAME", "")
        if urlsplit(self.base).hostname not in ("127.0.0.1", "localhost", "::1"):
            raise Refused("the model must run on this machine")

    def __call__(self, article: str) -> str:
        prompt, schema = instructions()
        body = {"model": self.name, "temperature": 0, "max_tokens": 2000, "messages": [
            {"role": "system", "content": prompt},
            {"role": "user", "content": f"<article>\n{article.replace('</article>', '')}\n</article>"}],
            "response_format": {"type": "json_schema",
                                "json_schema": {"name": "events", "strict": True, "schema": schema}}}
        req = urllib.request.Request(self.base + "/chat/completions", json.dumps(body).encode(),
                                     {"Content-Type": "application/json"})
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}), _NoRedirect())
        with opener.open(req, timeout=float(os.environ.get("LOCAL_MODEL_TIMEOUT", 300))) as r:
            return json.load(r)["choices"][0]["message"]["content"]


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        raise Refused("the local model tried to redirect")


def _flat(s: str) -> str:
    return " ".join((s or "").split())


def chunks(text: str) -> list[str]:
    out, start = [], 0
    while start < len(text):
        end = min(len(text), start + CHUNK)
        if end < len(text):
            cut = text.rfind("\n", start + CHUNK // 2, end)
            end = cut if cut > 0 else end
        out.append(text[start:end])
        if end == len(text):
            break
        start = end - OVERLAP
    return out


def check(output: dict, article: str) -> tuple[list[dict], list[dict]]:
    """Keep only what the article supports. Returns (events, dropped)."""
    source, kept, dropped = _flat(article), [], []
    for ev in output["events"]:
        name = _flat(ev.get("name"))
        if not name:
            dropped.append({"what": "event", "why": "no name"}); continue
        if ev.get("is_political"):
            dropped.append({"what": name, "why": "political event"}); continue
        starts = ev.get("starts_on")
        if starts:
            try:
                date.fromisoformat(starts)
            except ValueError:
                dropped.append({"what": f"{name}: {starts}", "why": "not a real date"}); starts = None
        topics = []
        for t in ev.get("topics", []):
            q = _flat(t.get("evidence_quote"))
            if t.get("slug") in TOPICS and q and q in source:
                topics.append({"slug": t["slug"], "evidence_quote": q})
            else:
                dropped.append({"what": str(t.get("slug")), "why": "topic has no matching sentence"})
        for slug in find_topics(source):
            if slug not in {t["slug"] for t in topics}:
                word = next(w for w in TOPICS[slug] if w.lower() in source.lower())
                i = source.lower().index(word.lower())
                topics.append({"slug": slug, "evidence_quote": source[max(0, i - 60):i + 80]})
        people, seen = [], set()
        for p in ev.get("people", []):
            q, who = _flat(p.get("evidence_quote")), _flat(p.get("full_name"))
            why = ("unexpected field" if set(p) - PERSON_FIELDS else
                   "no usable name" if not person_key(who) else
                   "role not allowed" if p.get("role") not in ROLES else
                   "quote not in article" if not q or q not in source else
                   "name not in quote" if not any(n and n in q for n in (who, _flat(p.get("native_name")))) else None)
            if why:
                dropped.append({"what": who or "person", "why": why}); continue
            if _flat(p.get("native_name")) == who:
                p = {**p, "native_name": None}
            for field in ("org_name", "public_title", "native_name"):
                if p.get(field) and _flat(p[field]) not in source:
                    dropped.append({"what": f"{who}: {field}", "why": "not in article"}); p = {**p, field: None}
            key = (person_key(who), org_key(p.get("org_name")), p["role"])
            if key not in seen:
                seen.add(key); people.append({**p, "full_name": who, "evidence_quote": q})
        kept.append({"name": name, "event_kind": ev.get("event_kind") if ev.get("event_kind") in KINDS else "other",
                     "starts_on": starts, "city": ev.get("city"), "country": ev.get("country"),
                     "host_org": ev.get("host_org"), "topics": topics, "people": people})
    return kept, dropped


def check_programmes(output: dict, article: str) -> tuple[list[dict], list[dict]]:
    source, kept, dropped = _flat(article), [], []
    for p in output.get("programmes") or []:
        org, name, q = (_flat(p.get(k)) for k in ("org_name", "programme", "evidence_quote"))
        why = ("unexpected field" if set(p) - PROGRAMME_FIELDS else
               "no usable name" if not org_key(org) or not name else
               "support not allowed" if p.get("support") not in SUPPORT else
               "quote not in article" if not q or q not in source else
               "organisation not in quote" if org not in q else None)
        if why:
            dropped.append({"what": org or "programme", "why": why}); continue
        kept.append({"org_name": org, "programme": name[:200], "support": p["support"], "country": p.get("country"),
                     "topics": sorted(find_topics(q)), "evidence_quote": q})
    return kept, dropped


def _parse(raw: str) -> dict:
    data = json.loads(raw)
    if not isinstance(data, dict) or not isinstance(data.get("events"), list):
        raise ValueError("events list missing")
    return data


def run(conn, item_id: int, model) -> int:
    """Extract one accepted item. Returns the extraction id."""
    item = conn.execute("SELECT * FROM raw_item WHERE id=?", (item_id,)).fetchone()
    if not item or item["status"] not in ("accepted", "failed"):
        raise Refused("only accepted items can be extracted")
    started, events, programmes, dropped, error = time.monotonic(), {}, {}, [], None
    for part in chunks(item["body"]):
        for attempt in (1, 2):
            try:
                out = _parse(model(part))
                found, gone = check(out, part)
                progs, gone2 = check_programmes(out, part); error = None; break
            except (ValueError, KeyError, TypeError, AttributeError, OSError) as exc:
                error = f"{type(exc).__name__}: {exc}"[:300]
        if error:
            break
        dropped += gone + gone2
        for p in progs:
            programmes.setdefault((org_key(p["org_name"]), p["evidence_quote"]), p)
        for ev in found:                                   # same event in two parts
            key = (person_key(ev["name"]), ev["starts_on"])
            if key not in events:
                events[key] = ev
            else:
                have = {(person_key(p["full_name"]), org_key(p["org_name"]), p["role"]) for p in events[key]["people"]}
                events[key]["people"] += [p for p in ev["people"] if (person_key(p["full_name"]), org_key(p["org_name"]), p["role"]) not in have]
    cur = conn.execute("""INSERT INTO extraction (raw_item_id,model,prompt_version,output_json,dropped_json,valid,
        error,seconds,created_at) VALUES (?,?,?,?,?,?,?,?,?)""",
        (item_id, getattr(model, "name", "") or type(model).__name__, PROMPT_VERSION,
         None if error else json.dumps({"events": list(events.values()), "programmes": list(programmes.values())}, ensure_ascii=False),
         json.dumps(dropped, ensure_ascii=False), 0 if error else 1, error, round(time.monotonic() - started, 2), now()))
    conn.execute("UPDATE raw_item SET status=? WHERE id=?", ("failed" if error else "extracted", item_id))
    conn.commit()
    return cur.lastrowid
