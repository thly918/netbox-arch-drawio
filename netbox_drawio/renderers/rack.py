"""Page 4: Rack Elevation Diagram.

Directly reads NetBox Rack + Device(position, u_height) to render accurate U-scale front elevations
using standard Rack icons from `network_icons.drawio`.
"""

from __future__ import annotations

import xml.etree.ElementTree as ET

from ..i18n import drawio_font_family, get_lang, t
from ..icon_library import IconLibrary
from ..models_data import DeviceNode, DiagramOptions, RackInfo, TopologyModel
from .xml_builder import (
    FONT_FAMILY,
    add_diagram_page,
    add_text,
    add_vertex,
    add_version_footer,
    resolve_version_meta,
)

U_HEIGHT_PX = 14.0
RACK_INNER_W = 200.0
RAIL_W = 14.0
CAP_H = 14.0


def _device_bezel_colors(dev: DeviceNode) -> tuple[str, str]:
    if dev.icon_key in ("firewall", "ot_firewall"):
        return "#FEE2E2", "#DC2626"
    if dev.icon_key in ("l3_switch", "l2_switch", "industrial_switch", "router"):
        return "#E0F2FE", "#0369A1"
    if dev.icon_key in ("file_storage",):
        return "#FEF3C7", "#B45309"
    if dev.icon_key in ("ups",):
        return "#ECFDF5", "#047857"
    return "#E5E7EB", "#374151"


def _draw_single_rack(
    root: ET.Element,
    rack: RackInfo,
    icons: IconLibrary,
    x: float,
    y: float,
    options: DiagramOptions,
) -> float:
    """Draw one rack elevation at (x, y) and return total height drawn."""
    lang = get_lang(options)
    ff = drawio_font_family(lang)
    rid = f"rack_{rack.id}"
    u_total = max(int(rack.u_height or 42), 12)
    body_h = u_total * U_HEIGHT_PX
    outer_w = RACK_INNER_W + 2 * RAIL_W

    # Rack Header (e.g. 机柜1-1 / 42 U)
    add_text(
        root,
        f"{rid}_hdr",
        f"{rack.name}<br>{u_total} U",
        x - 10,
        y - 46,
        outer_w + 20,
        40,
        font_size=14,
        font_color="#111827",
        bold=True,
        align="center",
        font_family=ff,
    )

    # Outer background + top/bottom silver caps + vertical rails
    add_vertex(
        root, f"{rid}_bg", "",
        "rounded=0;whiteSpace=wrap;html=1;fillColor=#FFFFFF;strokeColor=#334155;strokeWidth=1.5;",
        x, y + CAP_H, outer_w, body_h,
    )
    add_vertex(
        root, f"{rid}_cap_top", "",
        "rounded=0;whiteSpace=wrap;html=1;fillColor=#D1D5DB;gradientColor=#F9FAFB;gradientDirection=east;strokeColor=#334155;strokeWidth=1.5;",
        x, y, outer_w, CAP_H,
    )
    add_vertex(
        root, f"{rid}_cap_bot", "",
        "rounded=0;whiteSpace=wrap;html=1;fillColor=#D1D5DB;gradientColor=#F9FAFB;gradientDirection=east;strokeColor=#334155;strokeWidth=1.5;",
        x, y + CAP_H + body_h, outer_w, CAP_H,
    )
    add_vertex(
        root, f"{rid}_rail_l", "",
        "rounded=0;whiteSpace=wrap;html=1;fillColor=#E5E7EB;strokeColor=#64748B;strokeWidth=1;",
        x, y + CAP_H, RAIL_W, body_h,
    )
    add_vertex(
        root, f"{rid}_rail_r", "",
        "rounded=0;whiteSpace=wrap;html=1;fillColor=#E5E7EB;strokeColor=#64748B;strokeWidth=1;",
        x + RAIL_W + RACK_INNER_W, y + CAP_H, RAIL_W, body_h,
    )

    # U-slot tick marks every 5U on left rail
    for u in range(1, u_total + 1):
        if u == 1 or u % 5 == 0 or u == u_total:
            uy = y + CAP_H + (u_total - u) * U_HEIGHT_PX
            add_text(root, f"{rid}_u_{u}", str(u), x - 2, uy, RAIL_W + 2, U_HEIGHT_PX, font_size=9, font_color="#6B7280", align="center", font_family=ff)

    # Sort positioned devices top-down
    mounted = sorted(
        [d for d in rack.devices if d.position is not None],
        key=lambda d: -(d.position or 0),
    )
    unmounted = [d for d in rack.devices if d.position is None]

    for dev in mounted:
        pos = float(dev.position or 1)
        uh = max(1.0, float(dev.u_height or 1))
        dev_h = uh * U_HEIGHT_PX
        top_u = pos + uh - 1
        dev_y = y + CAP_H + (u_total - top_u) * U_HEIGHT_PX
        dev_x = x + RAIL_W
        cid = f"rack_dev_{dev.id}"

        # Use authentic Rack icons from icon_library for 1U switch / 1U server; crisp multi-U front panel otherwise
        if uh <= 1.2 and dev.icon_key in ("l3_switch", "l2_switch", "industrial_switch", "router"):
            icons.place_icon(
                root, "rack_switch", cid, dev_x, dev_y, label="", width=RACK_INNER_W, height=dev_h,
                style_overrides={"labelPosition": "center", "align": "center"},
            )
        elif uh <= 1.2 and dev.icon_key == "server":
            icons.place_icon(
                root, "rack_server_1u", cid, dev_x, dev_y, label="", width=RACK_INNER_W, height=dev_h,
                style_overrides={"labelPosition": "center", "align": "center"},
            )
        else:
            fill, stroke = _device_bezel_colors(dev)
            badge = f"{dev.role_name or dev.device_type}"[:22]
            add_vertex(
                root,
                cid,
                badge,
                (
                    f"rounded=0;whiteSpace=wrap;html=1;fillColor={fill};gradientColor=#FFFFFF;"
                    f"gradientDirection=south;strokeColor={stroke};strokeWidth=1.5;"
                    f"fontSize=10;fontColor=#111827;fontStyle=1;fontFamily={ff};"
                ),
                dev_x,
                dev_y,
                RACK_INNER_W,
                dev_h,
            )

        # Left U-height label (e.g. 1 U / 2 U / 4 U)
        u_txt = f"{int(uh) if uh == int(uh) else uh} U"
        add_text(
            root,
            f"{cid}_ulbl",
            u_txt,
            x - 56,
            dev_y + (dev_h - 16) / 2.0,
            48,
            16,
            font_size=11,
            font_color="#111827",
            bold=True,
            align="right",
            font_family=ff,
        )

        # Right device name + model + IP label
        r_parts = [f"<b>{dev.name}</b>"]
        extra = []
        if dev.device_type:
            extra.append(dev.device_type)
        if options.show_ip and dev.short_ip:
            extra.append(dev.short_ip)
        if extra:
            r_parts.append(f'<font style="font-size:9px;" color="#4B5563">{" | ".join(extra)}</font>')
        add_text(
            root,
            f"{cid}_rlbl",
            " ".join(r_parts) if uh <= 1.2 else "<br>".join(r_parts),
            x + outer_w + 12,
            dev_y + (dev_h - (18 if uh <= 1.2 else 28)) / 2.0,
            220,
            18 if uh <= 1.2 else 28,
            font_size=11,
            font_color="#111827",
            align="left",
            font_family=ff,
        )

    used_u = sum(max(1.0, float(d.u_height or 1)) for d in mounted)
    pct = (used_u / u_total * 100.0) if u_total else 0.0
    stat = t("rack_stat", lang, used=int(used_u), total=u_total, pct=pct, count=len(mounted))
    if unmounted:
        stat += t("rack_stat_unmounted", lang, count=len(unmounted))
    add_text(root, f"{rid}_stat", stat, x - 15, y + CAP_H * 2 + body_h + 8, outer_w + 180, 20, font_size=10, font_color="#4B5563", font_family=ff)
    return CAP_H * 2 + body_h + 36


