"""Adapt trusted Cloudflare service requests to the existing review handler."""

import base64
import gzip
import io
import json
import re
from email.message import Message
from types import SimpleNamespace
from urllib.parse import urlsplit

from web import ReviewHandler


def pack_database(path):
    return base64.b64encode(gzip.compress(path.read_bytes())).decode("ascii")


def unpack_database(path, payload):
    path.write_bytes(gzip.decompress(base64.b64decode(payload, validate=True)))


class CloudHandler(ReviewHandler):
    def __init__(self, server, method, target, headers, body):
        self.server = server
        self.client_address = ("127.0.0.1", 0)
        self.path = target
        self.headers = Message()
        for name, value in headers.items():
            if name.lower() not in {"host", "origin", "content-length"}:
                self.headers[name] = value
        # The adapter has already checked the browser's actual Origin. The
        # original handler keeps its loopback-only contract for local callers.
        self.headers["Host"] = "127.0.0.1:8765"
        self.headers["Origin"] = "http://127.0.0.1:8765"
        self.headers["Content-Length"] = str(len(body))
        self.rfile = io.BytesIO(body)
        self.wfile = io.BytesIO()
        self.response_headers = {}
        if method == "GET":
            self.do_GET()
        else:
            self.do_POST()

    def send_response(self, code, message=None):
        self.status = code

    def send_header(self, name, value):
        self.response_headers[name] = value

    def end_headers(self):
        pass


def render_request(db, inputs, pipeline_root, method, url, headers, body, *, prefix=""):
    parts = urlsplit(url)
    origin = f"{parts.scheme}://{parts.netloc}"
    supplied = {key.lower(): value for key, value in headers.items()}
    if method not in {"GET", "POST"}:
        return 405, {"Allow": "GET, POST"}, b"Method not allowed"
    if method == "POST" and supplied.get("origin") != origin:
        return 403, {"Cache-Control": "no-store"}, "같은 검토 화면에서 제출해 주세요.".encode()
    target = parts.path + ("?" + parts.query if parts.query else "")
    server = SimpleNamespace(
        server_port=8765, db=db,
        targets=json.loads((inputs / "targets.json").read_text(encoding="utf-8")),
        pipeline_root=pipeline_root, pipeline_inputs=inputs / "pipeline",
    )
    handler = CloudHandler(server, method, target, headers, body)
    content = handler.wfile.getvalue()
    result_headers = handler.response_headers
    if prefix:
        if result_headers.get("Content-Type", "").startswith("text/html"):
            html = content.decode("utf-8")
            html = re.sub(r'\b(href|src|action)=([\"\x27])/(?!/)',
                          lambda match: match[0][:-1] + prefix + "/", html)
            content = html.encode("utf-8")
        location = result_headers.get("Location", "")
        if location.startswith("/") and not location.startswith("//"):
            result_headers["Location"] = prefix + location
    result_headers["Content-Length"] = str(len(content))
    return handler.status, result_headers, content
