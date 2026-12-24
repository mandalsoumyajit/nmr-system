"""The local web server: Python's own, on 127.0.0.1 only.

This page can make a transmitter fire, so a web site open in the same browser must not be able to reach it: requests must
name this computer as their host (against DNS rebinding), and a POST must carry the page's own header, which another site's
script cannot send without a permission this server never gives."""

from __future__ import annotations

import json
import mimetypes
import pathlib
import re
import urllib.parse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any

from .session import EXPERIMENTS, Refused, Session

STATIC = pathlib.Path(__file__).resolve().parent / "static"
HEADER = "X-NMR-UI"
MAX_BODY = 1 << 16


class Server(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = False                     # on Windows it would let two servers share the port, and the AD3

    def __init__(self, session: Session, port: int = 8397):
        self.session = session
        super().__init__(("127.0.0.1", port), Handler)

    @property
    def url(self) -> str:
        return f"http://127.0.0.1:{self.server_address[1]}/"


class Handler(BaseHTTPRequestHandler):
    server: Server
    protocol_version = "HTTP/1.1"

    def log_message(self, *a: Any) -> None:
        pass

    def _send(self, code: int, body: bytes, kind: str, extra: dict | None = None) -> None:
        self.send_response(code)
        self.send_header("Content-Type", kind)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Content-Security-Policy", "default-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data:; frame-ancestors 'none'")
        for k, val in (extra or {}).items():
            self.send_header(k, val)
        self.end_headers()
        self.wfile.write(body)

    def _json(self, x: Any, code: int = 200) -> None:
        self._send(code, json.dumps(x, allow_nan=False).encode(), "application/json")

    def _local(self) -> bool:
        host = self.headers.get("Host", "")
        port = self.server.server_address[1]
        ok = {f"127.0.0.1:{port}", f"localhost:{port}"}
        origin = self.headers.get("Origin")
        return host in ok and (origin is None or origin in {f"http://{h}" for h in ok})

    def do_GET(self) -> None:
        if not self._local():
            return self._json(dict(error="only this computer may use this page"), 403)
        url = urllib.parse.urlsplit(self.path)
        q = {k: val[0] for k, val in urllib.parse.parse_qs(url.query).items()}
        s = self.server.session
        if url.path == "/api/state":
            seen = q.get("seen", "-1")
            return self._json(s.state(int(seen) if re.fullmatch(r"-?\d+", seen) else -1))
        if url.path == "/api/experiments":
            return self._json(dict(experiments=[e.describe() for e in EXPERIMENTS.values()]))
        if url.path == "/api/runs":
            return self._json(s.library.list())
        if url.path == "/api/run":
            got = s.library.view(q.get("id", ""))
            return self._json(got or dict(error="no such run"), 200 if got else 404)
        if url.path == "/api/analysis":
            return self._json(s.analyst.choices())
        if url.path == "/api/export":
            got = s.library.export(q.get("id", ""), q.get("format", ""))
            if got is None:
                return self._json(dict(error="this run cannot be saved like that"), 404)
            return self._send(200, got[0], got[2], {"Content-Disposition": f'attachment; filename="{got[1]}"'})
        if url.path == "/api/file":
            r = s.library.get(q.get("id", ""))
            f = next((f for f in r.files if f.name == q.get("name")), None) if r else None
            if f is None:
                return self._json(dict(error="no such file"), 404)
            kind = mimetypes.guess_type(f.name)[0] or "application/octet-stream"
            how = "inline" if f.suffix == ".png" and "save" not in q else "attachment"
            return self._send(200, f.read_bytes(), kind, {"Content-Disposition": f'{how}; filename="{f.name}"'})
        name = "index.html" if url.path == "/" else url.path.lstrip("/")
        f = next((f for f in STATIC.iterdir() if f.name == name), None)
        if f is None:
            return self._json(dict(error="not found"), 404)
        kind = {".js": "text/javascript", ".css": "text/css", ".html": "text/html", ".svg": "image/svg+xml"}.get(f.suffix, "application/octet-stream")
        self._send(200, f.read_bytes(), kind + "; charset=utf-8")

    def do_POST(self) -> None:
        length = self.headers.get("Content-Length", "0")
        n = int(length) if length.isdigit() else MAX_BODY + 1
        if not self._local() or self.headers.get(HEADER) != "1" or n > MAX_BODY:
            self.close_connection = True            # the body is not read
            return self._json(dict(error="refused"), 403)
        try:
            body = json.loads(self.rfile.read(n) or b"{}")
            if not isinstance(body, dict):
                raise ValueError
            values = body.get("values") or {}
            if not isinstance(values, dict):
                raise ValueError
        except ValueError:
            return self._json(dict(error="bad request"), 400)
        s = self.server.session
        try:
            if self.path == "/api/check":
                return self._json(s.check(body.get("experiment", ""), values))
            if self.path == "/api/start":
                s.start(body.get("experiment", ""), values, str(body.get("name", "")), str(body.get("note", "")), body.get("confirmed") is True,
                        sample=str(body.get("sample") or ""))
            elif self.path == "/api/stop":
                s.instrument.stop()
            elif self.path == "/api/speed":
                if not s.instrument.hardware:
                    s.instrument.speed = {"1": 1.0, "20": 20.0, "0": 0.0}.get(str(body.get("speed")), s.instrument.speed)
            elif self.path == "/api/load":
                s.measure_load(str(body.get("load", "")), values, body.get("confirmed") is True)
            elif self.path == "/api/cables":
                s.cables_back()
            elif self.path == "/api/trimmer":           # the simulated probe's
                if s.instrument.sim is not None and isinstance(body.get("turn"), (int, float)):
                    s.instrument.sim.trimmer = min(1.0, max(0.0, float(body["turn"])))
            elif self.path == "/api/analyse":
                ids = body.get("runs")
                try:
                    s.analyst.start(str(body.get("kind", "")), ids if isinstance(ids, list) else [], values, str(body.get("name", "")))
                except ValueError as exc:
                    raise Refused(str(exc)) from None
            else:
                return self._json(dict(error="not found"), 404)
            return self._json(dict(ok=True))
        except Refused as exc:
            return self._json(dict(error=str(exc)), 409)
