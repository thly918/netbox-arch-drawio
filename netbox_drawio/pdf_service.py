"""Lightweight host-side internal HTTP service for Draw.io A3 vector PDF rendering.

Security: strictly binds ONLY to loopback / local container bridge IPs (e.g. 127.0.0.1 and
optionally 172.17.0.1 on Linux when locally bindable), never wildcard addresses.
Zero external PyPI dependencies and zero extra Docker containers required.
"""

from __future__ import annotations

from datetime import datetime, timezone
import http.server
import json
import os
import signal
import socket
import sys
import threading
from pathlib import Path

from . import pdf_renderer as _pdf_renderer
from .i18n import normalize_lang, t
from .pdf_renderer import find_chromium_binary, render_pdf_bytes, resolve_viewer_js

MAX_REQUEST_BYTES = 32 * 1024 * 1024
_RENDER_LOCK = threading.Lock()
_LOADED_AT = datetime.now(timezone.utc).isoformat()
_RENDERER_PATH = Path(_pdf_renderer.__file__).resolve()


def _is_bindable(host: str) -> bool:
    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    try:
        sock.bind((host, 0))
        return True
    except OSError:
        return False
    finally:
        sock.close()


def resolve_bind_hosts() -> list[str]:
    raw = os.environ.get("NETBOX_DRAWIO_PDF_BIND_HOSTS") or os.environ.get("ARCH_PDF_BIND_HOSTS") or ""
    if raw.strip():
        return [h.strip() for h in raw.split(",") if h.strip()]
    hosts = ["127.0.0.1"]
    if sys.platform.startswith("linux") and _is_bindable("172.17.0.1"):
        hosts.append("172.17.0.1")
    return hosts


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
            chrome_path = find_chromium_binary()
            vjs_path = resolve_viewer_js()
            self._send_json(200, {
                "status": "ok",
                "service": "netbox-drawio-pdf",
                "platform": sys.platform,
                "chromium_path": chrome_path or "",
                "chromium_exists": bool(chrome_path and Path(chrome_path).is_file()),
                "viewer_js_exists": vjs_path.exists(),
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

        lang = normalize_lang(data.get("language"))
        drawio_xml = str(data.get("drawio_xml") or "")
        rack_svg = str(data.get("rack_svg") or "")
        title = str(data.get("title") or t("default_diagram_title", lang))

        try:
            with _RENDER_LOCK:
                pdf_bytes = render_pdf_bytes(
                    drawio_xml=drawio_xml,
                    rack_svg=rack_svg,
                    title=title,
                    language=lang,
                )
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
    port = int(os.environ.get("NETBOX_DRAWIO_PDF_PORT") or os.environ.get("ARCH_PDF_PORT") or "18089")
    bind_hosts = resolve_bind_hosts()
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
        t_srv = threading.Thread(target=srv.serve_forever, daemon=True)
        t_srv.start()
        threads.append(t_srv)
        print(f"[netbox-drawio-pdf] Listening on http://{h}:{port}", flush=True)

    stop_ev = threading.Event()

    def _handle_sig(_sig, _frame):
        stop_ev.set()

    if hasattr(signal, "SIGTERM"):
        signal.signal(signal.SIGTERM, _handle_sig)
    signal.signal(signal.SIGINT, _handle_sig)

    try:
        while not stop_ev.wait(timeout=0.5):
            pass
    finally:
        for srv in servers:
            srv.shutdown()
            srv.server_close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
