"""U+FFFD trace: isolated Unicode probes across chat transport layers.

No real chat writes, no model load. Layers: fake weights-server JSON bytes ->
companion strict UTF-8 decode -> FastAPI JSON response bytes.
"""

from __future__ import annotations

import json
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer

import pytest

from app.companion import try_local_weights
from app.runtime_grounding import intelligence_fallback_reply

SAMPLE = "ASCII ok \u2014 em dash, \u201ccurly\u201d, caf\u00e9, \u65e5\u672c, \U0001f600"


@pytest.fixture()
def fake_weights_url(monkeypatch):
    class Handler(BaseHTTPRequestHandler):
        def do_POST(self):
            length = int(self.headers.get("Content-Length", 0))
            self.rfile.read(length)
            body = json.dumps({"message": {"content": SAMPLE}}).encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *args):
            pass

    server = HTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    url = f"http://127.0.0.1:{server.server_address[1]}/api/chat"
    monkeypatch.setenv("ZENOLITH_LOCAL_WEIGHTS_URL", url)
    yield url
    server.shutdown()


def test_companion_decode_preserves_unicode(fake_weights_url):
    out = try_local_weights("sys", "user")
    assert out == SAMPLE
    assert "\ufffd" not in out


def test_backend_chat_response_bytes_are_utf8_without_fffd(client):
    response = client.post("/api/chat", json={"message": "How intelligent are you?"})
    assert response.status_code == 200
    raw = response.content
    text = raw.decode("utf-8")  # strict: raises if bytes are not valid UTF-8
    assert "\ufffd" not in text
    assert json.loads(text)["reply"] == intelligence_fallback_reply()
    assert "\u2014" in intelligence_fallback_reply()
