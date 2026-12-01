"""Booth server for the real OtterWorks client app.

`serve` hosts the built client-app (frontend/client-app/dist) and forwards /api/v1/* to an
api-gateway, the same job nginx does in production. `auth` stands in for auth-service with
one demo identity: it signs gateway-valid HS256 JWTs whose subject is a billing tenant id,
so the gateway forwards X-User-ID to legacy-billing exactly as it does in production.
"""
import argparse
import base64
import hashlib
import hmac
import http.client
import json
import os
import time
import urllib.parse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

HOP = {"connection", "keep-alive", "transfer-encoding", "upgrade", "proxy-authorization", "te", "trailer"}


def b64(data):
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode()


def sign(secret, claims):
    head = b64(json.dumps({"alg": "HS256", "typ": "JWT"}).encode())
    body = b64(json.dumps(claims).encode())
    sig = hmac.new(secret.encode(), f"{head}.{body}".encode(), hashlib.sha256).digest()
    return f"{head}.{body}.{b64(sig)}"


def auth_handler(secret, tenant, email, name):
    profile = {"id": tenant, "email": email, "displayName": name}

    class Auth(BaseHTTPRequestHandler):
        def reply(self, code, body=None):
            data = json.dumps(body).encode() if body is not None else b""
            self.send_response(code)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def tokens(self):
            now = int(time.time())
            claims = {"sub": tenant, "email": email, "role": "user", "iat": now, "exp": now + 12 * 3600}
            return {"accessToken": sign(secret, claims), "refreshToken": sign(secret, {**claims, "typ": "refresh"}),
                    "expiresAt": (now + 12 * 3600) * 1000}

        def do_POST(self):
            self.rfile.read(int(self.headers.get("Content-Length") or 0))
            path = urllib.parse.urlparse(self.path).path
            if path in ("/api/v1/auth/login", "/api/v1/auth/register", "/api/v1/auth/refresh"):
                return self.reply(200, self.tokens())
            if path == "/api/v1/auth/logout":
                return self.reply(204)
            self.reply(404, {"error": "not found"})

        def do_GET(self):
            if urllib.parse.urlparse(self.path).path == "/api/v1/auth/profile":
                return self.reply(200, profile)
            self.reply(404, {"error": "not found"})

        def log_message(self, *args):
            pass

    return Auth


def serve_handler(dist, gateway, label):
    gw = urllib.parse.urlparse(gateway)
    ribbon = (f'<div style="position:fixed;bottom:12px;right:12px;z-index:9999;padding:6px 12px;border-radius:6px;'
              f'background:#111827;color:#fff;font:600 13px/1.2 system-ui,sans-serif">Billing data: {label}</div>')

    class Serve(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"

        def proxy(self):
            length = int(self.headers.get("Content-Length") or 0)
            body = self.rfile.read(length) if length else None
            conn = http.client.HTTPConnection(gw.hostname, gw.port, timeout=60)
            headers = {k: v for k, v in self.headers.items() if k.lower() not in HOP | {"host"}}
            conn.request(self.command, self.path, body=body, headers=headers)
            resp = conn.getresponse()
            data = resp.read()
            self.send_response(resp.status)
            for k, v in resp.getheaders():
                if k.lower() not in HOP | {"content-length"}:
                    self.send_header(k, v)
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def static(self):
            path = urllib.parse.urlparse(self.path).path
            file = os.path.normpath(os.path.join(dist, path.lstrip("/")))
            if not file.startswith(dist) or not os.path.isfile(file):
                file = os.path.join(dist, "index.html")
            with open(file, "rb") as f:
                data = f.read()
            if file.endswith("index.html"):
                data = data.replace(b"</body>", ribbon.encode() + b"</body>")
            types = {".js": "text/javascript", ".css": "text/css", ".html": "text/html; charset=utf-8",
                     ".svg": "image/svg+xml", ".png": "image/png", ".ico": "image/x-icon", ".json": "application/json",
                     ".woff2": "font/woff2", ".webmanifest": "application/manifest+json"}
            self.send_response(200)
            self.send_header("Content-Type", types.get(os.path.splitext(file)[1], "application/octet-stream"))
            self.send_header("Content-Length", str(len(data)))
            self.send_header("Cache-Control", "no-cache" if file.endswith(".html") else "public, max-age=3600")
            self.end_headers()
            self.wfile.write(data)

        def handle_any(self):
            if self.path.startswith("/api/"):
                try:
                    return self.proxy()
                except OSError:
                    self.send_error(502)
                    return
            self.static()

        do_GET = do_POST = do_PUT = do_PATCH = do_DELETE = handle_any

        def log_message(self, *args):
            pass

    return Serve


def main():
    p = argparse.ArgumentParser()
    p.add_argument("role", choices=["serve", "auth"])
    p.add_argument("--port", type=int, required=True)
    p.add_argument("--bind", default="127.0.0.1")
    p.add_argument("--dist")
    p.add_argument("--gateway")
    p.add_argument("--label", default="")
    p.add_argument("--tenant", default="a0000000-0000-0000-0000-000000000001")
    p.add_argument("--email", default="booth@otterworks.dev")
    p.add_argument("--name", default="OtterWorks Admin")
    a = p.parse_args()
    if a.role == "auth":
        handler = auth_handler(os.environ["JWT_SECRET"], a.tenant, a.email, a.name)
    else:
        handler = serve_handler(os.path.abspath(a.dist), a.gateway, a.label)
    ThreadingHTTPServer((a.bind, a.port), handler).serve_forever()


if __name__ == "__main__":
    main()
