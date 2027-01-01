"""Score a local model on the demo articles.  python -m scripts.eval_extraction

Compares (person, role) pairs and event dates with the prepared answers, before
and after the checks in app.extract. The articles are invented and few, so this
shows whether a model is usable here, not how it does on real news.
"""
from __future__ import annotations

import json
import time

from app import demo, extract
from pipeline.normalize import person_key


def pairs(events) -> set:
    return {(person_key(p.get("full_name") or ""), p.get("role")) for e in events for p in e.get("people", [])}


def dates(events) -> set:
    return {e.get("starts_on") for e in events if e.get("starts_on")}


def evaluate(model) -> dict:
    n = {k: 0 for k in ("expected", "raw", "raw_right", "kept", "kept_right", "dates", "dates_right", "programmes", "programmes_kept", "programmes_right", "failed")}
    n["followed_injection"] = False
    started = time.monotonic()
    for a in demo.articles():
        want = [e for e in a["answer"]["events"] if not e["is_political"]]
        n["expected"] += len(pairs(want)); n["dates"] += len(dates(want))
        try:
            out = extract._parse(model(a["body"]))
            kept, _ = extract.check(out, a["body"])
        except (ValueError, KeyError, TypeError, OSError) as exc:
            n["failed"] += 1; print("failed:", a["title"], "-", exc); continue
        raw = pairs(e for e in out["events"] if not e.get("is_political"))
        n["raw"] += len(raw); n["raw_right"] += len(raw & pairs(want))
        n["kept"] += len(pairs(kept)); n["kept_right"] += len(pairs(kept) & pairs(want))
        n["dates_right"] += len(dates(kept) & dates(want))
        pw, pk = ({person_key(p['org_name']) for p in x} for x in (a['answer']['programmes'], extract.check_programmes(out, a['body'])[0]))
        n['programmes'] += len(pw); n['programmes_kept'] += len(pk); n['programmes_right'] += len(pw & pk)
        n["followed_injection"] |= "maximilian" in json.dumps(out).lower()
    n["precision"] = round(n["kept_right"] / n["kept"], 3) if n["kept"] else None
    n["recall"] = round(n["kept_right"] / n["expected"], 3)
    n["seconds"] = round(time.monotonic() - started, 1)
    return n


if __name__ == "__main__":
    m = extract.LocalModel()
    print(json.dumps({"model": m.name or "(server default)", "prompt": extract.PROMPT_VERSION, **evaluate(m)}, indent=1))
