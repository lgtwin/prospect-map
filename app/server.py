"""Local web app.  python -m app.server  ->  http://127.0.0.1:8000"""
from __future__ import annotations

import json
import os
import sqlite3
from contextlib import contextmanager
from datetime import date
from pathlib import Path

from fastapi import FastAPI, File, Request, UploadFile
from fastapi.responses import FileResponse, JSONResponse, Response
from pydantic import BaseModel
from starlette.middleware.trustedhost import TrustedHostMiddleware

from app import coattend, collect, crm, demo, extract, flags, ingest, rank, resolve, triage
from db.init_db import init_db

ROOT = Path(__file__).resolve().parents[1]


class Item(BaseModel):
    url: str | None = None
    text: str | None = None
    title: str = ""


class Triage(BaseModel):
    status: str
    reason: str | None = None


class Match(BaseModel):
    decision: str
    contact_id: int | None = None


def prospect_list(conn, today: date) -> list[dict]:
    """Ranked prospects with two side notes that do not change the order."""
    graph, met = flags.load_graph(conn), coattend.shared(conn, today)
    out = rank.prospects(conn, today)[:100]
    for p in out:
        c = conn.execute("SELECT * FROM contact WHERE id=?", (p["contact_id"],)).fetchone()
        found = flags.check(c, graph)["flags"]
        p["flag_steps"] = min((f["steps"] for f in found), default=None)
        m = met.get(p["contact_id"])
        p["met"] = m and {"shared_events": m["shared_events"], "ratio": m["ratio"], "repeat": len(m["repeat"])}
    return out


def contact_card(conn, cid: int, today: date) -> dict:
    c = conn.execute("SELECT * FROM contact WHERE id=?", (cid,)).fetchone()
    if not c:
        raise ingest.Refused("contact not found")
    gifts = [dict(r) for r in conn.execute("""SELECT substr(received_on,1,4) year, count(*) gifts, round(sum(amount_usd),2) usd
        FROM contact_gift WHERE contact_id=? GROUP BY 1 ORDER BY 1""", (cid,))]
    events = [dict(r) for r in conn.execute("""SELECT e.name, e.starts_on, e.city, p.role, p.evidence_quote, r.title source, r.url
        FROM participation p JOIN event e ON e.id=p.event_id JOIN raw_item r ON r.id=p.raw_item_id
        WHERE p.contact_id=? ORDER BY e.starts_on DESC""", (cid,))]
    org = [{k: p[k] for k in ("org_name", "event", "support", "starts_on", "evidence_quote", "source", "url")}
           for p in rank.through_org(conn, rank.CONFIG).get(cid, [])]
    aliases = [r[0] for r in conn.execute("SELECT alias FROM contact_alias WHERE contact_id=?", (cid,))]
    links = flags.check(c, flags.load_graph(conn))
    return {"links": links, "request": flags.request_text(c, links), "met": coattend.shared(conn, today).get(cid),
            **{k: c[k] for k in ("id", "external_id", "full_name", "native_name", "org_name", "public_title", "record_kind",
                                 "reported_lifetime_usd")},
            "data_issues": json.loads(c["data_issues"]), "listed_usd": round(sum(g["usd"] for g in gifts), 2),
            "gifts": gifts, "events": events, "through_org": org, "aliases": aliases}


