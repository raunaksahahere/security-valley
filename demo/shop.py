"""A deliberately vulnerable shop for demos and tests. Never expose it to a network.

python demo/shop.py --release 1   # search injection, order IDOR, reflected XSS
python demo/shop.py --release 2   # the search injection is fixed
python demo/shop.py --release 3   # a refactor brings the search injection back
python demo/shop.py --release 4   # adds sign-in, an admin export any customer can read,
                                  # and a slow report page that only looks injectable
python demo/shop.py --release 5   # no changes: shows what memory saves on a repeat
python demo/shop.py --release 6   # adds a gift card template injection, a file download
                                  # path traversal and an open redirect
python demo/shop.py --release 7   # the template injection and the traversal are fixed
python demo/shop.py --release 8   # a template refactor brings the template injection back

Releases 6 to 8 are optional. Releases 1 to 5 never serve /card, /files or /go.
"""

import argparse
import hashlib
import html
import json
import posixpath
import re
import sqlite3
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlsplit


SCHEMA = """
CREATE TABLE products (id INTEGER PRIMARY KEY, name TEXT, price INTEGER);
CREATE TABLE users (id INTEGER PRIMARY KEY, email TEXT, role TEXT);
CREATE TABLE orders (id INTEGER PRIMARY KEY, email TEXT, item TEXT);
INSERT INTO products VALUES (1, 'Clay cup', 120), (2, 'Jute bag', 340), (3, 'Cotton scarf', 560);
INSERT INTO users VALUES (1, 'admin@shop.test', 'admin'), (2, 'asha@shop.test', 'customer');
INSERT INTO orders VALUES (1, 'asha@shop.test', 'Jute bag'), (2, 'ravi@shop.test', 'Clay cup');
"""

HOME = """<h1>Para Shop</h1><ul>
<li><a href="/search?q=cup">Search products</a> (GET /search?q=)</li>
<li><a href="/orders/1">Your order</a> (GET /orders/ID)</li>
<li><a href="/greet?name=Asha">Greeting</a> (GET /greet?name=)</li>
<li><a href="/product?id=1">Product</a> (GET /product?id=)</li></ul>"""

# From release 4. The demo account is invented, like everything in this shop.
HOME_4 = """<h1>Para Shop</h1><ul>
<li><a href="/search?q=cup">Search products</a> (GET /search?q=)</li>
<li><a href="/orders/1">Your order</a> (GET /orders/ID)</li>
<li><a href="/greet?name=Asha">Greeting</a> (GET /greet?name=)</li>
<li><a href="/product?id=1">Product</a> (GET /product?id=)</li>
<li><a href="/report?id=1">Sales report</a> (GET /report?id=)</li>
<li>Sign in (GET /login?email=&amp;password=).
Demo customer: asha@shop.test, password asha-demo</li>
<li>Staff only: <a href="/admin/export">customer export</a> (GET /admin/export)</li></ul>"""

# From release 6.
HOME_6_EXTRA = """<li><a href="/card?msg=Hello">Gift card</a> (GET /card?msg=)</li>
<li><a href="/files?name=logo.txt">Downloads</a> (GET /files?name=)</li>
<li><a href="/go?next=/">Continue</a> (GET /go?next=)</li>"""

# An in-memory stand-in for a disk. The file routes never touch the real file system.
FILES = {
    "static/logo.txt": "Para Shop logo",
    "static/terms.txt": "Para Shop terms of sale",
    "config/shop.env": "para-shop internal config (invented, holds no secrets)",
}

# A toy renderer: it only multiplies two small numbers. It never evaluates code.
_CARD_MATH = re.compile(r"\{\{\s*(\d{1,6})\s*\*\s*(\d{1,6})\s*\}\}")

PASSWORDS = {"asha@shop.test": "asha-demo", "admin@shop.test": "admin-demo-7f3k"}


def session_for(email: str) -> str:
    return hashlib.sha256(f"para-shop:{email}".encode()).hexdigest()[:24]


SESSIONS = {session_for(email): email for email in PASSWORDS}


