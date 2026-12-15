"""Frontend process. Serves the UI and attaches the local API token server-side."""

from __future__ import annotations

import argparse
import os
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.error import URLError
from urllib.request import Request, urlopen

ROOT = Path(__file__).resolve().parents[1]


def token() -> str:
    env = os.environ.get("ZENOLITH_API_TOKEN", "").strip()
    if env:
        return env
    path = os.environ.get("ZENOLITH_API_TOKEN_FILE", "").strip()
    if path and Path(path).is_file():
        return Path(path).read_text(encoding="utf-8").strip()
    return ""


def build_handler(dist: Path, api: str):
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, fmt, *args):
            return

        def _proxy(self) -> None:
            length = int(self.headers.get("Content-Length") or 0)
            body = self.rfile.read(length) if length else None
            request = Request(api + self.path, data=body, method=self.command)
            request.add_header("Authorization", f"Bearer {token()}")
            content_type = self.headers.get("Content-Type")
            if content_type:
                request.add_header("Content-Type", content_type)
            try:
                with urlopen(request, timeout=60) as response:
                    payload = response.read()
                    self.send_response(response.status)
                    self.send_header("Content-Type", response.headers.get("Content-Type", "application/json"))
                    self.send_header("Content-Length", str(len(payload)))
                    self.end_headers()
                    self.wfile.write(payload)
            except URLError as exc:
                message = str(exc).encode("utf-8")
                self.send_response(502)
                self.send_header("Content-Length", str(len(message)))
                self.end_headers()
                self.wfile.write(message)

        def _file(self) -> None:
            relative = self.path.split("?", 1)[0].lstrip("/") or "index.html"
            target = (dist / relative).resolve()
            try:
                target.relative_to(dist.resolve())
            except ValueError:
                self.send_error(403)
                return
            if not target.is_file():
                target = dist / "index.html"
            if not target.is_file():
                self.send_error(404)
                return
            data = target.read_bytes()
            self.send_response(200)
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def do_GET(self):
            if self.path.startswith("/api"):
                self._proxy()
            else:
                self._file()

        def do_POST(self):
            if self.path.startswith("/api"):
                self._proxy()
            else:
                self.send_error(404)

        def do_PATCH(self):
            self.do_POST()

        def do_DELETE(self):
            self.do_POST()

    return Handler


def main() -> None:
    import sys

    sys.path.insert(0, str(ROOT / "backend"))
    from app.home import assert_background_session

    assert_background_session()
    parser = argparse.ArgumentParser()
    parser.add_argument("--dist", default=str(ROOT / "frontend" / "dist"))
    parser.add_argument("--port", type=int, default=5173)
    parser.add_argument("--api", default="http://127.0.0.1:8787")
    args = parser.parse_args()
    dist = Path(args.dist).resolve()
    server = ThreadingHTTPServer(("127.0.0.1", args.port), build_handler(dist, args.api.rstrip("/")))
    server.serve_forever()


if __name__ == "__main__":
    main()