def create_app(path: str | None = None, demo_mode: bool | None = None, model=None) -> FastAPI:
    demo_mode = os.environ.get("DEMO") == "1" if demo_mode is None else demo_mode
    path = path or str(ROOT / "data" / "local" / ("demo.db" if demo_mode else "app.db"))
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    (demo.build(path) if demo_mode else init_db(path)).close()
    today = demo.AS_OF if demo_mode else date.today()
    app = FastAPI(docs_url=None, redoc_url=None)
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=["127.0.0.1", "localhost", "testserver"])

    @contextmanager
    def db():
        conn = sqlite3.connect(path, timeout=15)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON")
        try:
            yield conn
        except Exception:
            conn.rollback(); raise
        finally:
            conn.close()

    def engine():
        return model or (demo.scripted_model() if demo_mode else extract.LocalModel())

    @app.middleware("http")
    async def same_origin(request: Request, call_next):
        origin = request.headers.get("origin")
        if request.method != "GET" and origin and origin.split("//")[-1] != request.headers.get("host"):
            return JSONResponse({"error": "request from another site"}, 403)
        return await call_next(request)

    @app.exception_handler(ingest.Refused)
    async def refused(_, exc):
        return JSONResponse({"error": str(exc)}, 400)

    @app.get("/")
    def home():
        return FileResponse(ROOT / "app" / "static" / "index.html")

    @app.get("/api/state")
    def state():
        with db() as c:
            return {"demo": demo_mode, "as_of": str(today), "queue": triage.queue(c), "cases": resolve.open_cases(c),
                    "prospects": prospect_list(c, today),
                    "waiting": c.execute("SELECT count(*) FROM raw_item WHERE status IN ('accepted','failed')").fetchone()[0]}

    @app.post("/api/items")
    def add(item: Item):
        if item.url:
            page = ingest.fetch_url(item.url)
            args = ("url", page["body"], item.title or page["title"], item.url, page.get("publisher"), page.get("published_on"))
        else:
            args = ("text", item.text or "", item.title)
        with db() as c:
            i, created = ingest.add_item(c, *args)
        return {"id": i, "created": created}

    @app.post("/api/collect")
    def news():
        if demo_mode:
            raise ingest.Refused("collection is off in the demo")
        with db() as c:
            return collect.collect(c)

    @app.post("/api/files")
    async def upload(file: UploadFile = File(...)):
        page = ingest.file_to_text(file.filename or "", await file.read(ingest.MAX_BYTES + 1))
        with db() as c:
            i, created = ingest.add_item(c, "file", page["body"], page["title"])
        return {"id": i, "created": created}

    @app.post("/api/items/{item_id}/triage")
    def decide(item_id: int, body: Triage):
        with db() as c:
            triage.decide(c, item_id, body.status, body.reason)
        return {"ok": True}

    @app.post("/api/undo")
    def undo():
        with db() as c:
            return {"id": triage.undo(c)}

    @app.post("/api/extract")
    def run():
        m, done = engine(), []
        with db() as c:
            for row in c.execute("SELECT id FROM raw_item WHERE status IN ('accepted','failed')").fetchall():
                x = extract.run(c, row[0], m)
                info = c.execute("SELECT valid, error, dropped_json FROM extraction WHERE id=?", (x,)).fetchone()
                entry = {"item": row[0], "error": info["error"], "dropped": json.loads(info["dropped_json"])}
                if info["valid"]:
                    entry.update(resolve.process(c, x))
                done.append(entry)
        return {"results": done}

    @app.post("/api/cases/{case_id}")
    def match(case_id: int, body: Match):
        with db() as c:
            return {"contact_id": resolve.decide(c, case_id, body.decision, body.contact_id)}

    @app.post("/api/cases/{case_id}/reopen")
    def reopen(case_id: int):
        with db() as c:
            resolve.reopen(c, case_id)
        return {"ok": True}

    @app.get("/api/contacts/{cid}")
    def card(cid: int):
        with db() as c:
            return contact_card(c, cid, today)

    @app.get("/api/export/{name}.csv")
    def export(name: str):
        if name not in ("contacts", "activities"):
            raise ingest.Refused("unknown export")
        with db() as c:
            text = crm.contacts_csv(c, today) if name == "contacts" else crm.activities_csv(c)
        return Response("\ufeff" + text, media_type="text/csv; charset=utf-8",
                        headers={"Content-Disposition": f'attachment; filename="{name}.csv"'})

    return app


if __name__ == "__main__":
    import uvicorn
    uvicorn.run(create_app(), host="127.0.0.1", port=int(os.environ.get("PORT", 8000)))