def render_rack_diagram(
    mxfile: ET.Element,
    model: TopologyModel,
    icons: IconLibrary,
    options: DiagramOptions,
) -> None:
    """Render Page 4: Rack Elevation Diagram."""
    lang = get_lang(options)
    ff = drawio_font_family(lang)
    rack_title_base = t("rack_title", lang)
    racks = model.racks
    if not racks:
        root = add_diagram_page(mxfile, t("rack_tab", lang), "rack-elevation", 1000, 420)
        add_text(root, "rack_empty", t("rack_empty", lang), 80, 140, 840, 40, font_size=16, font_color="#6B7280", align="center", font_family=ff)
        return

    per_row = min(len(racks), 3)
    rows = (len(racks) + per_row - 1) // per_row
    rack_col_w = 500
    max_u = max(int(r.u_height or 42) for r in racks)
    row_h = int(max_u * U_HEIGHT_PX + 140)

    page_w = max(1160, per_row * rack_col_w + 100)
    page_h = int(130 + rows * row_h + 110)

    root = add_diagram_page(mxfile, t("rack_tab", lang), "rack-elevation", page_w, page_h)

    proj = options.project_title or model.site.project_name
    title_txt = f"{proj} {rack_title_base}" if proj else rack_title_base
    add_text(root, "rack_title", title_txt, 45, 16, 620, 34, font_size=20, font_color="#005073", bold=True, font_family=ff)
    ver, mdate, _, _, _ = resolve_version_meta(model.site, options)
    add_text(root, "rack_ver_top", t("meta_version_top", lang, version=ver, mod_date=mdate), page_w - 380, 22, 335, 24, font_size=10, font_color="#4B5563", align="right", font_family=ff)

    for idx, rack in enumerate(racks):
        r = idx // per_row
        c = idx % per_row
        rx = 100 + c * rack_col_w
        ry = 110 + r * row_h
        _draw_single_rack(root, rack, icons, rx, ry, options)

    # Legend for rack colors + version footer
    ly = page_h - 92
    items = [
        (t("rack_leg_switch", lang), "#E0F2FE", "#0369A1"),
        (t("rack_leg_fw", lang), "#FEE2E2", "#DC2626"),
        (t("rack_leg_server", lang), "#E5E7EB", "#374151"),
        (t("rack_leg_storage", lang), "#FEF3C7", "#B45309"),
    ]
    lx = 50
    step_r = 148 if lang == "en" else 130
    for i, (lbl, fill, stroke) in enumerate(items):
        add_vertex(root, f"rleg_b_{i}", "", f"rounded=0;whiteSpace=wrap;html=1;fillColor={fill};strokeColor={stroke};strokeWidth=1.5;", lx + i * step_r, ly + 8, 22, 14)
        add_text(root, f"rleg_t_{i}", lbl, lx + i * step_r + 28, ly + 5, 112 if lang == "en" else 96, 20, font_size=10, font_family=ff)

    add_version_footer(
        root,
        "rack_version_footer",
        page_w - 390,
        ly - 8,
        350,
        85,
        rack_title_base,
        model.site,
        options,
        t("rack_footer_desc", lang, count=len(racks)),
        align="right",
    )
