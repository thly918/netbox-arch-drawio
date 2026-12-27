"""Vector A3 landscape PDF renderer for .drawio XML + optional native NetBox rack SVG.

Uses host Chromium headless via CDP (pure Python stdlib WebSocket client) and locally cached
`assets/viewer-static.min.js`, guaranteeing zero blank pages, crisp CJK fonts, and full vector output.
"""

from __future__ import annotations

import base64
import functools
import hashlib
import http.server
import json
import os
import shutil
import socket
import struct
import subprocess
import sys
import tempfile
import threading
import time
import urllib.request
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Optional

from .i18n import css_font_stack, html_lang_attr, normalize_lang, t

ASSETS_DIR = Path(__file__).resolve().parent / "assets"
DEFAULT_VIEWER_JS = ASSETS_DIR / "viewer-static.min.js"


def resolve_viewer_js(explicit_path: Optional[Path] = None) -> Path:
    """Resolve Draw.io viewer-static.min.js path with env override."""
    if explicit_path is not None:
        return Path(explicit_path)
    env_path = os.environ.get("NETBOX_DRAWIO_VIEWER_JS", "").strip()
    if env_path:
        return Path(env_path)
    return DEFAULT_VIEWER_JS


def find_chromium_binary(explicit_path: Optional[str] = None) -> Optional[str]:
    """Locate Chromium / Chrome / Edge binary across Linux, macOS, and Windows."""
    candidates: list[str] = []
    if explicit_path:
        candidates.append(explicit_path)
    for env_key in ("NETBOX_DRAWIO_CHROMIUM", "ARCH_PDF_CHROMIUM"):
        val = os.environ.get(env_key, "").strip()
        if val:
            candidates.append(val)

    for name in ("chromium", "chromium-browser", "google-chrome", "google-chrome-stable", "msedge", "chrome"):
        found = shutil.which(name)
        if found:
            candidates.append(found)

    if sys.platform == "darwin":
        candidates.extend([
            "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
            "/Applications/Chromium.app/Contents/MacOS/Chromium",
            "/Applications/Microsoft Edge.app/Contents/MacOS/Microsoft Edge",
            "/opt/homebrew/bin/chromium",
            "/usr/local/bin/chromium",
        ])
    elif sys.platform == "win32":
        for env_dir in ("PROGRAMFILES", "PROGRAMFILES(X86)", "LOCALAPPDATA"):
            base = os.environ.get(env_dir, "").strip()
            if base:
                candidates.extend([
                    str(Path(base) / "Google" / "Chrome" / "Application" / "chrome.exe"),
                    str(Path(base) / "Microsoft" / "Edge" / "Application" / "msedge.exe"),
                    str(Path(base) / "Chromium" / "Application" / "chrome.exe"),
                ])
    else:
        candidates.extend([
            "/usr/bin/chromium",
            "/usr/bin/chromium-browser",
            "/usr/bin/google-chrome",
            "/usr/bin/google-chrome-stable",
            "/snap/bin/chromium",
        ])

    seen: set[str] = set()
    for cand in candidates:
        if not cand or cand in seen:
            continue
        seen.add(cand)
        if Path(cand).is_file():
            return cand
    return None


DEFAULT_CHROMIUM = find_chromium_binary() or "/usr/bin/chromium"


def _parse_style_dict(style: str) -> dict[str, str]:
    out: dict[str, str] = {}
    for part in (style or "").split(";"):
        if not part:
            continue
        if "=" in part:
            k, v = part.split("=", 1)
            out[k.strip()] = v.strip()
        else:
            out[part.strip()] = ""
    return out


def _estimate_html_text_size(html_text: str, font_size: float = 11.0) -> tuple[float, float]:
    import html as _html
    import re as _re

    if not html_text:
        return (0.0, 0.0)
    txt = _re.sub(r"<br\s*/?>", "\n", html_text, flags=_re.IGNORECASE)
    txt = _re.sub(r"<[^>]+>", "", txt)
    txt = _html.unescape(txt)
    lines = txt.split("\n")
    max_w = 0.0
    for line in lines:
        lw = sum(font_size * 1.05 if ord(ch) > 127 else font_size * 0.60 for ch in line)
        if lw > max_w:
            max_w = lw
    h = max(1, len(lines)) * font_size * 1.32 + 4.0
    return (max_w + 6.0, h)


