"""Private, read-only news portal served beside the Telegram worker."""
import hashlib
import json
import os
import re
import secrets
import sqlite3
import threading
import time
from contextlib import closing
from http.cookies import SimpleCookie
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlsplit

ASSETS = Path(__file__).with_name("web")
NEWS_LIFETIME = 24 * 60 * 60
TYPES = {"index.html":"text/html", "app.css":"text/css", "app.js":"text/javascript",
         "sw.js":"text/javascript", "manifest.webmanifest":"application/manifest+json",
         "icon192.png":"image/png", "icon512.png":"image/png",
         "alexandria-arabic.woff2":"font/woff2", "Alexandria-OFL.txt":"text/plain",
         "yemen-map.png":"image/png"}


def public_origin():
    """Resolve the private project's public origin without trusting request headers."""
    for raw in (os.getenv("WEB_BASE_URL"), os.getenv("RAILWAY_PUBLIC_DOMAIN"),
                "https://mojasai-production.up.railway.app"):
        value = (raw or "").strip().rstrip("/")
        if not value or any(char.isspace() for char in value):
            continue
        try:
            addr = urlsplit(value if "://" in value else "https://" + value)
            if addr.path or addr.query or addr.fragment or addr.username or addr.password:
                continue
            if (addr.scheme == "https" and addr.port in (None, 443)
                    and re.fullmatch(r"(?:[a-zA-Z0-9-]+\.)+[a-zA-Z0-9-]+", addr.netloc.split(":")[0])):
                return "https://" + addr.netloc
            if addr.scheme == "http" and addr.hostname in ("localhost", "127.0.0.1") and addr.port:
                return "http://" + addr.netloc
        except ValueError:
            continue


def digest(token):
    return hashlib.sha256(token.encode()).hexdigest()


def ticket(db):
    token = secrets.token_urlsafe(32)
    with db:
        db.execute("DELETE FROM web_tokens WHERE expires<=?", (time.time(),))
        db.execute("INSERT INTO web_tokens VALUES (?,'ticket',?)", (digest(token), time.time()+300))
    return token


def news(db):
    now = time.time()
    window = (now - NEWS_LIFETIME, now)
    groups = {}
    for row in db.execute("""SELECT *, COALESCE(published,seen) AS stamp FROM articles
            WHERE analysis IS NOT NULL AND COALESCE(published,seen)>? AND COALESCE(published,seen)<=?
            ORDER BY stamp DESC, id LIMIT 500""", window):
        a = json.loads(row["analysis"])
        if not a.get("relevant"):
            continue
        key = a["event_key"].strip()
        item = groups.setdefault(key, dict(title=row["title"], summary=a["summary"], category=a["category"],
            urgent=False, date=row["stamp"], expires_at=row["stamp"] + NEWS_LIFETIME, image=None, sources=[]))
        item["urgent"] |= bool(a.get("urgent"))
        item["image"] = item["image"] or row["image_url"]
        if not any(s["name"] == row["source"] for s in item["sources"]):
            item["sources"].append(dict(name=row["source"], url=row["url"]))
    items = list(groups.values())
    state = db.execute("SELECT value FROM meta WHERE key='ai_state'").fetchone()
    if not items or (state and state[0] not in ("ok", "starting")):
        for row in db.execute("""SELECT *, COALESCE(published,seen) AS stamp FROM articles WHERE analysis IS NULL
                AND COALESCE(published,seen)>? AND COALESCE(published,seen)<=?
                ORDER BY stamp DESC, id LIMIT 3""", window):
            items.append(dict(title=row["title"], summary="", category="pending", urgent=False,
                              date=row["stamp"], expires_at=row["stamp"] + NEWS_LIFETIME, image=row["image_url"],
                              sources=[dict(name=row["source"], url=row["url"])]))
        items.sort(key=lambda item: item["date"], reverse=True)
    return items


def serve(path, port):
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def reply(self, status, data=b"", mime="application/json", cookie=None):
            self.send_response(status)
            self.send_header("Content-Type", mime+"; charset=utf-8" if mime.startswith("text/") else mime)
            self.send_header("Cache-Control", "no-store")
            self.send_header("Referrer-Policy", "no-referrer")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("Content-Security-Policy", "default-src 'self'; img-src 'self' https:; object-src 'none'; frame-ancestors 'none'; base-uri 'none'")
            if cookie:
                self.send_header("Set-Cookie", cookie)
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def do_POST(self):
            if self.path != "/api/login":
                return self.reply(404)
            try:
                size = int(self.headers.get("Content-Length", 0))
                if not 1 <= size <= 256:
                    return self.reply(400)
                token = self.rfile.read(size).decode("ascii")
            except ValueError:
                return self.reply(400)
            with closing(sqlite3.connect(path, timeout=10)) as db, db:
                used = db.execute("DELETE FROM web_tokens WHERE hash=? AND kind='ticket' AND expires>?",
                                  (digest(token), time.time())).rowcount
                if not used:
                    return self.reply(401)
                session = secrets.token_urlsafe(32)
                db.execute("INSERT INTO web_tokens VALUES (?,'session',?)", (digest(session), time.time()+604800))
            self.reply(204, cookie=f"mirqab={session}; Path=/; Secure; HttpOnly; SameSite=Strict; Max-Age=604800")

        def do_GET(self):
            resource = urlsplit(self.path).path
            if resource == "/health/ai":
                # A passive observation of the worker. Polling never invokes Google or reveals articles.
                with closing(sqlite3.connect(path, timeout=5)) as db:
                    info = dict(db.execute("SELECT key,value FROM meta WHERE key IN ('ai_state','ai_verified_by','ai_http_status')"))
                state = info.get("ai_state", "starting")
                body = {"provider": "groq", "state": state}
                if state == "ok":
                    body["verified_by"] = info.get("ai_verified_by")
                elif info.get("ai_http_status"):
                    body["provider_http"] = int(info["ai_http_status"])
                return self.reply(200 if state == "ok" else 503, json.dumps(body).encode())
            if resource == "/api/news":
                cookie = SimpleCookie()
                try:
                    cookie.load(self.headers.get("Cookie",""))
                except ValueError:
                    return self.reply(401)
                token = cookie.get("mirqab")
                with closing(sqlite3.connect(path, timeout=10)) as db:
                    db.row_factory = sqlite3.Row
                    if not token or not db.execute("SELECT 1 FROM web_tokens WHERE hash=? AND kind='session' AND expires>?",
                                                   (digest(token.value), time.time())).fetchone():
                        return self.reply(401)
                    data = json.dumps(news(db), ensure_ascii=False).encode()
                return self.reply(200, data)
            name = resource[1:] or "index.html"
            if name not in TYPES:
                return self.reply(404)
            return self.reply(200, (ASSETS/name).read_bytes(), TYPES[name])
    server = ThreadingHTTPServer(("0.0.0.0", port), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server
