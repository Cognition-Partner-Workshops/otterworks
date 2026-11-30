from http.server import BaseHTTPRequestHandler, HTTPServer
import json
import threading
import unittest
from unittest.mock import patch

import jwt

from incident.oncall.load_document import document_token, run


class DocumentAuthenticationTest(unittest.TestCase):
    owner = "126831ce-819e-41b9-a1c7-b7ab7b5f3fbc"
    key = "test-only-document-signing-key"

    def test_accepts_existing_document_algorithms(self):
        for algorithm in ("HS256", "HS384"):
            token = jwt.encode({"sub": self.owner}, self.key, algorithm=algorithm)
            with self.subTest(algorithm=algorithm):
                self.assertEqual(document_token({"ONCALL_ACCESS_TOKEN": token}), token)

    def test_rejects_hs512_without_printing_token(self):
        token = jwt.encode({"sub": self.owner}, self.key, algorithm="HS512")
        with self.assertRaisesRegex(ValueError, "requires HS256 or HS384"):
            document_token({"ONCALL_ACCESS_TOKEN": token})

    def test_incomplete_fixture_credentials_fail_closed(self):
        with self.assertRaisesRegex(ValueError, "Set both"):
            document_token({"ONCALL_DOCUMENT_USER_ID": self.owner})

    def test_fixture_token_can_check_auth_without_mutating_documents(self):
        requests = []
        owner, key = self.owner, self.key

        class Handler(BaseHTTPRequestHandler):
            def do_GET(self):
                requests.append((self.path, self.headers["Authorization"]))
                token = self.headers["Authorization"].removeprefix("Bearer ")
                claims = jwt.decode(token, key, algorithms=["HS256"], options={"require": ["exp"]})
                self.send_response(404 if claims["sub"] == owner else 401)
                self.end_headers()

            def log_message(self, *_):
                pass

        token = document_token({
            "ONCALL_DOCUMENT_JWT_SECRET": self.key,
            "ONCALL_DOCUMENT_USER_ID": self.owner,
        })
        with HTTPServer(("127.0.0.1", 0), Handler) as server:
            server.timeout = 3
            thread = threading.Thread(target=server.handle_request)
            thread.start()
            try:
                run(f"http://127.0.0.1:{server.server_port}", token, False, check_auth=True)
            finally:
                thread.join(10)

        [(target, authorization)] = requests
        self.assertRegex(target, r"^/api/v1/documents/[0-9a-f-]{36}$")
        bearer = authorization.removeprefix("Bearer ")
        claims = jwt.decode(bearer, self.key, algorithms=["HS256"], options={"require": ["exp"]})
        self.assertEqual(claims["sub"], self.owner)
        self.assertEqual(claims["user_id"], self.owner)

    def test_rejects_non_loopback_and_url_components(self):
        for url in ("http://example.test:8083", "http://127.0.0.1", "http://127.0.0.1:8083?x",
                    "http://name@127.0.0.1:8083"):
            with self.subTest(url=url), self.assertRaisesRegex(ValueError, "loopback"):
                run(url, None, False, check_auth=True)

    def test_batch_renders_each_document_on_every_pass(self):
        posts, exports = [], []

        class Handler(BaseHTTPRequestHandler):
            def do_POST(self):
                body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
                posts.append((self.path, body))
                self.send_response(201)
                self.end_headers()
                self.wfile.write(json.dumps({"id": str(len(posts))}).encode())

            def do_GET(self):
                exports.append(self.path)
                self.send_response(200)
                self.end_headers()
                self.wfile.write(b"<html></html>")

            def log_message(self, *_):
                pass

        token = jwt.encode({"sub": self.owner}, self.key, algorithm="HS256")
        with HTTPServer(("127.0.0.1", 0), Handler) as server:
            thread = threading.Thread(target=server.serve_forever)
            thread.start()
            try:
                with patch.multiple("incident.oncall.load_document", DOCUMENT_COUNT=2,
                                    DOCUMENT_BYTES=1024, EXPORT_CONCURRENCY=2, EXPORT_PASSES=2):
                    run(f"http://127.0.0.1:{server.server_port}", token, False)
            finally:
                server.shutdown()
                thread.join(10)

        self.assertEqual([path for path, _ in posts], ["/api/v1/documents"] * 2)
        self.assertTrue(all(900 <= len(body["content"]) <= 1024 for _, body in posts))
        self.assertCountEqual(exports, [
            "/api/v1/documents/1/export?format=html",
            "/api/v1/documents/2/export?format=html",
        ] * 2)