def _is_valid_coord(val: float) -> bool:
    return abs(val) < 50000.0 and val > -5000.0


def _compute_diagram_content_bbox(diag: ET.Element, pw: int, ph: int) -> tuple[float, float, float, float]:
    """Compute tight true content bounding box across all visible cells, ignoring sentinel coords."""
    mgm = diag.find("mxGraphModel")
    if mgm is None:
        return (0.0, 0.0, float(pw), float(ph))
    cells = mgm.findall("./root/mxCell")
    by_id: dict[str, ET.Element] = {c.attrib.get("id", ""): c for c in cells}

    def _abs_origin(cell: ET.Element) -> tuple[float, float]:
        ox, oy = 0.0, 0.0
        cur = cell
        seen: set[str] = set()
        while cur is not None:
            pid = cur.attrib.get("parent", "")
            if not pid or pid in ("0", "1") or pid in seen:
                break
            seen.add(pid)
            pcell = by_id.get(pid)
            if pcell is None:
                break
            pg = pcell.find("mxGeometry")
            if pg is not None:
                try:
                    px = float(pg.attrib.get("x", "0"))
                    py = float(pg.attrib.get("y", "0"))
                    if _is_valid_coord(px) and _is_valid_coord(py):
                        ox += px
                        oy += py
                except ValueError:
                    pass
            cur = pcell
        return ox, oy

    min_x = float("inf")
    min_y = float("inf")
    max_x = float("-inf")
    max_y = float("-inf")

    def _include(x0: float, y0: float, x1: float, y1: float) -> None:
        nonlocal min_x, min_y, max_x, max_y
        if not (_is_valid_coord(x0) and _is_valid_coord(y0) and _is_valid_coord(x1) and _is_valid_coord(y1)):
            return
        if x1 <= x0 and y1 <= y0:
            return
        if x0 < min_x:
            min_x = x0
        if y0 < min_y:
            min_y = y0
        if x1 > max_x:
            max_x = x1
        if y1 > max_y:
            max_y = y1

    for c in cells:
        cid = c.attrib.get("id", "")
        if cid in ("0", "1"):
            continue
        st = _parse_style_dict(c.attrib.get("style", ""))
        if st.get("opacity") == "0" or st.get("visible") == "0":
            continue
        g = c.find("mxGeometry")
        if g is None:
            continue
        ox, oy = _abs_origin(c)
        if c.attrib.get("vertex") == "1":
            if g.attrib.get("relative") == "1":
                continue
            try:
                x = ox + float(g.attrib.get("x", "0"))
                y = oy + float(g.attrib.get("y", "0"))
                w = float(g.attrib.get("width", "0"))
                h = float(g.attrib.get("height", "0"))
            except ValueError:
                continue
            if w <= 0 and h <= 0:
                continue
            if not (_is_valid_coord(x) and _is_valid_coord(y) and _is_valid_coord(x + w) and _is_valid_coord(y + h)):
                continue
            _include(x, y, x + w, y + h)
            val = c.attrib.get("value", "")
            if val and not st.get("text", None) == "":
                fs = 11.0
                try:
                    fs = float(st.get("fontSize", "11"))
                except ValueError:
                    fs = 11.0
                tw, th = _estimate_html_text_size(val, fs)
                lpos = st.get("labelPosition", "center")
                vlpos = st.get("verticalLabelPosition", "middle")
                if lpos == "left":
                    sr = float(st.get("spacingRight", "4") or 4)
                    _include(x - sr - tw, y + (h - th) / 2.0, x, y + (h + th) / 2.0)
                elif lpos == "right":
                    sl = float(st.get("spacingLeft", "4") or 4)
                    _include(x + w, y + (h - th) / 2.0, x + w + sl + tw, y + (h + th) / 2.0)
                elif vlpos == "bottom":
                    st_pad = float(st.get("spacingTop", "3") or 3)
                    _include(x + (w - tw) / 2.0, y + h, x + (w + tw) / 2.0, y + h + st_pad + th)
                elif vlpos == "top":
                    sb_pad = float(st.get("spacingBottom", "3") or 3)
                    _include(x + (w - tw) / 2.0, y - sb_pad - th, x + (w + tw) / 2.0, y)
        elif c.attrib.get("edge") == "1":
            if c.attrib.get("parent", "1") != "1":
                continue
            for pt in g.findall("mxPoint"):
                try:
                    px = ox + float(pt.attrib.get("x", "0"))
                    py = oy + float(pt.attrib.get("y", "0"))
                    if _is_valid_coord(px) and _is_valid_coord(py):
                        _include(px - 2.0, py - 2.0, px + 2.0, py + 2.0)
                except ValueError:
                    pass
            arr = g.find("Array[@as='points']")
            if arr is not None:
                for pt in arr.findall("mxPoint"):
                    try:
                        px = ox + float(pt.attrib.get("x", "0"))
                        py = oy + float(pt.attrib.get("y", "0"))
                        if _is_valid_coord(px) and _is_valid_coord(py):
                            _include(px - 2.0, py - 2.0, px + 2.0, py + 2.0)
                    except ValueError:
                        pass

    if min_x == float("inf") or max_x <= min_x or max_y <= min_y:
        return (0.0, 0.0, float(pw), float(ph))
    return (min_x, min_y, max_x, max_y)


