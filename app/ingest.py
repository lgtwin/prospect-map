"""Turn a URL, pasted text or an uploaded file into a raw_item row."""
from __future__ import annotations

import hashlib
import io
import ipaddress
import socket
import sqlite3
from datetime import datetime, timezone
from html.parser import HTMLParser
from urllib.parse import parse_qsl, urlencode, urljoin, urlsplit, urlunsplit

MAX_BYTES, TIMEOUT, MAX_REDIRECTS = 5_000_000, 20, 4


class Refused(ValueError):
    """The input is not allowed or not usable."""


def now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def canonical_url(url: str) -> str:
    p = urlsplit(url.strip())
    query = [(k, v) for k, v in parse_qsl(p.query) if not k.lower().startswith(("utm_", "fbclid", "gclid"))]
    return urlunsplit((p.scheme.lower(), p.netloc.lower(), p.path.rstrip("/") or "/", urlencode(query), ""))


def resolve_public(url: str) -> list[str]:
    """Addresses for a public http(s) host; refuses private and local ones."""
    p = urlsplit(url)
    if p.scheme not in ("http", "https") or not p.hostname:
        raise Refused("only http and https addresses are allowed")
    try:
        found = {i[4][0] for i in socket.getaddrinfo(p.hostname, p.port or 443, type=socket.SOCK_STREAM)}
    except socket.gaierror as exc:
        raise Refused("address could not be found") from exc
    for address in found:
        if not ipaddress.ip_address(address.split("%")[0]).is_global:
            raise Refused("private and local addresses are not allowed")
    return sorted(found)


class _Text(HTMLParser):
    SKIP = {"script", "style", "noscript", "svg", "nav", "footer", "form", "template"}
    BLOCK = {"p", "div", "li", "br", "h1", "h2", "h3", "h4", "tr", "section", "article"}

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.depth, self.in_title, self.title, self.parts, self.meta = 0, False, "", [], {}

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if tag == "meta" and a.get("content"):
            self.meta[(a.get("property") or a.get("name") or "").lower()] = a["content"]
        self.in_title = tag == "title" or (self.in_title and tag != "body")
        if tag in self.SKIP:
            self.depth += 1
        if tag in self.BLOCK:
            self.parts.append("\n")

    def handle_endtag(self, tag):
        if tag == "title":
            self.in_title = False
        if tag in self.SKIP and self.depth:
            self.depth -= 1

    def handle_data(self, data):
        if self.in_title:
            self.title += data
        elif not self.depth:
            self.parts.append(data)


def html_to_text(html: str) -> dict:
    p = _Text(); p.feed(html)
    lines = [" ".join(x.split()) for x in "".join(p.parts).split("\n")]
    published = (p.meta.get("article:published_time") or p.meta.get("date") or "")[:10]
    return {"title": (p.meta.get("og:title") or p.title).strip(), "publisher": p.meta.get("og:site_name"),
            "published_on": published or None, "body": "\n".join(x for x in lines if x)}


def file_to_text(name: str, data: bytes) -> dict:
    if len(data) > MAX_BYTES:
        raise Refused("file is larger than 5 MB")
    lower = name.lower()
    if lower.endswith(".pdf"):
        from pypdf import PdfReader
        text = "\n".join(page.extract_text() or "" for page in PdfReader(io.BytesIO(data)).pages)
        return {"title": name, "body": text.strip()}
    if lower.endswith((".html", ".htm")):
        return html_to_text(data.decode("utf-8", "replace"))
    if lower.endswith((".txt", ".md")):
        return {"title": name, "body": data.decode("utf-8", "replace").strip()}
    raise Refused("use a PDF, TXT or HTML file")


def fetch_raw(url: str) -> tuple[bytes, str, str]:
    """Fetch one address: (data, content type, charset). Every redirect target is checked before it is followed,
    and the connection goes to the address that was checked."""
    import http.client
    import ssl
    for _ in range(MAX_REDIRECTS + 1):
        address = resolve_public(url)[0]
        p = urlsplit(url)
        port = p.port or (443 if p.scheme == "https" else 80)
        sock = socket.create_connection((address, port), timeout=TIMEOUT)
        if p.scheme == "https":
            sock = ssl.create_default_context().wrap_socket(sock, server_hostname=p.hostname)
        conn = http.client.HTTPConnection(p.hostname, port, timeout=TIMEOUT)
        conn.sock = sock
        try:
            conn.request("GET", (p.path or "/") + (f"?{p.query}" if p.query else ""),
                         headers={"Host": p.netloc, "User-Agent": "prospect-map/0.1", "Accept-Encoding": "identity"})
            r = conn.getresponse()
            if r.status in (301, 302, 303, 307, 308) and r.getheader("Location"):
                url = urljoin(url, r.getheader("Location")); continue
            if r.status != 200:
                raise Refused(f"the site answered {r.status}")
            data = r.read(MAX_BYTES + 1)
            if len(data) > MAX_BYTES:
                raise Refused("page is larger than 5 MB")
            kind = r.getheader("Content-Type") or ""
            return data, kind, r.headers.get_content_charset() or "utf-8"
        finally:
            conn.close()
    raise Refused("too many redirects")


def fetch_url(url: str) -> dict:
    data, kind, charset = fetch_raw(url)
    return file_to_text("page.pdf", data) if "pdf" in kind else html_to_text(data.decode(charset, "replace"))


def add_item(conn: sqlite3.Connection, kind: str, body: str, title: str = "", url: str | None = None,
             publisher=None, published_on=None, language=None, synthetic: int = 0) -> tuple[int, bool]:
    """Store an item once. Returns (id, created)."""
    body = (body or "").strip()
    if len(body) < 40:
        raise Refused("no readable text was found")
    digest = hashlib.sha256(" ".join(body.split()).encode()).hexdigest()
    url = canonical_url(url) if url else None
    row = conn.execute("SELECT id FROM raw_item WHERE body_sha256 = ? OR (url IS NOT NULL AND url = ?)",
                       (digest, url)).fetchone()
    if row:
        return row[0], False
    language = language or ("ko" if sum("가" <= c <= "힣" for c in body) > len(body) * 0.2 else "en")
    cur = conn.execute("""INSERT INTO raw_item (input_kind,url,title,publisher,published_on,language,body,
        body_sha256,is_synthetic,created_at) VALUES (?,?,?,?,?,?,?,?,?,?)""",
        (kind, url, title.strip() or body.split("\n")[0][:120], publisher, published_on, language, body, digest, synthetic, now()))
    conn.commit()
    return cur.lastrowid, True
