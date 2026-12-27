#!/usr/bin/env python3
"""Kudos System — stdlib HTTP + SQLite implementation derived from SPECIFICATION.md."""
import hashlib
import hmac
import json
import os
import re
import secrets
import sqlite3
import time
import uuid
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

DB_PATH = os.environ.get("KUDOS_DB", "kudos.db")
SESSIONS = {}
RATE_LIMIT = {}


def hash_password(password: str, salt: str = None) -> str:
    salt = salt or secrets.token_hex(16)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode(), salt.encode(), 120_000).hex()
    return f"{salt}${digest}"


def verify_password(password: str, stored: str) -> bool:
    try:
        salt, digest = stored.split("$", 1)
    except ValueError:
        return False
    return hmac.compare_digest(hash_password(password, salt).split("$", 1)[1], digest)


def db():
    con = sqlite3.connect(DB_PATH, timeout=10)
    con.row_factory = sqlite3.Row
    con.execute("PRAGMA foreign_keys = ON")
    return con


def init_db():
    with db() as con:
        with open("schema.sql", encoding="utf-8") as f:
            con.executescript(f.read())
        for email, name, role, pw in [
            ("alice@datacom.example", "Alice Chen", "employee", "password123"),
            ("bob@datacom.example", "Bob Patel", "employee", "password123"),
            ("admin@datacom.example", "Admin User", "admin", "admin12345"),
        ]:
            if not con.execute("SELECT 1 FROM users WHERE email=?", (email,)).fetchone():
                con.execute(
                    "INSERT INTO users (email, password_hash, display_name, role) VALUES (?,?,?,?)",
                    (email, hash_password(pw), name, role),
                )


def clean_message(text: str) -> str:
    text = re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]", "", text or "").strip()
    return text


def user_public(row):
    return {"id": row["id"], "display_name": row["display_name"]}


