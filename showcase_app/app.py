#!/usr/bin/env python3
"""Loopback-only interactive SYNTHETIC portfolio. No external services."""
from __future__ import annotations

import argparse
import json
import socket
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, unquote, urlsplit

from core import APIError, Download, ShowcaseService

BODY_LIMIT = 4096
LOCAL_HOSTS = {"127.0.0.1", "localhost"}
STATIC_FILES = {"/": "index.html", "/index.html": "index.html", "/styles.css": "styles.css", "/app.js": "app.js"}


def parse_target(target: str) -> tuple[str, dict[str, str]]:
    if len(target) > 4096:
        raise APIError(400, "Request target is too long")
    try:
        split = urlsplit(target)
        path = unquote(split.path, errors="strict")
    except (ValueError, UnicodeError):
        raise APIError(400, "Invalid request target") from None
    if split.scheme or split.netloc or split.fragment:
        raise APIError(400, "Invalid request target")
    if not path.startswith("/") or "\\" in path or "\x00" in path or "%" in path or any(part in {".", ".."} for part in path.split("/")):
        raise APIError(400, "Invalid request path")
    if len(split.query) > 2000:
        raise APIError(400, "Query is too long")
    try:
        values = parse_qs(split.query, keep_blank_values=True, strict_parsing=True, max_num_fields=8)
    except ValueError:
        raise APIError(400, "Invalid query") from None
    if any(len(items) != 1 for items in values.values()):
        raise APIError(400, "Duplicate query parameters are not supported")
    return path, {key: items[0] for key, items in values.items()}


def validate_local_headers(headers, port: int, allow_document_navigation: bool = False) -> None:
    hosts = headers.get_all("Host", [])
    if len(hosts) != 1:
        raise APIError(403, "A local Host header is required")
    host = hosts[0]
    try:
        split = urlsplit("http://" + host)
        if split.hostname not in LOCAL_HOSTS or split.username or split.password or split.path or split.query or split.fragment or split.port not in {None, port} or host.strip() != host:
            raise ValueError
    except (ValueError, TypeError):
        raise APIError(403, "Only the local showcase host is allowed") from None
    origins = headers.get_all("Origin", [])
    if len(origins) > 1:
        raise APIError(403, "Invalid Origin")
    if origins:
        try:
            origin = urlsplit(origins[0])
            origin_port = origin.port if origin.port is not None else 80
            if origin.scheme != "http" or origin.hostname not in LOCAL_HOSTS or origin.username or origin.password or origin.path not in {"", "/"} or origin.query or origin.fragment or origin_port != port:
                raise ValueError
        except (ValueError, TypeError):
            raise APIError(403, "Only the local showcase origin is allowed") from None
    if headers.get("Sec-Fetch-Site") == "cross-site" and not allow_document_navigation:
        raise APIError(403, "Cross-site requests are not supported")


class ShowcaseHTTPServer(ThreadingHTTPServer):
    daemon_threads = True
    request_queue_size = 8

    def __init__(self, port: int, portfolio_root: Path):
        self.service = ShowcaseService(portfolio_root)
        self.static_root = (portfolio_root / "showcase_app" / "static").resolve()
        super().__init__(("127.0.0.1", port), ShowcaseHandler)


