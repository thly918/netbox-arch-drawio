"""Native NetBox 4.7 rack elevation SVG fetcher (ORM & REST API) and multi-rack merger."""

from __future__ import annotations

import html
import re
import urllib.parse
import urllib.request
from typing import Optional

from .i18n import css_font_stack, normalize_lang, t


def _parse_svg_dimensions(svg_text: str) -> tuple[float, float, str]:
    """Extract (width, height, cleaned_svg_without_xml_decl) from a NetBox SVG string."""
    cleaned = re.sub(r"<\?xml[^>]*\?>\s*", "", svg_text.strip(), count=1)
    m_tag = re.search(r"<svg\b[^>]*>", cleaned, flags=re.IGNORECASE | re.DOTALL)
    w, h = 280.0, 960.0
    if m_tag:
        tag = m_tag.group(0)
        mw = re.search(r'\bwidth="([0-9.]+)(?:px)?"', tag)
        mh = re.search(r'\bheight="([0-9.]+)(?:px)?"', tag)
        mvb = re.search(r'\bviewBox="([0-9.\-\s]+)"', tag)
        if mw and mh:
            w = float(mw.group(1))
            h = float(mh.group(1))
        elif mvb:
            parts = mvb.group(1).split()
            if len(parts) == 4:
                w = float(parts[2])
                h = float(parts[3])
    return w, h, cleaned


def _scope_svg_ids(svg_text: str, prefix: str) -> str:
    """Namespace internal SVG IDs and url(#id)/href="#id" references so merged SVGs never collide."""
    ids = set(re.findall(r'\bid="([^"]+)"', svg_text))
    if not ids:
        return svg_text
    for oid in sorted(ids, key=len, reverse=True):
        nid = f"{prefix}{oid}"
        esc = re.escape(oid)
        svg_text = re.sub(rf'\bid="{esc}"', f'id="{nid}"', svg_text)
        svg_text = re.sub(rf'url\(#{esc}\)', f'url(#{nid})', svg_text)
        svg_text = re.sub(rf'((?:xlink:)?href)="#{esc}"', rf'\1="#{nid}"', svg_text)
    return svg_text


def fetch_rack_svg_orm(
    rack,
    user=None,
    base_url: Optional[str] = None,
    face: str = "front",
    unit_width: int = 230,
    unit_height: int = 22,
    legend_width: int = 32,
    include_images: bool = True,
) -> str:
    """Generate native NetBox rack elevation SVG directly via Django ORM."""
    drawing = rack.get_elevation_svg(
        face=face,
        user=user,
        unit_width=unit_width,
        unit_height=unit_height,
        legend_width=legend_width,
        include_images=include_images,
        base_url=base_url,
    )
    raw = drawing.tostring()
    if isinstance(raw, bytes):
        return raw.decode("utf-8")
    return str(raw)


def fetch_rack_svg_api(
    base_url: str,
    token: str,
    rack_id: int,
    face: str = "front",
    unit_width: int = 230,
    unit_height: int = 22,
    legend_width: int = 32,
    include_images: bool = True,
    timeout: int = 20,
) -> str:
    """Fetch native NetBox rack elevation SVG via REST API."""
    token = token.strip()
    if token.startswith("Bearer ") or token.startswith("Token "):
        auth = token
    elif token.startswith("nbt_"):
        auth = f"Bearer {token}"
    else:
        auth = f"Token {token}"
    params = urllib.parse.urlencode({
        "render": "svg",
        "face": face,
        "unit_width": unit_width,
        "unit_height": unit_height,
        "legend_width": legend_width,
        "include_images": "true" if include_images else "false",
    })
    url = f"{base_url.rstrip('/')}/api/dcim/racks/{rack_id}/elevation/?{params}"
    req = urllib.request.Request(
        url,
        headers={
            "Authorization": auth,
            "Accept": "*/*",
            "User-Agent": "netbox-drawio/1.1",
        },
    )
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return resp.read().decode("utf-8")