class Handler(BaseHTTPRequestHandler):
    def log_message(self, fmt, *args):
        print(f"[kudos] {self.address_string()} {fmt % args}", flush=True)

    def send_json(self, status, payload):
        body = json.dumps(payload).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("X-Content-Type-Options", "nosniff")
        self.end_headers()
        self.wfile.write(body)

    def error(self, status, code, message):
        self.send_json(status, {"error": code, "message": message})

    def read_json(self):
        length = int(self.headers.get("Content-Length", "0") or 0)
        if length > 16_384:
            return None
        try:
            return json.loads(self.rfile.read(length).decode("utf-8") or "{}")
        except (ValueError, UnicodeDecodeError):
            return None

    def current_user(self):
        token = self.headers.get("X-Session") or self.cookies().get("kudos_session")
        uid = SESSIONS.get(token)
        if not uid:
            return None
        with db() as con:
            row = con.execute("SELECT * FROM users WHERE id=? AND active=1", (uid,)).fetchone()
        return dict(row) if row else None

    def cookies(self):
        out = {}
        for part in self.headers.get("Cookie", "").split(";"):
            if "=" in part:
                k, v = part.strip().split("=", 1)
                out[k] = v
        return out

    def require_user(self, admin=False):
        user = self.current_user()
        if not user:
            self.error(HTTPStatus.UNAUTHORIZED, "UNAUTHENTICATED", "Sign in required")
            return None
        if admin and user["role"] != "admin":
            self.error(HTTPStatus.FORBIDDEN, "FORBIDDEN", "Administrator role required")
            return None
        return user

    def do_GET(self):
        parsed = urlparse(self.path)
        qs = parse_qs(parsed.query)
        if parsed.path == "/":
            return self.serve_index()
        if parsed.path.startswith("/public/"):
            return self.serve_static(parsed.path)
        user = self.require_user()
        if not user:
            return
        if parsed.path == "/api/users":
            q = (qs.get("q", [""])[0] or "").strip().lower()
            with db() as con:
                rows = con.execute(
                    "SELECT id, display_name FROM users WHERE active=1 AND id!=? ORDER BY display_name LIMIT 100",
                    (user["id"],),
                ).fetchall()
            items = [user_public(r) for r in rows if q in r["display_name"].lower()]
            return self.send_json(200, {"users": items})
        if parsed.path == "/api/kudos":
            try:
                limit = max(1, min(50, int(qs.get("limit", ["20"])[0])))
                offset = max(0, int(qs.get("offset", ["0"])[0]))
            except ValueError:
                return self.error(400, "INVALID_PAGINATION", "limit and offset must be integers")
            with db() as con:
                total = con.execute(
                    "SELECT COUNT(*) FROM kudos WHERE is_visible=1 AND deleted_at IS NULL"
                ).fetchone()[0]
                rows = con.execute(
                    """SELECT k.id, k.message, k.created_at,
                              s.display_name AS sender_name, r.display_name AS recipient_name
                       FROM kudos k
                       JOIN users s ON s.id=k.sender_id
                       JOIN users r ON r.id=k.recipient_id
                       WHERE k.is_visible=1 AND k.deleted_at IS NULL
                       ORDER BY k.created_at DESC, k.id DESC LIMIT ? OFFSET ?""",
                    (limit, offset),
                ).fetchall()
            return self.send_json(200, {
                "items": [dict(r) for r in rows],
                "total": total,
                "has_more": offset + len(rows) < total,
            })
        self.error(404, "NOT_FOUND", "Unknown endpoint")

    def do_POST(self):
        parsed = urlparse(self.path)
        if parsed.path == "/api/auth/login":
            data = self.read_json()
            if data is None:
                return self.error(400, "INVALID_JSON", "Invalid JSON body")
            with db() as con:
                row = con.execute(
                    "SELECT * FROM users WHERE email=? AND active=1",
                    (str(data.get("email", "")).strip().lower(),),
                ).fetchone()
            if not row or not verify_password(str(data.get("password", "")), row["password_hash"]):
                return self.error(401, "BAD_CREDENTIALS", "Invalid email or password")
            token = secrets.token_urlsafe(32)
            SESSIONS[token] = row["id"]
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header(
                "Set-Cookie",
                f"kudos_session={token}; HttpOnly; SameSite=Lax; Path=/",
            )
            body = json.dumps({"user": user_public(row)}).encode()
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            return self.wfile.write(body)
        if parsed.path == "/api/auth/logout":
            token = self.headers.get("X-Session") or self.cookies().get("kudos_session")
            SESSIONS.pop(token, None)
            return self.send_json(204, {})
        user = self.require_user()
        if not user:
            return
        if parsed.path == "/api/kudos":
            data = self.read_json()
            if data is None:
                return self.error(400, "INVALID_JSON", "Invalid JSON body")
            try:
                recipient_id = int(data.get("recipient_id"))
            except (TypeError, ValueError):
                return self.error(400, "INVALID_RECIPIENT", "recipient_id must be an integer")
            message = clean_message(data.get("message"))
            if not (3 <= len(message) <= 500):
                return self.error(400, "INVALID_MESSAGE", "Message must be 3-500 characters")
            if recipient_id == user["id"]:
                return self.error(400, "SELF_KUDOS", "You cannot give kudos to yourself")
            now = time.time()
            recent = [t for t in RATE_LIMIT.get(user["id"], []) if now - t < 60]
            if len(recent) >= 10:
                return self.error(429, "RATE_LIMITED", "Too many submissions; try again shortly")
            with db() as con:
                con.execute("BEGIN IMMEDIATE")
                recipient = con.execute(
                    "SELECT id FROM users WHERE id=? AND active=1", (recipient_id,)
                ).fetchone()
                if not recipient:
                    return self.error(400, "UNKNOWN_RECIPIENT", "Recipient not found or inactive")
                dup = con.execute(
                    """SELECT 1 FROM kudos WHERE sender_id=? AND recipient_id=? AND message=?
                       AND created_at >= datetime('now', '-60 seconds')""",
                    (user["id"], recipient_id, message),
                ).fetchone()
                if dup:
                    return self.error(409, "DUPLICATE_KUDOS", "Duplicate kudos within 60 seconds")
                cur = con.execute(
                    "INSERT INTO kudos (sender_id, recipient_id, message) VALUES (?,?,?)",
                    (user["id"], recipient_id, message),
                )
                con.commit()
                new_id = cur.lastrowid
            RATE_LIMIT[user["id"]] = recent + [now]
            return self.send_json(201, {"kudos": {
                "id": new_id, "sender_id": user["id"], "recipient_id": recipient_id,
                "message": message, "is_visible": True,
            }})
        self.error(404, "NOT_FOUND", "Unknown endpoint")

    def do_PATCH(self):
        user = self.require_user(admin=True)
        if not user:
            return
        path = urlparse(self.path).path
        m = re.fullmatch(r"/api/kudos/(\d+)/moderate", path)
        if not m:
            return self.error(404, "NOT_FOUND", "Unknown endpoint")
        data = self.read_json()
        if data is None:
            return self.error(400, "INVALID_JSON", "Invalid JSON body")
        visible = data.get("is_visible")
        reason = clean_message(data.get("reason", ""))
        if not isinstance(visible, bool) or not reason:
            return self.error(400, "INVALID_MODERATION", "is_visible boolean and reason required")
        with db() as con:
            cur = con.execute(
                """UPDATE kudos SET is_visible=?, moderated_by=?, moderated_at=datetime('now'),
                   reason_for_moderation=? WHERE id=? AND deleted_at IS NULL""",
                (1 if visible else 0, user["id"], reason, int(m.group(1))),
            )
            if cur.rowcount == 0:
                return self.error(404, "NOT_FOUND", "Kudos not found")
        return self.send_json(200, {"moderated": True, "is_visible": visible})

    def do_DELETE(self):
        user = self.require_user(admin=True)
        if not user:
            return
        m = re.fullmatch(r"/api/kudos/(\d+)", urlparse(self.path).path)
        if not m:
            return self.error(404, "NOT_FOUND", "Unknown endpoint")
        with db() as con:
            cur = con.execute(
                "UPDATE kudos SET is_visible=0, deleted_at=datetime('now') WHERE id=? AND deleted_at IS NULL",
                (int(m.group(1)),),
            )
            if cur.rowcount == 0:
                return self.error(404, "NOT_FOUND", "Kudos not found")
        return self.send_json(200, {"deleted": True})

    def serve_index(self):
        body = open("public/index.html", "rb").read()
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def serve_static(self, path):
        name = os.path.basename(path)
        file_path = os.path.join("public", name)
        if not os.path.isfile(file_path):
            return self.error(404, "NOT_FOUND", "File not found")
        ctype = "text/css" if name.endswith(".css") else "application/javascript"
        body = open(file_path, "rb").read()
        self.send_response(200)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)


if __name__ == "__main__":
    init_db()
    port = int(os.environ.get("PORT", "8080"))
    print(f"Kudos server listening on http://127.0.0.1:{port}", flush=True)
    ThreadingHTTPServer(("127.0.0.1", port), Handler).serve_forever()
