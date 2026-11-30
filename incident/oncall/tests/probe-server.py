#!/usr/local/bin/python3
"""Stand-in for the JVM executable in the local kubelet probe check."""

from http.server import BaseHTTPRequestHandler, HTTPServer
import os


class Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        self.send_response(200 if self.path == "/health" else 404)
        self.end_headers()


HTTPServer(("0.0.0.0", int(os.environ["PROBE_PORT"])), Handler).serve_forever()
