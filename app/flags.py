"""Recorded links to organisations on a watch list: a prompt to ask, not a finding.

WFP's Legal Office carries out due diligence. This only shows what the records say and
drafts the request. It never changes the ranking and never says that someone is safe.

  python -m app.flags links.csv      from_org,to_org,kind,ended_on,source_url
  python -m app.flags watch.csv      name,reason,source_url
"""
from __future__ import annotations

import csv
import sqlite3
import sys
from pathlib import Path

from app.rank import CONFIG
from pipeline.normalize import org_key

REASON = {"sanctions": "Sanctions", "human_rights": "Human rights", "labour": "Forced or child labour",
          "weapons": "Landmines or cluster munitions", "other": "Other"}


def load_graph(conn) -> dict:
    """Organisation links in both directions, people's posts and the watch list."""
    links: dict[str, list[dict]] = {}
    for r in conn.execute("SELECT * FROM org_link"):
        for a, b, name in ((r["from_key"], r["to_key"], r["to_org"]), (r["to_key"], r["from_key"], r["from_org"])):
            links.setdefault(a, []).append({"to": b, "name": name, "kind": r["kind"], "ended_on": r["ended_on"], "source_url": r["source_url"]})
    posts: dict[int, list[dict]] = {}
    for r in conn.execute("SELECT * FROM person_link"):
        posts.setdefault(r["contact_id"], []).append({"to": r["org_key"], "name": r["org_name"], "kind": r["kind"],
                                                      "ended_on": r["ended_on"], "source_url": r["source_url"]})
    return {"links": links, "posts": posts, "watch": {r["name_key"]: dict(r) for r in conn.execute("SELECT * FROM watch_entity")}}


def check(contact, graph: dict, cfg: dict | None = None) -> dict:
    """Closest route to each listed organisation. Closeness multiplies the weight of every link."""
    cfg = (cfg or CONFIG)["flag"]
    weigh = lambda s: cfg["link_weight"][s["kind"]] * (cfg["past_factor"] if s["ended_on"] else 1)
    start = list(graph["posts"].get(contact["id"], []))
    if contact["org_key"]:
        start.append({"to": contact["org_key"], "name": contact["org_name"], "kind": "employment", "ended_on": None, "source_url": "contact record"})
    found: dict[str, dict] = {}

    def walk(step: dict, route: list, closeness: float, seen: set) -> None:
        route, closeness = route + [step], closeness * weigh(step)
        if closeness < cfg["min_closeness"]:
            return
        if step["to"] in graph["watch"]:
            w, old = graph["watch"][step["to"]], found.get(step["to"])
            if not old or (-closeness, len(route)) < (-old["closeness"], old["steps"]):
                found[step["to"]] = {"name": w["name"], "reason": w["reason"], "source_url": w["source_url"], "steps": len(route),
                                     "closeness": round(closeness, 2), "route": [{k: s[k] for k in ("name", "kind", "ended_on", "source_url")} for s in route]}
            return
        if len(route) < cfg["max_steps"]:
            for nxt in graph["links"].get(step["to"], []):
                if nxt["to"] not in seen:
                    walk(nxt, route, closeness, seen | {nxt["to"]})

    for s in start:
        walk(s, [], 1, {s["to"]})
    recorded = len(graph["posts"].get(contact["id"], [])) + sum(len(graph["links"].get(s["to"], [])) for s in start)
    flags = sorted(found.values(), key=lambda f: (-f["closeness"], f["steps"], f["name"]))
    state = "flag" if flags else "not_found" if recorded and graph["watch"] else "not_checked"
    return {"state": state, "recorded_links": recorded, "flags": flags}


def request_text(contact, result: dict) -> str:
    """A draft request for the office that carries out due diligence."""
    lines = ["Due diligence request (draft)", "", f"Name: {contact['full_name']}",
             f"Public role: {contact['public_title'] or 'Unknown'}, {contact['org_name'] or 'organisation unknown'}", ""]
    for f in result["flags"]:
        lines += [f"Recorded link to: {f['name']} ({REASON[f['reason']]})", f"Listed in: {f['source_url']}", f"Steps: {f['steps']}"]
        for i, s in enumerate(f["route"], 1):
            lines.append(f"  {i}. {s['kind']}: {s['name']}{', ended ' + s['ended_on'] if s['ended_on'] else ''} [{s['source_url']}]")
        lines.append("")
    if not result["flags"]:
        lines += ["No link found in recorded data." if result["state"] == "not_found" else "Links not checked: none on file.", ""]
    return "\n".join(lines + ["This comes from recorded links only and is not an assessment.", "Please advise whether contact can go ahead."])


def load_csv(conn, path: str) -> int:
    with open(path, encoding="utf-8-sig", newline="") as f:
        rows = list(csv.DictReader(f))
    for r in rows:
        r = {k: (v or "").strip() or None for k, v in r.items() if k}
        if "reason" in r:
            conn.execute("INSERT OR REPLACE INTO watch_entity (name,name_key,reason,source_url) VALUES (?,?,?,?)",
                         (r["name"], org_key(r["name"]), r["reason"], r["source_url"]))
        else:
            conn.execute("INSERT OR REPLACE INTO org_link (from_org,from_key,to_org,to_key,kind,ended_on,source_url) VALUES (?,?,?,?,?,?,?)",
                         (r["from_org"], org_key(r["from_org"]), r["to_org"], org_key(r["to_org"]), r["kind"], r.get("ended_on"), r["source_url"]))
    conn.commit()
    return len(rows)


if __name__ == "__main__":
    from db.init_db import init_db
    db = init_db(Path(__file__).resolve().parents[1] / "data" / "local" / "app.db")
    db.row_factory = sqlite3.Row
    print(load_csv(db, sys.argv[1]), "rows loaded")