def _split_drawio_pages(drawio_xml: str) -> list[tuple[str, str, int, int, tuple[float, float, float, float]]]:
    """Split multi-page .drawio XML into list of (page_name, xml, page_w, page_h, content_bbox)."""
    if not drawio_xml or not drawio_xml.strip():
        return []
    root = ET.fromstring(drawio_xml.strip())
    if root.tag != "mxfile":
        return [("Diagram", drawio_xml, 1360, 960, (0.0, 0.0, 1360.0, 960.0))]
    diagrams = root.findall("diagram")
    pages: list[tuple[str, str, int, int, tuple[float, float, float, float]]] = []
    for idx, diag in enumerate(diagrams):
        name = diag.attrib.get("name") or f"Page {idx + 1}"
        mgm = diag.find("mxGraphModel")
        pw = int(float(mgm.attrib.get("pageWidth", "1360"))) if mgm is not None else 1360
        ph = int(float(mgm.attrib.get("pageHeight", "960"))) if mgm is not None else 960
        bbox = _compute_diagram_content_bbox(diag, pw, ph)
        single = ET.Element(
            "mxfile",
            {
                "host": root.attrib.get("host", "app.diagrams.net"),
                "agent": root.attrib.get("agent", "netbox-drawio/1.1"),
                "version": root.attrib.get("version", "26.0.0"),
                "type": "device",
            },
        )
        single.append(diag)
        xml_str = ET.tostring(single, encoding="unicode")
        pages.append((name, xml_str, pw, ph, bbox))
    return pages


