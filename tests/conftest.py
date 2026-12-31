import threading
from pathlib import Path
from urllib.parse import parse_qsl, unquote, urlsplit
from dataclasses import dataclass, field
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest


def pytest_addoption(parser):
    parser.addoption("--live", action="store_true", help="also run the tests that call the real sources")


def pytest_configure(config):
    config.addinivalue_line("markers", "live: calls the real sources")


def pytest_collection_modifyitems(config, items):
    if config.getoption("--live"):
        return
    skip = pytest.mark.skip(reason="needs --live")
    for item in items:
        if "live" in item.keywords:
            item.add_marker(skip)


@dataclass
class Route:
    body: bytes = b""
    status: int = 200
    headers: dict = field(default_factory=dict)
    ranges: bool = True
    chunk_size: int = 0
    chunk_delay: float = 0.0
    responses: list = field(default_factory=list)
    handler: object = None
    drops: int = 0
    drop_after: int = 0


class LocalServer:
    def __init__(self):
        self.routes = {}
        self.requests = []
        handler = self._handler()
        self.httpd = ThreadingHTTPServer(("127.0.0.1", 0), handler)
        self.httpd.daemon_threads = True
        self.thread = threading.Thread(target=self.httpd.serve_forever, daemon=True)

    @property
    def url(self):
        return f"http://127.0.0.1:{self.httpd.server_port}"

    def add(self, path, body=b"", **kwargs):
        if isinstance(body, str):
            body = body.encode()
        self.routes[path] = Route(body=body, **kwargs)
        return f"{self.url}{path}"

    def data_requests(self, path):
        return [r for r in self.requests if r["path"] == path and r.get("method", "GET") == "GET"]

    def _handler(self):
        server = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass

            def do_HEAD(self):
                path = unquote(urlsplit(self.path).path)
                server.requests.append({"path": path, "full_path": self.path, "method": "HEAD", "headers": dict(self.headers)})
                route = server.routes.get(path)
                self.send_response(404 if route is None else 200)
                self.send_header("Content-Length", "0" if route is None else str(len(route.body)))
                self.end_headers()

            def do_GET(self):
                parts = urlsplit(self.path)
                path = unquote(parts.path)
                query = dict(parse_qsl(parts.query))
                server.requests.append(
                    {"path": path, "full_path": self.path, "query": query, "headers": dict(self.headers)}
                )
                route = server.routes.get(path)
                if route is not None and route.handler is not None:
                    wants_headers = "headers" in route.handler.__code__.co_varnames
                    answer = route.handler(query, self.headers) if wants_headers else route.handler(query)
                    status, body, headers = (answer + ({},))[:3] if isinstance(answer, tuple) else (200, answer, {})
                    body = body.encode() if isinstance(body, str) else body
                    self.send_response(status)
                    headers = {"Content-Length": str(len(body))} | headers
                    for key, value in headers.items():
                        self.send_header(key, value)
                    self.end_headers()
                    self.wfile.write(body)
                    return
                if route is None:
                    self.send_response(404)
                    self.send_header("Content-Length", "0")
                    self.end_headers()
                    return
                status, headers = route.status, dict(route.headers)
                if route.responses:
                    status, headers = route.responses.pop(0)
                if status != 200:
                    self.send_response(status)
                    for key, value in headers.items():
                        self.send_header(key, value)
                    self.send_header("Content-Length", "0")
                    self.end_headers()
                    return
                body = route.body
                range_header = self.headers.get("Range")
                if route.ranges and range_header and range_header.startswith("bytes="):
                    start = int(range_header[6:].split("-", 1)[0])
                    if start >= len(body):
                        self.send_response(416)
                        self.send_header("Content-Length", "0")
                        self.end_headers()
                        return
                    self.send_response(206)
                    self.send_header("Content-Range", f"bytes {start}-{len(body) - 1}/{len(body)}")
                    body = body[start:]
                else:
                    self.send_response(200)
                for key, value in headers.items():
                    self.send_header(key, value)
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self._write(body, route)

            def _write(self, body, route):
                import time

                if route.drops:
                    route.drops -= 1
                    self.wfile.write(body[: route.drop_after])
                    self.wfile.flush()
                    self.close_connection = True
                    return
                if not route.chunk_size:
                    self.wfile.write(body)
                    return
                for start in range(0, len(body), route.chunk_size):
                    try:
                        self.wfile.write(body[start : start + route.chunk_size])
                        self.wfile.flush()
                    except (BrokenPipeError, ConnectionResetError):
                        return
                    time.sleep(route.chunk_delay)

        return Handler

    def start(self):
        self.thread.start()

    def stop(self):
        self.httpd.shutdown()
        self.httpd.server_close()


DATA = Path(__file__).parent / "data"


def saved(name, server=None):
    text = (DATA / name).read_text()
    if server is not None:
        text = text.replace("https://ftp.ncbi.nlm.nih.gov", f"{server.url}/ncbi-ftp")
        text = text.replace("ftp.sra.ebi.ac.uk/", f"{server.url}/ena-ftp/")
    return text


@pytest.fixture
def server():
    local = LocalServer()
    local.start()
    yield local
    local.stop()