def merge_rack_svgs(
    rack_items: list[tuple[str, int, str]],
    title: str,
    version: str = "V1.0",
    mod_date: str = "",
    language: str = "zh",
) -> str:
    """Merge one or more native NetBox rack elevation SVGs side-by-side into a single labeled SVG."""
    lang = normalize_lang(language)
    font_css = css_font_stack(lang)
    if not rack_items:
        safe_title = html.escape(title)
        empty_msg = html.escape(t("rack_svg_empty", lang))
        return (
            '<?xml version="1.0" encoding="UTF-8"?>'
            '<svg xmlns="http://www.w3.org/2000/svg" width="1000" height="240" viewBox="0 0 1000 240">'
            '<rect width="1000" height="240" fill="#ffffff"/>'
            f'<text x="40" y="48" font-family=\'{font_css}\' font-size="20" font-weight="bold" fill="#005073">{safe_title}</text>'
            f'<text x="500" y="140" text-anchor="middle" font-family=\'{font_css}\' font-size="14" fill="#6B7280">{empty_msg}</text>'
            '</svg>'
        )

    parsed: list[tuple[str, int, float, float, str]] = []
    for idx, (rname, u_height, svg_str) in enumerate(rack_items):
        w, h, cleaned = _parse_svg_dimensions(svg_str)
        scoped = _scope_svg_ids(cleaned, f"rk{idx}_")
        parsed.append((rname, u_height, w, h, scoped))

    pad_x = 48.0
    col_gap = 56.0
    header_top = 112.0
    footer_h = 44.0
    total_racks_w = sum(p[2] for p in parsed) + max(0, len(parsed) - 1) * col_gap
    max_rack_h = max(p[3] for p in parsed)
    canvas_w = max(920.0, total_racks_w + pad_x * 2)
    canvas_h = header_top + max_rack_h + footer_h

    start_x = (canvas_w - total_racks_w) / 2.0
    safe_title = html.escape(title)
    meta_right = t("rack_svg_meta", lang, version=html.escape(version))
    if mod_date:
        meta_right += t("rack_svg_meta_date", lang, mod_date=html.escape(mod_date))

    parts = [
        '<?xml version="1.0" encoding="UTF-8"?>',
        (
            f'<svg xmlns="http://www.w3.org/2000/svg" xmlns:xlink="http://www.w3.org/1999/xlink" '
            f'width="{int(round(canvas_w))}" height="{int(round(canvas_h))}" '
            f'viewBox="0 0 {int(round(canvas_w))} {int(round(canvas_h))}">'
        ),
        '<style>',
        f'  .arch-title {{ font-family: {font_css}; font-size: 20px; font-weight: 700; fill: #005073; }}',
        f'  .arch-meta {{ font-family: {font_css}; font-size: 11px; fill: #4B5563; }}',
        f'  .arch-rack-lbl {{ font-family: {font_css}; font-size: 14px; font-weight: 700; fill: #111827; }}',
        f'  text {{ font-family: {font_css}; }}',
        '</style>',
        f'<rect width="{int(round(canvas_w))}" height="{int(round(canvas_h))}" fill="#FFFFFF"/>',
        f'<text x="40" y="40" class="arch-title">{safe_title}</text>',
        f'<text x="{int(round(canvas_w)) - 40}" y="38" text-anchor="end" class="arch-meta">{meta_right}</text>',
        f'<line x1="40" y1="56" x2="{int(round(canvas_w)) - 40}" y2="56" stroke="#CBD5E1" stroke-width="1"/>',
    ]

    cur_x = start_x
    for rname, u_height, w, h, scoped in parsed:
        cx = cur_x + w / 2.0
        lbl = html.escape(f"{rname} ({u_height}U)")
        parts.append(f'<text x="{cx:.1f}" y="{header_top - 16:.1f}" text-anchor="middle" class="arch-rack-lbl">{lbl}</text>')

        def _patch_open(match: re.Match) -> str:
            tag = match.group(0)
            tag = re.sub(r'\s+(?:x|y|width|height)="[^"]*"', "", tag)
            if "viewBox=" not in tag:
                tag = tag[:-1] + f' viewBox="0 0 {w:g} {h:g}">'
            return tag[:-1] + f' x="{cur_x:.1f}" y="{header_top:.1f}" width="{w:g}" height="{h:g}">'

        patched = re.sub(r"<svg\b[^>]*>", _patch_open, scoped, count=1, flags=re.IGNORECASE | re.DOTALL)
        parts.append(patched)
        cur_x += w + col_gap

    parts.append(
        f'<text x="40" y="{int(round(canvas_h)) - 14}" class="arch-meta">'
        f'{html.escape(t("rack_svg_footer", lang, count=len(parsed)))}</text>'
    )
    parts.append("</svg>")
    return "\n".join(parts) + "\n"