def _build_render_html(
    pages: list[tuple[str, str, int, int, tuple[float, float, float, float]]],
    rack_svg: str = "",
    title: str = "",
    language: str = "zh",
) -> str:
    """Build self-contained A3 landscape HTML page rendered by cached viewer-static.min.js."""
    payload = json.dumps(
        [
            {
                "name": n,
                "xml": x,
                "w": w,
                "h": h,
                "bbox": {"x0": b[0], "y0": b[1], "x1": b[2], "y1": b[3]},
            }
            for n, x, w, h, b in pages
        ],
        ensure_ascii=False,
    ).replace("<", "\\u003c").replace(">", "\\u003e")
    rack_section = ""
    if rack_svg and rack_svg.strip():
        cleaned = rack_svg.strip()
        if cleaned.startswith("<?xml"):
            end_decl = cleaned.find("?>")
            if end_decl != -1:
                cleaned = cleaned[end_decl + 2:].strip()
        rack_section = f'<div class="pdf-page rack-svg-page">{cleaned}</div>'

    lang = normalize_lang(language)
    eff_title = title or t("default_diagram_title", lang)
    safe_title = eff_title.replace("<", "&lt;").replace(">", "&gt;")
    page_divs = "\n".join(
        f'<div class="pdf-page" data-page-idx="{i}"><div class="diag-slot" id="diag_{i}"></div></div>'
        for i in range(len(pages))
    )
    html_lang = html_lang_attr(lang)
    font_css = css_font_stack(lang)
    return f"""<!DOCTYPE html>
<html lang="{html_lang}">
<head>
<meta charset="utf-8">
<title>{safe_title}</title>
<style>
  @page {{
    size: 420mm 297mm;
    margin: 6mm;
  }}
  * {{ box-sizing: border-box; }}
  html, body {{
    margin: 0;
    padding: 0;
    background: #FFFFFF;
    font-family: {font_css};
    -webkit-print-color-adjust: exact;
    print-color-adjust: exact;
  }}
  .pdf-page {{
    width: 407mm;
    height: 284mm;
    margin: 0;
    padding: 0;
    display: flex;
    align-items: center;
    justify-content: center;
    overflow: hidden;
    background: #FFFFFF;
    page-break-after: always;
    break-after: page;
  }}
  .pdf-page:last-child {{
    page-break-after: auto;
    break-after: auto;
  }}
  .diag-slot {{
    width: 100%;
    height: 100%;
    display: flex;
    align-items: center;
    justify-content: center;
  }}
  .mxgraph {{
    max-width: 100% !important;
    max-height: 100% !important;
    border: none !important;
    box-shadow: none !important;
    background: #FFFFFF !important;
    overflow: visible !important;
  }}
  .geDiagramContainer {{
    border: none !important;
    box-shadow: none !important;
    background: #FFFFFF !important;
    overflow: visible !important;
  }}
  .geToolbarContainer, .geToolbar, .geBtn {{
    display: none !important;
  }}
  .rack-svg-page svg {{
    width: 100% !important;
    height: 100% !important;
    max-width: 405mm !important;
    max-height: 282mm !important;
    display: block;
  }}
</style>
</head>
<body>
{page_divs}
{rack_section}
<script type="application/json" id="arch-pages">{payload}</script>
<script src="/viewer-static.min.js"></script>
<script>
(function () {{
  window.__ARCH_PDF_READY__ = false;
  window.__ARCH_PDF_ERR__ = null;

  function normalizeSvg(svg, item) {{
    try {{
      const outerG = svg.querySelector('g > g[transform]');
      if (outerG) {{
        const tf = outerG.getAttribute('transform') || '';
        if (tf.includes('translate(')) {{
          outerG.setAttribute('transform', 'translate(0,0) scale(1)');
        }}
      }}
      const rootG = svg.querySelector(':scope > g[transform]');
      if (rootG) {{
        const rtf = rootG.getAttribute('transform') || '';
        if (rtf.includes('translate(')) {{
          rootG.setAttribute('transform', 'translate(0,0)');
        }}
      }}
      const pad = 16;
      const bb = item.bbox;
      let vx = 0, vy = 0, vw = Math.ceil(Math.max(item.w || 0, 400)), vh = Math.ceil(Math.max(item.h || 0, 300));
      if (bb && isFinite(bb.x0) && isFinite(bb.y0) && isFinite(bb.x1) && isFinite(bb.y1) && bb.x1 > bb.x0 + 20 && bb.y1 > bb.y0 + 20) {{
        vx = Math.floor(bb.x0 - pad);
        vy = Math.floor(bb.y0 - pad);
        vw = Math.ceil((bb.x1 - bb.x0) + pad * 2);
        vh = Math.ceil((bb.y1 - bb.y0) + pad * 2);
      }}
      svg.setAttribute('viewBox', vx + ' ' + vy + ' ' + vw + ' ' + vh);
      svg.setAttribute('preserveAspectRatio', 'xMidYMid meet');
      svg.removeAttribute('width');
      svg.removeAttribute('height');
      svg.style.cssText = 'display:block;width:100%;height:100%;max-width:405mm;max-height:282mm;background:#FFFFFF;';
    }} catch (err) {{
      console.error('normalizeSvg error', err);
    }}
  }}

  function start() {{
    try {{
      const raw = document.getElementById('arch-pages').textContent || '[]';
      const items = JSON.parse(raw);
      if (items.length > 0 && typeof GraphViewer === 'undefined') {{
        window.__ARCH_PDF_ERR__ = 'GraphViewer not loaded from viewer-static.min.js';
        return;
      }}
      items.forEach(function (item, idx) {{
        const slot = document.getElementById('diag_' + idx);
        const el = document.createElement('div');
        el.className = 'mxgraph';
        el.style.width = '100%';
        el.style.height = '100%';
        el.setAttribute('data-mxgraph', JSON.stringify({{
          highlight: '#0000ff',
          nav: false,
          resize: false,
          lightbox: false,
          toolbar: '',
          border: 8,
          xml: item.xml
        }}));
        slot.appendChild(el);
      }});
      if (items.length > 0) {{
        GraphViewer.processElements();
      }}

      const rackSvgs = document.querySelectorAll('.rack-svg-page svg');
      rackSvgs.forEach(function (svg) {{
        svg.setAttribute('preserveAspectRatio', 'xMidYMid meet');
      }});

      const expectedCount = items.length;
      const deadline = Date.now() + 25000;
      function poll() {{
        const svgs = [];
        let allReady = true;
        for (let i = 0; i < expectedCount; i++) {{
          const slot = document.getElementById('diag_' + i);
          const svg = slot ? slot.querySelector('svg') : null;
          if (!svg) {{
            allReady = false;
            break;
          }}
          let ok = false;
          try {{
            const bb = svg.getBBox();
            ok = (bb.width > 10 && bb.height > 10);
          }} catch (e) {{
            ok = svg.childNodes && svg.childNodes.length > 0;
          }}
          if (!ok) {{
            allReady = false;
            break;
          }}
          svgs.push(svg);
        }}
        if (allReady) {{
          svgs.forEach(function (svg, idx) {{
            normalizeSvg(svg, items[idx]);
            const slot = document.getElementById('diag_' + idx);
            if (slot) {{
              slot.innerHTML = '';
              slot.appendChild(svg);
            }}
          }});
          const done = function () {{ window.__ARCH_PDF_READY__ = true; }};
          if (document.fonts && document.fonts.ready) {{
            document.fonts.ready.then(function () {{ setTimeout(done, 250); }}).catch(done);
          }} else {{
            setTimeout(done, 250);
          }}
          return;
        }}
        if (Date.now() > deadline) {{
          window.__ARCH_PDF_ERR__ = 'Timed out waiting for GraphViewer SVGs (' + svgs.length + '/' + expectedCount + ')';
          return;
        }}
        setTimeout(poll, 120);
      }}
      setTimeout(poll, 150);
    }} catch (err) {{
      window.__ARCH_PDF_ERR__ = String(err);
    }}
  }}

  if (document.readyState === 'loading') {{
    document.addEventListener('DOMContentLoaded', start);
  }} else {{
    start();
  }}
}})();
</script>
</body>
</html>
"""


