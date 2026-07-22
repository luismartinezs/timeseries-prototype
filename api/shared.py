"""Mechanical infrastructure shared by every API slice.

Channel 3 in the vertical-slice rules: DB access, the response wrapper, the
router, CORS. No business logic lives here. If a rule about *what the numbers
mean* ends up in this file, it is in the wrong place.

Slices never import each other. They import this, and they read the same DuckDB
file. That is the only coupling between them.
"""

import json
import sys
import traceback
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any, Callable
from urllib.parse import parse_qs, urlparse

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

import config  # noqa: E402  (pipeline config is shared infra, not a slice)
import query  # noqa: E402

Handler = Callable[[dict[str, list[str]]], Any]

# Slices register into this at import time.
ROUTES: dict[str, Handler] = {}


def route(path: str) -> Callable[[Handler], Handler]:
    """Register a GET handler. The slice owns its own paths."""
    def register(fn: Handler) -> Handler:
        ROUTES[path] = fn
        return fn
    return register


def db() -> Any:
    """A read-only DuckDB connection.

    The aggregator holds an exclusive write lock on the file, so a second process
    cannot open it directly. It CHECKPOINTs after every flush, which means the
    file on disk is always consistent, so we read a snapshot copy instead. Same
    trick the CLI uses; see src/query.py.
    """
    if not config.DB_PATH.exists():
        raise FileNotFoundError(
            f"No database at {config.DB_PATH}. Start the aggregator first."
        )
    return query.open_snapshot(config.DB_PATH)


def one(params: dict[str, list[str]], key: str, default: str = "") -> str:
    return params.get(key, [default])[0]


def as_int(params: dict[str, list[str]], key: str, default: int, lo: int, hi: int) -> int:
    """Query params are user input. Clamp rather than trust, and never raise."""
    try:
        return max(lo, min(hi, int(one(params, key, str(default)))))
    except (TypeError, ValueError):
        return default


class _RequestHandler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def _send(self, status: int, payload: Any) -> None:
        body = json.dumps(payload, default=str).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        # The Astro dev server runs on another port, so the browser treats this
        # as cross-origin. Local dev tool, read-only data, so a blanket allow.
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def do_OPTIONS(self) -> None:  # noqa: N802
        self.send_response(204)
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Methods", "GET, OPTIONS")
        self.send_header("Content-Length", "0")
        self.end_headers()

    def do_GET(self) -> None:  # noqa: N802
        parsed = urlparse(self.path)
        handler = ROUTES.get(parsed.path.rstrip("/") or "/")
        if handler is None:
            self._send(404, {"error": f"no route for {parsed.path}",
                             "routes": sorted(ROUTES)})
            return
        try:
            self._send(200, handler(parse_qs(parsed.query)))
        except FileNotFoundError as exc:
            # Expected before the pipeline has ever run. Not a server fault.
            self._send(503, {"error": str(exc)})
        except Exception as exc:
            traceback.print_exc()
            self._send(500, {"error": f"{type(exc).__name__}: {exc}"})

    def log_message(self, fmt: str, *args: Any) -> None:
        print(f"[api] {fmt % args}")


def serve(host: str = "127.0.0.1", port: int = 8787) -> None:
    server = ThreadingHTTPServer((host, port), _RequestHandler)
    print(f"[api] http://{host}:{port}  routes: {', '.join(sorted(ROUTES))}")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\n[api] stopping")
    finally:
        server.server_close()
