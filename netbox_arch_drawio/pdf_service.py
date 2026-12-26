"""Lightweight host-side internal HTTP service for Draw.io A3 vector PDF rendering.

Security: strictly binds ONLY to loopback/docker bridge IPs (127.0.0.1 and 172.17.0.1),
never 0.0.0.0. Zero extra Docker containers required.
"""

from __future__ import annotations

from datetime import datetime, timezone
import http.server
import json
import os
import signal
import sys
import threading
from pathlib import Path

from . import pdf_renderer as _pdf_renderer
from .pdf_renderer import DEFAULT_CHROMIUM, DEFAULT_VIEWER_JS, render_pdf_bytes

MAX_REQUEST_BYTES = 32 * 1024 * 1024
_RENDER_LOCK = threading.Lock()
_LOADED_AT = datetime.now(timezone.utc).isoformat()
_RENDERER_PATH = Path(_pdf_renderer.__file__).resolve()


class _PDFRequestHandler(http.server.BaseHTTPRequestHandler):
    def _send_json(self, status: int, payload: dict) -> None:
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):  # noqa: N802
        if self.path.rstrip("/") == "/health":
            renderer_mtime = None
            try:
                renderer_mtime = datetime.fromtimestamp(
                    _RENDERER_PATH.stat().st_mtime, tz=timezone.utc
                ).isoformat()
            except OSError:
                pass
            self._send_json(200, {
                "status": "ok",
                "service": "netbox-drawio-pdf",
                "chromium_exists": Path(DEFAULT_CHROMIUM).exists(),
                "viewer_js_exists": DEFAULT_VIEWER_JS.exists(),
                "loaded_at": _LOADED_AT,
                "renderer_mtime": renderer_mtime,
            })
            return
        self._send_json(404, {"error": "Not found"})

    def do_POST(self):  # noqa: N802
        if self.path.rstrip("/") != "/render-pdf":
            self._send_json(404, {"error": "Not found"})
            return
        try:
            content_len = int(self.headers.get("Content-Length", "0"))
        except ValueError:
            self._send_json(400, {"error": "Invalid Content-Length"})
            return
        if content_len <= 0 or content_len > MAX_REQUEST_BYTES:
            self._send_json(413, {"error": f"Payload size out of range (max {MAX_REQUEST_BYTES} bytes)"})
            return
        raw = self.rfile.read(content_len)
        try:
            data = json.loads(raw.decode("utf-8"))
        except Exception as exc:
            self._send_json(400, {"error": f"Invalid JSON: {exc}"})
            return

        drawio_xml = str(data.get("drawio_xml") or "")
        rack_svg = str(data.get("rack_svg") or "")
        title = str(data.get("title") or "网络架构图")

        try:
            with _RENDER_LOCK:
                pdf_bytes = render_pdf_bytes(drawio_xml=drawio_xml, rack_svg=rack_svg, title=title)
        except ValueError as exc:
            self._send_json(400, {"error": str(exc)})
            return
        except Exception as exc:
            print(f"[netbox-drawio-pdf] Render error: {exc}", file=sys.stderr, flush=True)
            self._send_json(500, {"error": str(exc)})
            return

        self.send_response(200)
        self.send_header("Content-Type", "application/pdf")
        self.send_header("Content-Length", str(len(pdf_bytes)))
        self.end_headers()
        self.wfile.write(pdf_bytes)

    def log_message(self, format, *args):  # noqa: A002
        sys.stderr.write(f"[netbox-drawio-pdf] {self.client_address[0]} - {format % args}\n")
        sys.stderr.flush()


def main() -> int:
    port = int(os.environ.get("ARCH_PDF_PORT", "18089"))
    raw_hosts = os.environ.get("ARCH_PDF_BIND_HOSTS", "127.0.0.1,172.17.0.1")
    bind_hosts = [h.strip() for h in raw_hosts.split(",") if h.strip()]
    if not bind_hosts:
        print("ERROR: No bind hosts configured.", file=sys.stderr)
        return 2
    for h in bind_hosts:
        if h in ("0.0.0.0", "::", "*"):
            print(f"SECURITY ERROR: Refusing to bind public wildcard address '{h}'.", file=sys.stderr)
            return 2

    servers: list[http.server.ThreadingHTTPServer] = []
    threads: list[threading.Thread] = []
    for h in bind_hosts:
        srv = http.server.ThreadingHTTPServer((h, port), _PDFRequestHandler)
        servers.append(srv)
        t = threading.Thread(target=srv.serve_forever, daemon=True)
        t.start()
        threads.append(t)
        print(f"[netbox-drawio-pdf] Listening on http://{h}:{port}", flush=True)

    stop_ev = threading.Event()

    def _handle_sig(_sig, _frame):
        stop_ev.set()

    signal.signal(signal.SIGTERM, _handle_sig)
    signal.signal(signal.SIGINT, _handle_sig)

    try:
        stop_ev.wait()
    finally:
        for srv in servers:
            srv.shutdown()
            srv.server_close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