class ShowcaseHandler(BaseHTTPRequestHandler):
    server_version = "SyntheticShowcase/1.0"
    sys_version = ""

    def __getattr__(self, name):
        if name.startswith("do_"):
            return self._unsupported
        raise AttributeError(name)

    def setup(self):
        super().setup()
        self.connection.settimeout(5)

    def log_message(self, format, *args):
        # Request URLs and bodies are not persisted or logged.
        return

    def _send(self, status: int, body: bytes, content_type: str, filename: str | None = None, inline: bool = False) -> None:
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        policy = "default-src 'self'; script-src 'self'; style-src 'self'; img-src 'self' data:; connect-src 'self'; object-src 'none'; base-uri 'none'; frame-ancestors 'none'; form-action 'none'"
        if content_type == "application/pdf":
            policy = "default-src 'none'; base-uri 'none'; frame-ancestors 'self'; form-action 'none'"
        self.send_header("Content-Security-Policy", policy)
        if filename:
            self.send_header("Content-Disposition", ("inline" if inline else "attachment") + '; filename="' + filename + '"')
        self.end_headers()
        try:
            self.wfile.write(body)
        except (BrokenPipeError, ConnectionResetError):
            # A timed-out UI may reconnect and safely rerun the same fixture.
            pass

    def _json(self, status: int, payload: dict) -> None:
        self._send(status, json.dumps(payload, ensure_ascii=False, allow_nan=False, separators=(",", ":")).encode("utf-8"), "application/json; charset=utf-8")

    def _download(self, item: Download) -> None:
        self._send(200, item.data, item.content_type, item.filename, item.inline)

    def _guard(self, allow_document_navigation: bool = False) -> None:
        validate_local_headers(self.headers, self.server.server_port, allow_document_navigation)

    def _handle_error(self, exc: Exception) -> None:
        if isinstance(exc, APIError):
            self._json(exc.status, exc.payload())
        else:
            # Never return stack traces, host paths or exception contents.
            self._json(500, {"error": "Internal synthetic showcase error"})

    def do_GET(self):
        try:
            path, query = parse_target(self.path)
            # A user can open the public synthetic index from another page or
            # the browser extension. API reads and every POST retain the strict
            # cross-site guard; an external Origin is never exempted.
            document_navigation = path in STATIC_FILES and self.headers.get("Sec-Fetch-Mode") == "navigate" and self.headers.get("Sec-Fetch-Dest") == "document"
            self._guard(document_navigation)
            if path in STATIC_FILES:
                if query:
                    raise APIError(400, "Static files do not accept query parameters")
                target = self.server.service.repository._safe_path("showcase_app/static/" + STATIC_FILES[path])
                content_type = {".html": "text/html; charset=utf-8", ".css": "text/css; charset=utf-8", ".js": "text/javascript; charset=utf-8"}[target.suffix]
                self._send(200, target.read_bytes(), content_type)
            elif path == "/api/routing/export":
                self._download(self.server.service.get_export(query))
            elif path.startswith("/files/"):
                if query:
                    raise APIError(400, "Downloads do not accept query parameters")
                self._download(self.server.service.repository.download(path.removeprefix("/files/")))
            else:
                self._json(200, self.server.service.get_json(path, query))
        except Exception as exc:
            self._handle_error(exc)

    def _body(self) -> dict:
        if self.headers.get("Transfer-Encoding"):
            raise APIError(400, "Transfer-Encoding is not supported")
        content_types = self.headers.get_all("Content-Type", [])
        if len(content_types) != 1 or content_types[0].lower().replace(" ", "") not in {"application/json", "application/json;charset=utf-8"}:
            raise APIError(415, "Content-Type must be application/json")
        lengths = self.headers.get_all("Content-Length", [])
        if len(lengths) != 1 or not re_unsigned_integer(lengths[0]):
            raise APIError(400, "A valid Content-Length is required")
        length = int(lengths[0])
        if length > BODY_LIMIT:
            self.close_connection = True
            raise APIError(413, "Request body exceeds the local demo limit")
        try:
            body = self.rfile.read(length)
        except socket.timeout:
            raise APIError(400, "Incomplete request body") from None
        if len(body) != length:
            raise APIError(400, "Incomplete request body")
        try:
            result = json.loads(body.decode("utf-8"), object_pairs_hook=json_object, parse_constant=lambda value: (_ for _ in ()).throw(ValueError()))
        except (ValueError, UnicodeError):
            raise APIError(400, "Request body must contain valid UTF-8 JSON") from None
        if not isinstance(result, dict):
            raise APIError(400, "Request body must be a JSON object")
        return result

    def do_POST(self):
        try:
            self._guard()
            path, query = parse_target(self.path)
            if query:
                raise APIError(400, "POST endpoints do not accept query parameters")
            payload = self._body()
            self._json(200, self.server.service.post_json(path, payload))
        except Exception as exc:
            self._handle_error(exc)

    def _unsupported(self):
        try:
            self._guard()
            raise APIError(405, "Method not supported")
        except APIError as exc:
            self._handle_error(exc)

    do_HEAD = do_PUT = do_PATCH = do_DELETE = do_OPTIONS = _unsupported


def re_unsigned_integer(value: str) -> bool:
    return bool(value) and len(value) <= 10 and value.isascii() and value.isdecimal()


def json_object(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("Duplicate JSON key")
        result[key] = value
    return result


def create_server(port: int = 8765, portfolio_root: Path | None = None) -> ShowcaseHTTPServer:
    return ShowcaseHTTPServer(port, portfolio_root or Path(__file__).resolve().parent.parent)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, default=8765)
    args = parser.parse_args()
    if not 1 <= args.port <= 65535:
        parser.error("--port must be between 1 and 65535")
    server = create_server(args.port)
    print(f"Synthetic showcase: http://127.0.0.1:{server.server_port}", flush=True)
    print("Loopback only. In-memory MOCK sessions reset when this process stops.", flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()


if __name__ == "__main__":
    main()