class _MinimalWSClient:
    """Tiny RFC 6455 WebSocket client for localhost Chromium DevTools Protocol (zero deps)."""

    def __init__(self, ws_url: str, timeout: float = 30.0):
        assert ws_url.startswith("ws://"), f"Unsupported WS URL: {ws_url}"
        rest = ws_url[5:]
        host_port, _, path = rest.partition("/")
        path = "/" + path
        host, _, port_s = host_port.partition(":")
        port = int(port_s or "80")
        self.sock = socket.create_connection((host, port), timeout=timeout)
        key = base64.b64encode(os.urandom(16)).decode("ascii")
        req = (
            f"GET {path} HTTP/1.1\r\n"
            f"Host: {host}:{port}\r\n"
            "Upgrade: websocket\r\n"
            "Connection: Upgrade\r\n"
            f"Sec-WebSocket-Key: {key}\r\n"
            "Sec-WebSocket-Version: 13\r\n\r\n"
        )
        self.sock.sendall(req.encode("ascii"))
        buf = b""
        while b"\r\n\r\n" not in buf:
            chunk = self.sock.recv(4096)
            if not chunk:
                raise RuntimeError("WebSocket handshake closed")
            buf += chunk
        head, _, self._rx_buf = buf.partition(b"\r\n\r\n")
        if b"101 " not in head.split(b"\r\n", 1)[0]:
            raise RuntimeError(f"WebSocket handshake failed: {head!r}")
        self._next_id = 1

    def _recv_exact(self, n: int) -> bytes:
        while len(self._rx_buf) < n:
            chunk = self.sock.recv(65536)
            if not chunk:
                raise RuntimeError("WebSocket closed unexpectedly")
            self._rx_buf += chunk
        out = self._rx_buf[:n]
        self._rx_buf = self._rx_buf[n:]
        return out

    def send_text(self, text: str) -> None:
        data = text.encode("utf-8")
        mask = os.urandom(4)
        hdr = bytearray([0x81])
        length = len(data)
        if length < 126:
            hdr.append(0x80 | length)
        elif length < 65536:
            hdr.append(0x80 | 126)
            hdr.extend(struct.pack("!H", length))
        else:
            hdr.append(0x80 | 127)
            hdr.extend(struct.pack("!Q", length))
        hdr.extend(mask)
        masked = bytes(b ^ mask[i % 4] for i, b in enumerate(data))
        self.sock.sendall(bytes(hdr) + masked)

    def recv_text(self) -> str:
        while True:
            b0, b1 = self._recv_exact(2)
            opcode = b0 & 0x0F
            masked = bool(b1 & 0x80)
            length = b1 & 0x7F
            if length == 126:
                length = struct.unpack("!H", self._recv_exact(2))[0]
            elif length == 127:
                length = struct.unpack("!Q", self._recv_exact(8))[0]
            mask = self._recv_exact(4) if masked else None
            payload = self._recv_exact(length)
            if mask:
                payload = bytes(b ^ mask[i % 4] for i, b in enumerate(payload))
            if opcode == 0x8:
                raise RuntimeError("WebSocket closed by Chromium")
            if opcode == 0x9:
                # Respond to ping with pong
                self.sock.sendall(bytes([0x8A, 0x80]) + os.urandom(4))
                continue
            if opcode == 0xA:
                continue
            if opcode in (0x1, 0x2):
                return payload.decode("utf-8")

    def call(self, method: str, params: Optional[dict] = None) -> dict:
        cid = self._next_id
        self._next_id += 1
        msg: dict = {"id": cid, "method": method}
        if params:
            msg["params"] = params
        self.send_text(json.dumps(msg))
        while True:
            raw = self.recv_text()
            obj = json.loads(raw)
            if obj.get("id") == cid:
                if "error" in obj:
                    raise RuntimeError(f"CDP error in {method}: {obj['error']}")
                return obj.get("result", {})

    def close(self) -> None:
        try:
            self.sock.close()
        except Exception:
            pass