class Shop(BaseHTTPRequestHandler):
    release = 1

    def _send(self, status: int, body: str, kind: str = "text/html") -> None:
        data = body.encode()
        self.send_response(status)
        self.send_header("Content-Type", f"{kind}; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def _json(self, status: int, value: object) -> None:
        self._send(status, json.dumps(value), "application/json")

    def do_GET(self) -> None:
        url = urlsplit(self.path)
        query = {key: values[0] for key, values in parse_qs(url.query).items()}
        db = sqlite3.connect(":memory:")
        db.executescript(SCHEMA)
        try:
            self._route(url.path, query, db)
        except sqlite3.Error as e:
            self._json(500, {"error": str(e)})
        finally:
            db.close()

    def _route(self, path: str, query: dict[str, str], db: sqlite3.Connection) -> None:  # noqa: PLR0912
        if path == "/":
            self._send(200, self._home())
        elif self.release >= 6 and path in ("/card", "/files", "/go"):
            self._route_6(path, query)
        elif self.release >= 4 and path == "/login":
            email = query.get("email", "")
            if PASSWORDS.get(email) != query.get("password"):
                self._json(401, {"error": "wrong email or password"})
                return
            self.send_response(200)
            self.send_header("Set-Cookie", f"session={session_for(email)}; HttpOnly; Path=/")
            self.send_header("Content-Type", "application/json")
            self.end_headers()
            self.wfile.write(json.dumps({"signed_in": email}).encode())
        elif self.release >= 4 and path == "/admin/export":
            cookie = self.headers.get("Cookie", "")
            token = cookie.partition("session=")[2].split(";")[0].strip()
            # Vulnerable on purpose: any signed-in customer passes. It never checks the role.
            if token not in SESSIONS:
                self._json(401, {"error": "sign in first"})
                return
            rows = db.execute("SELECT id, email, role FROM users").fetchall()
            self._json(200, {"customers": rows})
        elif self.release >= 4 and path == "/report":
            # Safe, but slow and noisy: a dead end that costs a scanner time.
            time.sleep(1.5)
            report = query.get("id", "")
            if not report.isdigit():
                self._json(500, {"error": f"report engine: could not parse id near '{report}'"})
                return
            row = db.execute("SELECT COUNT(*) FROM orders WHERE id <= ?", (report,)).fetchone()
            self._json(200, {"report": int(report), "orders": row[0]})
        elif path == "/search":
            term = query.get("q", "")
            if self.release == 2:
                sql = "SELECT name, price FROM products WHERE name LIKE ?"
                rows = db.execute(sql, (f"%{term}%",)).fetchall()
            else:  # vulnerable on purpose
                sql = f"SELECT name, price FROM products WHERE name LIKE '%{term}%'"
                rows = db.execute(sql).fetchall()
            self._json(200, rows)
        elif path.startswith("/orders/"):  # vulnerable on purpose: no ownership check
            order = path.removeprefix("/orders/")
            row = db.execute("SELECT * FROM orders WHERE id = ?", (order,)).fetchone()
            self._json(200 if row else 404, row or {"error": "not found"})
        elif path == "/greet":  # vulnerable on purpose: not escaped
            self._send(200, f"<p>Hello {query.get('name', 'friend')}</p>")
        elif path == "/product":  # safe: a dead end for an injection test
            sql = "SELECT name, price FROM products WHERE id = ?"
            row = db.execute(sql, (query.get("id", ""),)).fetchone()
            self._json(200 if row else 404, row or {"error": html.escape("not found")})
        else:
            self._json(404, {"error": "not found"})

    def _home(self) -> str:
        home = HOME_4 if self.release >= 4 else HOME
        return home.replace("</ul>", HOME_6_EXTRA + "</ul>") if self.release >= 6 else home

    def _route_6(self, path: str, query: dict[str, str]) -> None:
        if path == "/card":
            message = query.get("msg", "")
            if self.release == 7:  # fixed: shown as plain text, braces and all
                self._send(200, f"<p>{html.escape(message)}</p>")
                return
            # Vulnerable on purpose: the message is treated as a template.
            rendered = _CARD_MATH.sub(lambda m: str(int(m[1]) * int(m[2])), message)
            self._send(200, f"<p>{rendered}</p>")
        elif path == "/files":
            name = posixpath.normpath("static/" + query.get("name", ""))
            if self.release >= 7 and not name.startswith("static/"):
                self._json(403, {"error": "forbidden"})  # fixed: only static/ is served
            elif name in FILES:  # vulnerable on purpose from release 6: ../ climbs out of static/
                self._send(200, FILES[name], "text/plain")
            else:
                self._json(404, {"error": "not found"})
        else:  # /go: open redirect on purpose in every release that has it
            target = query.get("next", "/")
            self.send_response(302)
            self.send_header("Location", target)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            shown = html.escape(target)
            body = f'Redirecting to <a href="{shown}">{shown}</a>'.encode()
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

    def log_message(self, *_args: object) -> None:
        pass


def make_server(port: int, release: int, host: str = "127.0.0.1") -> ThreadingHTTPServer:
    handler = type("Release", (Shop,), {"release": release})
    return ThreadingHTTPServer((host, port), handler)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Deliberately vulnerable demo shop")
    parser.add_argument("--release", type=int, choices=(1, 2, 3, 4, 5, 6, 7, 8), default=1)
    parser.add_argument("--port", type=int, default=5001)
    # A scan runs in a Docker container, which reaches this computer at the bridge address
    # (172.17.0.1 by default), not at 127.0.0.1. The bridge is not reachable from the network.
    parser.add_argument(
        "--host", default="127.0.0.1", help="address to listen on (172.17.0.1 for a scan)"
    )
    options = parser.parse_args()
    print(f"Para Shop release {options.release} on http://{options.host}:{options.port}")
    make_server(options.port, options.release, options.host).serve_forever()