@functools.lru_cache(maxsize=2)
def _load_viewer_js(path_str: str) -> bytes:
    return Path(path_str).read_bytes()


def render_pdf_bytes(
    drawio_xml: str = "",
    rack_svg: str = "",
    title: str = "",
    viewer_js_path: Optional[Path] = None,
    chromium_path: Optional[str] = None,
    timeout_sec: int = 45,
    language: str = "zh",
) -> bytes:
    """Render multi-page .drawio XML (+ optional native rack SVG) into A3 landscape vector PDF bytes."""
    pages = _split_drawio_pages(drawio_xml)
    if not pages and not (rack_svg and rack_svg.strip()):
        raise ValueError("No diagram pages or rack SVG provided for PDF rendering.")

    vjs_path = resolve_viewer_js(viewer_js_path)
    if not vjs_path.exists():
        raise FileNotFoundError(f"Cached viewer-static.min.js not found: {vjs_path}")
    viewer_bytes = _load_viewer_js(str(vjs_path))
    chrome_bin = find_chromium_binary(chromium_path)
    if not chrome_bin:
        raise FileNotFoundError(
            "Chromium/Chrome/Edge binary not found. Set NETBOX_DRAWIO_CHROMIUM or install a Chromium-based browser."
        )

    html_bytes = _build_render_html(pages, rack_svg=rack_svg, title=title, language=language).encode("utf-8")

    class _Handler(http.server.BaseHTTPRequestHandler):
        def do_GET(self):  # noqa: N802
            if self.path.startswith("/viewer-static.min.js"):
                self.send_response(200)
                self.send_header("Content-Type", "application/javascript; charset=utf-8")
                self.send_header("Content-Length", str(len(viewer_bytes)))
                self.send_header("Cache-Control", "public, max-age=3600")
                self.end_headers()
                self.wfile.write(viewer_bytes)
            elif self.path == "/" or self.path.startswith("/render.html"):
                self.send_response(200)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.send_header("Content-Length", str(len(html_bytes)))
                self.end_headers()
                self.wfile.write(html_bytes)
            else:
                self.send_response(404)
                self.end_headers()

        def log_message(self, format, *args):  # noqa: A002
            return

    httpd = http.server.ThreadingHTTPServer(("127.0.0.1", 0), _Handler)
    http_port = httpd.server_address[1]
    http_thread = threading.Thread(target=httpd.serve_forever, daemon=True)
    http_thread.start()

    user_data_dir = tempfile.mkdtemp(prefix="arch_pdf_chrome_")
    proc: Optional[subprocess.Popen] = None
    ws: Optional[_MinimalWSClient] = None
    try:
        cmd = [
            chrome_bin,
            "--headless=new",
        ]
        if sys.platform != "win32":
            cmd.extend(["--no-sandbox", "--disable-dev-shm-usage"])
        cmd.extend([
            "--disable-gpu",
            "--disable-extensions",
            "--no-first-run",
            "--disable-background-networking",
            "--remote-debugging-port=0",
            f"--user-data-dir={user_data_dir}",
            "about:blank",
        ])
        proc = subprocess.Popen(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

        port_file = Path(user_data_dir) / "DevToolsActivePort"
        debug_port = 0
        t0 = time.monotonic()
        while time.monotonic() - t0 < 15.0:
            if port_file.exists():
                lines = port_file.read_text(encoding="utf-8").strip().splitlines()
                if lines and lines[0].isdigit():
                    debug_port = int(lines[0])
                    break
            if proc.poll() is not None:
                raise RuntimeError(f"Chromium exited prematurely with code {proc.returncode}")
            time.sleep(0.08)
        if not debug_port:
            raise RuntimeError("Timed out waiting for Chromium DevToolsActivePort")

        # Fetch first page target WS URL
        ws_url = ""
        while time.monotonic() - t0 < 15.0:
            try:
                with urllib.request.urlopen(f"http://127.0.0.1:{debug_port}/json/list", timeout=3) as resp:
                    targets = json.loads(resp.read().decode("utf-8"))
                for tgt in targets:
                    if tgt.get("type") == "page" and tgt.get("webSocketDebuggerUrl"):
                        ws_url = tgt["webSocketDebuggerUrl"]
                        break
                if ws_url:
                    break
            except Exception:
                pass
            time.sleep(0.08)
        if not ws_url:
            raise RuntimeError("Could not obtain Chromium page WebSocket debugger URL")

        ws = _MinimalWSClient(ws_url, timeout=float(timeout_sec))
        ws.call("Page.enable")
        ws.call("Runtime.enable")
        ws.call("Page.navigate", {"url": f"http://127.0.0.1:{http_port}/render.html"})

        # Poll until GraphViewer finishes rendering all SVGs and fonts settle
        deadline = time.monotonic() + timeout_sec
        ready = False
        while time.monotonic() < deadline:
            res = ws.call("Runtime.evaluate", {"expression": "({ready: !!window.__ARCH_PDF_READY__, err: window.__ARCH_PDF_ERR__ || null})", "returnByValue": True})
            val = (res.get("result") or {}).get("value") or {}
            if val.get("err"):
                raise RuntimeError(f"PDF HTML render error: {val['err']}")
            if val.get("ready"):
                ready = True
                break
            time.sleep(0.15)
        if not ready:
            raise RuntimeError("Timed out waiting for PDF readiness flag in Chromium")

        # Extra settle tick for CJK text layout & vector stroke compositing
        time.sleep(0.25)
        pdf_res = ws.call(
            "Page.printToPDF",
            {
                "landscape": True,
                "displayHeaderFooter": False,
                "printBackground": True,
                "preferCSSPageSize": True,
                "paperWidth": 16.535,
                "paperHeight": 11.693,
                "marginTop": 0.236,
                "marginBottom": 0.236,
                "marginLeft": 0.236,
                "marginRight": 0.236,
            },
        )
        pdf_b64 = pdf_res.get("data") or ""
        if not pdf_b64:
            raise RuntimeError("Chromium Page.printToPDF returned empty data")
        pdf_bytes = base64.b64decode(pdf_b64)
        if not pdf_bytes.startswith(b"%PDF-"):
            raise RuntimeError("Chromium output is not a valid PDF document")
        return pdf_bytes
    finally:
        if ws is not None:
            ws.close()
        if proc is not None and proc.poll() is None:
            try:
                proc.terminate()
                proc.wait(timeout=4)
            except subprocess.TimeoutExpired:
                try:
                    proc.kill()
                    proc.wait(timeout=2)
                except OSError:
                    pass
            except OSError:
                pass
        httpd.shutdown()
        httpd.server_close()
        shutil.rmtree(user_data_dir, ignore_errors=True)
