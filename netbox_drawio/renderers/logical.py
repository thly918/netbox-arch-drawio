"""Page 1: Logical Network Architecture Diagram (Auto L2 Flat / L3 Tiered).

Enforces outer-box connections for secops/cluster/dense terminal zones, barycenter ordering,
smart side labels (zero line-through-text), obstacle-avoiding orthogonal routing with track
spreading, collision-free edge label placement, and unified typography (>=9pt, 11pt devices).
"""

from __future__ import annotations

from collections import defaultdict
import xml.etree.ElementTree as ET

from ..i18n import (
    drawio_font_family,
    get_lang,
    join_sep,
    site_display_name,
    t,
    zone_vlabel,
)
from ..icon_library import IconLibrary
from ..models_data import (
    CableLink,
    DeviceNode,
    DiagramOptions,
    TopologyModel,
    ZONE_STYLE_MAP,
)
from .layout_engine import (
    EdgeRouteSpec,
    Obstacle,
    Rect,
    TRACK,
    measure_text_box,
    node_label_rect,
    order_by_barycenter,
    place_edge_labels,
    route_edges,
)
from .xml_builder import (
    DEVICE_FONT_SIZE,
    FONT_FAMILY,
    SECONDARY_FONT_SIZE,
    TITLE_FONT_SIZE,
    ZONE_FONT_SIZE,
    add_diagram_page,
    add_edge,
    add_legend_line,
    add_text,
    add_vertex,
    add_version_footer,
    add_zone_box,
    aggregate_parallel_bandwidth,
    data_flow_arrow_style,
    edge_corner_style,
    fmt_anchor,
    fmt_num,
    format_edge_label,
    infer_link_plane,
    resolve_version_meta,
    side_label_style,
)

ZONE_ORDER = [
    "production",
    "office",
    "management",
    "dmz",
    "wms_zone_a",
    "wms_zone_b",
    "wcs_zone_a",
    "wcs_zone_b",
]

DENSE_TERMINAL_THRESHOLD = 4


def _device_label(dev: DeviceNode, options: DiagramOptions, compact: bool = False) -> str:
    """Unified label: default is ONLY clean device name; optional 10pt IP line when show_ip=True."""
    lines = [dev.name]
    if not compact and options.show_ip and dev.short_ip:
        lines.append(f'<font style="font-size:10px;" color="#4B5563">{dev.short_ip}</font>')
    return "<br>".join(lines)


def _logical_edge_style(
    plane: str,
    extra: str = "",
    arrow_style: str = "",
    corner_style: str = "rounded",
    font_family: str = FONT_FAMILY,
) -> str:
    corner = edge_corner_style(corner_style)
    if plane == "stack":
        end_a = arrow_style or "endArrow=none;"
        return (
            f"{end_a}html=1;{corner}strokeColor=#000000;strokeWidth=5;"
            f"fontSize={SECONDARY_FONT_SIZE};fontColor=#111827;labelBackgroundColor=#FFFFFF;"
            f"fontFamily={font_family};{extra}"
        )
    if plane == "wireless":
        end_a = arrow_style or "endArrow=none;"
        return (
            f"html=1;{end_a}{corner}strokeColor=#00B050;strokeWidth=2;"
            f"dashed=1;dashPattern=4 4;fontSize={SECONDARY_FONT_SIZE};fontColor=#111827;"
            f"labelBackgroundColor=#FFFFFF;fontFamily={font_family};{extra}"
        )
    if plane in ("management", "bmc", "audit_log"):
        end_a = arrow_style or "endArrow=none;"
        return (
            f"html=1;{end_a}{corner}strokeColor=#FF0000;strokeWidth=2;"
            f"fontSize={SECONDARY_FONT_SIZE};fontColor=#111827;labelBackgroundColor=#FFFFFF;"
            f"fontFamily={font_family};{extra}"
        )
    if plane == "tap_mirror":
        end_a = arrow_style or "endArrow=none;"
        return (
            f"html=1;{end_a}{corner}strokeColor=#7C3AED;strokeWidth=2;"
            f"fontSize={SECONDARY_FONT_SIZE};fontColor=#111827;labelBackgroundColor=#FFFFFF;"
            f"fontFamily={font_family};{extra}"
        )
    if plane == "external_link":
        end_a = arrow_style or "endArrow=classic;endFill=1;endSize=7;"
        return (
            f"html=1;{end_a}{corner}strokeColor=#00AEEF;strokeWidth=2;"
            f"dashed=1;dashPattern=6 4;fontSize={SECONDARY_FONT_SIZE};fontColor=#111827;"
            f"labelBackgroundColor=#FFFFFF;fontFamily={font_family};{extra}"
        )
    if plane == "core_uplink":
        end_a = arrow_style or "endArrow=none;"
        return (
            f"html=1;{end_a}{corner}strokeColor=#00AEEF;strokeWidth=3;"
            f"fontSize={SECONDARY_FONT_SIZE};fontColor=#111827;labelBackgroundColor=#FFFFFF;"
            f"fontFamily={font_family};{extra}"
        )
    end_a = arrow_style or "endArrow=none;"
    return (
        f"html=1;{end_a}{corner}strokeColor=#00B050;strokeWidth=2;"
        f"fontSize={SECONDARY_FONT_SIZE};fontColor=#111827;labelBackgroundColor=#FFFFFF;"
        f"fontFamily={font_family};{extra}"
    )


def _icon_dims(dev: DeviceNode, compact: bool = False) -> tuple[float, float]:
    """Preserve authentic aspect ratios (especially landscape servers 110x46 -> 96x40)."""
    if compact:
        return 52.0, 74.0
    if dev.icon_key == "server":
        return 96.0, 40.0
    if dev.icon_key in ("firewall", "ot_firewall", "cloud", "ac"):
        return 90.0, 68.0
    if dev.icon_key == "tablet":
        return 76.0, 52.0
    if dev.icon_key == "pc":
        return 68.0, 64.0
    if dev.icon_key == "ap":
        return 68.0, 62.0
    if dev.icon_key in ("plc", "hmi", "ipc", "soc", "bastion", "service_monitor", "nms"):
        return 60.0, 74.0
    return 70.0, 70.0


def _paired_label_side(idx: int, count: int) -> str:
    """Smart label side for transit devices so vertical/bottom links never cross names."""
    if count <= 1:
        return "right"
    if count == 2:
        return "left" if idx == 0 else "right"
    return "left" if idx == 0 else "right"


def _slot_positions(n: int, span_px: float = 70.0, min_pad: float = 8.0, min_step: float = 14.0) -> list[float]:
    """Distribute `n` port anchors evenly in pixel space within [8px .. span-8px]."""
    if n <= 1:
        return [0.5]
    usable = max(1.0, span_px - 2.0 * min_pad)
    if n == 2:
        gap = min(usable, max(24.0, usable * 0.52))
        mid = span_px / 2.0
        return [round((mid - gap / 2.0) / span_px, 4), round((mid + gap / 2.0) / span_px, 4)]
    step = min(usable / (n - 1), max(min_step, usable * 0.72 / (n - 1)))
    total = step * (n - 1)
    start = (span_px - total) / 2.0
    return [round(max(min_pad / span_px, min(1.0 - min_pad / span_px, (start + i * step) / span_px)), 4) for i in range(n)]


def _compute_rect_anchors(
    edge_pairs: list[tuple[str, str, str]],
    node_rects: dict[str, Rect],
    forced_sides: dict[str, tuple[str, str]] | None = None,
    reserved_slots: dict[tuple[str, str], list[float]] | None = None,
) -> dict[str, tuple[float, float, float, float]]:
    """Assign pixel-spaced, fan-sorted exitX/exitY/entryX/entryY using gap-based facing sides."""
    side_buckets: dict[tuple[str, str], list[tuple[float, str, bool]]] = defaultdict(list)
    fixed: dict[str, dict[str, float]] = {}

    for ekey, src, dst in edge_pairs:
        sr = node_rects.get(src)
        dr = node_rects.get(dst)
        if not sr or not dr:
            continue
        if forced_sides and ekey in forced_sides:
            es, en = forced_sides[ekey]
        else:
            gx = max(dr.x - sr.right, sr.x - dr.right)
            gy = max(dr.y - sr.bottom, sr.y - dr.bottom)
            # Separate layers (clear vertical gap) ALWAYS connect bottom<->top so tracks stay in inter-layer corridors
            if gy >= 40.0:
                es, en = ("bottom", "top") if dr.cy >= sr.cy else ("top", "bottom")
            elif gx >= gy:
                es, en = ("right", "left") if dr.cx >= sr.cx else ("left", "right")
            else:
                es, en = ("bottom", "top") if dr.cy >= sr.cy else ("top", "bottom")
        if es in ("left", "right") and en in ("left", "right"):
            ex = 1.0 if es == "right" else 0.0
            nx = 0.0 if en == "left" else 1.0
            mid_y = (sr.cy + dr.cy) / 2.0
            ey = max(0.1, min(0.9, (mid_y - sr.y) / sr.h))
            ny = max(0.1, min(0.9, (mid_y - dr.y) / dr.h))
            fixed[ekey] = {"exitX": ex, "exitY": ey, "entryX": nx, "entryY": ny}
        else:
            side_buckets[(src, es)].append((dr.cx if es in ("top", "bottom") else dr.cy, ekey, True))
            side_buckets[(dst, en)].append((sr.cx if en in ("top", "bottom") else sr.cy, ekey, False))

    assigned: dict[str, dict[str, float]] = dict(fixed)
    for (nid, side), items in side_buckets.items():
        items_sorted = sorted(items, key=lambda t: (t[0], t[1]))
        nr = node_rects.get(nid)
        span = (nr.w if side in ("top", "bottom") else nr.h) if nr else 70.0
        res = (reserved_slots or {}).get((nid, side), [])
        if res:
            # Allocate slots including reserved anchors so no new anchor collides with a reserved one
            total_n = len(items_sorted) + len(res)
            all_slots = _slot_positions(total_n, span_px=span)
            avail = [p for p in all_slots if all(abs((p - rp) * span) >= 12.0 for rp in res)]
            if len(avail) >= len(items_sorted):
                slots = avail[:len(items_sorted)]
            else:
                slots = _slot_positions(len(items_sorted), span_px=span)
        else:
            slots = _slot_positions(len(items_sorted), span_px=span)
        for (_, ekey, is_src), pos in zip(items_sorted, slots):
            d = assigned.setdefault(ekey, {})
            if side == "top":
                fx, fy = pos, 0.0
            elif side == "bottom":
                fx, fy = pos, 1.0
            elif side == "left":
                fx, fy = 0.0, pos
            else:
                fx, fy = 1.0, pos
            if is_src:
                d["exitX"] = fx
                d["exitY"] = fy
            else:
                d["entryX"] = fx
                d["entryY"] = fy

    out: dict[str, tuple[float, float, float, float]] = {}
    for ekey, src, dst in edge_pairs:
        d = assigned.get(ekey, {})
        out[ekey] = (
            d.get("exitX", 0.5),
            d.get("exitY", 1.0),
            d.get("entryX", 0.5),
            d.get("entryY", 0.0),
        )
    return out


def _draw_logical_legend(
    root: ET.Element,
    icons: IconLibrary,
    x: float,
    y: float,
    used_zones: set[str],
    used_icons: set[str],
    used_links: set[str],
    cluster_legend_label: str = "",
    zone_label_overrides: dict[str, str] | None = None,
    lang: str = "zh",
) -> float:
    """Dynamic legend containing ONLY elements rendered on this page."""
    ff = drawio_font_family(lang)
    is_en = (lang == "en")
    link_specs = [
        ("core_uplink", t("log_leg_core_uplink", lang), "#00AEEF", 3, False, False),
        ("external_link", t("log_leg_external_link", lang), "#00AEEF", 2, True, True),
        ("business", t("log_leg_business", lang), "#00B050", 2, False, False),
        ("management", t("log_leg_management", lang), "#FF0000", 2, False, False),
        ("tap_mirror", t("log_leg_tap_mirror", lang), "#7C3AED", 2, False, False),
        ("stack", t("log_leg_stack", lang), "#000000", 5, False, False),
        ("wireless", t("log_leg_wireless", lang), "#00B050", 2, True, False),
    ]
    norm_links: set[str] = set()
    for lk in used_links:
        if lk in ("management", "bmc", "audit_log"):
            norm_links.add("management")
        else:
            norm_links.add(lk)
    shown_links = [ls for ls in link_specs if ls[0] in norm_links]
    two_col_links = len(shown_links) > 5

    legend_w = (984.0 if two_col_links else 910.0) if is_en else (964.0 if two_col_links else 880.0)
    legend_h = 138.0
    ov = zone_label_overrides or {}
    add_vertex(
        root,
        "legend_box",
        t("log_legend_title", lang),
        (
            f"rounded=0;whiteSpace=wrap;html=1;fillColor=#FFFFFF;strokeColor=#334155;"
            f"strokeWidth=2;fontSize=12;fontColor=#111827;align=left;verticalAlign=top;"
            f"spacingLeft=12;spacingTop=8;fontStyle=1;fontFamily={ff};"
        ),
        x,
        y,
        legend_w,
        legend_h,
    )

    add_text(root, "leg_area_heading", t("log_leg_area", lang), x + 14, y + 48, 44, 20, font_size=11, bold=True, font_family=ff)
    area_specs = [
        ("core_network", t("log_leg_area_core", lang), "#EAF4FF", "#1D70B8"),
        ("aggregation", t("log_leg_area_agg", lang), "#F8FAFC", "#CBD5E1"),
        ("server_pool", cluster_legend_label or t("log_cluster_default", lang), "#F8FAFC", "#64748B"),
        ("security_boundary", t("log_leg_area_sec_bnd", lang), "#FFF1F2", "#DC2626"),
        ("security_ops", t("log_leg_area_sec_ops", lang), "#FFFBEB", "#D97706"),
        ("production", ov.get("production", t("log_leg_area_prod", lang)), "#EFFAF1", "#2E7D32"),
        ("office", ov.get("office", t("log_leg_area_office", lang)), "#ECFEFF", "#00838F"),
        ("management", ov.get("management", t("log_leg_area_mgmt", lang)), "#FFF8E1", "#F57C00"),
        ("dmz", ov.get("dmz", t("log_leg_area_dmz", lang)), "#FFF7ED", "#EA580C"),
    ]
    shown_areas = [a for a in area_specs if a[0] in used_zones]
    for idx, (zkey, zlbl, zfill, zstroke) in enumerate(shown_areas[:8]):
        col = idx % 4
        row = idx // 4
        ax = x + 60 + col * 94
        ay = y + 32 + row * 34
        add_vertex(
            root,
            f"leg_area_{zkey}",
            zlbl,
            (
                f"rounded=1;whiteSpace=wrap;html=1;arcSize=6;fillColor={zfill};strokeColor={zstroke};"
                f"strokeWidth=2;fontSize={SECONDARY_FONT_SIZE};fontColor=#111827;"
                f"align=center;verticalAlign=middle;dashed=1;dashPattern=8 4;fontFamily={ff};"
            ),
            ax,
            ay,
            86,
            24,
        )

    dev_base_x = x + 444
    add_text(root, "leg_dev_heading", t("log_leg_device", lang), dev_base_x, y + 48, 48, 20, font_size=11, bold=True, font_family=ff)
    dev_specs = [
        ("l3_switch", t("log_leg_dev_l3", lang)),
        ("router", t("log_leg_dev_router", lang)),
        ("l2_switch", t("log_leg_dev_l2", lang)),
        ("firewall", t("log_leg_dev_fw", lang)),
        ("server", t("log_leg_dev_server", lang)),
    ]
    shown_devs = [d for d in dev_specs if d[0] in used_icons][:3]
    if not shown_devs:
        shown_devs = [("l3_switch", t("log_leg_dev_l3_fallback", lang)), ("l2_switch", t("log_leg_dev_l2", lang))]
    for idx, (ikey, dlbl) in enumerate(shown_devs):
        dx = dev_base_x + 48 + idx * 66
        add_text(root, f"leg_dev_lbl_{ikey}", dlbl, dx - 10, y + 26, 68, 18, font_size=SECONDARY_FONT_SIZE, font_color="#005073", bold=True, align="center", font_family=ff)
        if ikey == "server":
            icons.place_icon(root, ikey, f"leg_dev_icon_{ikey}", dx + 4, y + 54, label="", width=42, height=18, style_overrides={"fontFamily": ff})
        else:
            icons.place_icon(root, ikey, f"leg_dev_icon_{ikey}", dx + 9, y + 48, label="", width=32, height=32, style_overrides={"fontFamily": ff})

    link_base_x = x + 694
    add_text(root, "leg_link_heading", t("log_leg_link", lang), link_base_x, y + 48, 40, 20, font_size=11, bold=True, font_family=ff)
    if two_col_links:
        n_rows = (len(shown_links) + 1) // 2
        col_step = 122.0 if is_en else 118.0
        for idx, (lkey, llbl, color, lw, dashed, arrow) in enumerate(shown_links):
            col = idx // n_rows
            row = idx % n_rows
            lx0 = link_base_x + 40.0 + col * col_step
            ly = y + 24.0 + row * 24.0
            add_legend_line(root, f"leg_line_{lkey}", lx0, ly + 9, lx0 + 30, ly + 9, color=color, width=lw, dashed=dashed, arrow=arrow)
            add_text(root, f"leg_line_lbl_{lkey}", llbl, lx0 + 34, ly, 86 if is_en else 72, 18, font_size=SECONDARY_FONT_SIZE, font_family=ff)
    else:
        for idx, (lkey, llbl, color, lw, dashed, arrow) in enumerate(shown_links):
            ly = y + 20 + idx * 21
            add_legend_line(root, f"leg_line_{lkey}", link_base_x + 42, ly + 9, link_base_x + 92, ly + 9, color=color, width=lw, dashed=dashed, arrow=arrow)
            add_text(root, f"leg_line_lbl_{lkey}", llbl, link_base_x + 98, ly, 108 if is_en else 82, 18, font_size=SECONDARY_FONT_SIZE, font_family=ff)

    return legend_w


def _register_zone_title_obstacle(
    obstacles: list[Obstacle],
    cid: str,
    rect: Rect,
    value: str,
    font_size: float = ZONE_FONT_SIZE,
    align: str = "left",
    valign: str = "middle",
    spacing_left: float = 0.0,
    spacing_top: float = 0.0,
) -> None:
    if not value or not value.strip():
        return
    tw, th = measure_text_box(value, font_size)
    if tw <= 0 or th <= 0:
        return
    if align == "left":
        tx = rect.x + spacing_left
    elif align == "right":
        tx = rect.right - tw
    else:
        tx = rect.cx - tw / 2.0
    if valign == "top":
        ty = rect.y + spacing_top
    elif valign == "bottom":
        ty = rect.bottom - th
    else:
        ty = rect.cy - th / 2.0
    obstacles.append(Obstacle(Rect(tx, ty, tw, th), "zone_title", cid))


def render_logical_diagram(
    mxfile: ET.Element,
    model: TopologyModel,
    icons: IconLibrary,
    options: DiagramOptions,
) -> None:
    """Render Page 1: Logical Network Architecture Diagram (L2 Flat or L3 Tiered)."""

    lang = get_lang(options)
    ff = drawio_font_family(lang)
    phys_devs = [d for d in model.devices if not d.is_vm]
    dev_map = {d.id: d for d in phys_devs}

    external_devs = [d for d in phys_devs if d.net_layer == "external"]
    sec_devs = [d for d in phys_devs if d.net_layer == "security_boundary"]
    border_fws = [d for d in sec_devs if d.icon_key != "ot_firewall"]
    ot_fws = [d for d in sec_devs if d.icon_key == "ot_firewall"]
    core_devs = [d for d in phys_devs if d.net_layer in ("core", "core_agg")]
    router_devs = [d for d in core_devs if d.icon_key == "router"]
    core_sw_devs = [d for d in core_devs if d.icon_key != "router"]
    agg_devs = [d for d in phys_devs if d.net_layer == "aggregation"]
    access_devs = [d for d in phys_devs if d.net_layer == "access"]
    terminal_devs = [d for d in phys_devs if d.net_layer == "terminal"]
    secops_devs = [d for d in phys_devs if d.net_layer == "security_ops"]
    phys_pool = [d for d in phys_devs if d.net_layer == "resource_pool"]
    vm_pool = [d for d in model.devices if d.is_vm]

    has_vm_cluster = bool(vm_pool)
    cluster_names = sorted({v.cluster_name for v in vm_pool if v.cluster_name})
    cluster_title = " / ".join(cluster_names) if cluster_names else t("log_cluster_default", lang)

    if options.force_logical_tier == "l3":
        is_l3 = True
    elif options.force_logical_tier == "l2":
        is_l3 = False
    else:
        is_l3 = len(agg_devs) > 0

    has_core_agg = any(d.net_layer == "core_agg" for d in core_devs) and not is_l3
    separate_router_row = bool(router_devs and core_sw_devs)

    # Build adjacency map from real cables
    adj_map: dict[int, set[int]] = defaultdict(set)
    for c in model.cables:
        adj_map[c.a_device_id].add(c.b_device_id)
        adj_map[c.b_device_id].add(c.a_device_id)

    # Build access zone buckets
    access_by_id = {d.id: d for d in access_devs}
    zones_access: dict[str, list[DeviceNode]] = defaultdict(list)
    zones_term: dict[str, list[DeviceNode]] = defaultdict(list)
    zones_servers: dict[str, list[DeviceNode]] = defaultdict(list)
    server_parent_access: dict[int, int] = {}
    core_phys_servers: list[DeviceNode] = []

    for d in terminal_devs:
        zones_term[d.security_zone or "production"].append(d)
    has_srv_pool_terms = "server_pool" in zones_term
    srv_pool_acc_ids: set[int] = set()
    for d in access_devs:
        if (d.security_zone or "") == "server_pool" and has_vm_cluster and not has_srv_pool_terms:
            srv_pool_acc_ids.add(d.id)
            continue
        zones_access[d.security_zone or "production"].append(d)

    if not has_vm_cluster and phys_pool:
        for srv in phys_pool:
            linked_access = [access_by_id[pid] for pid in adj_map.get(srv.id, ()) if pid in access_by_id]
            if linked_access:
                parent_sw = linked_access[0]
                server_parent_access[srv.id] = parent_sw.id
                zones_servers[parent_sw.security_zone or "production"].append(srv)
            else:
                core_phys_servers.append(srv)

    active_zones = list(dict.fromkeys(
        [z for z in ZONE_ORDER if z in zones_access or z in zones_term or z in zones_servers]
        + [z for z in sorted(set(zones_access) | set(zones_term) | set(zones_servers)) if z not in ZONE_ORDER]
    ))

    # Helper to estimate outer label width for safe padding
    def _est_lbl_w(dev: DeviceNode) -> float:
        w, _ = measure_text_box(_device_label(dev, options), DEVICE_FONT_SIZE)
        return max(w, 60.0)

    # Compute horizontal widths per zone with generous room for outer LEFT/RIGHT access switch labels
    zone_widths: dict[str, float] = {}
    zone_sw_step: dict[str, float] = {}
    for z in active_zones:
        sws = zones_access[z]
        tms = zones_term[z]
        srvs = zones_servers[z]
        n_sw = len(sws)
        n_tm = len(tms)
        n_sv = len(srvs)
        max_sw_lbl = max((_est_lbl_w(d) for d in sws), default=70.0)
        if n_sw == 2:
            sw_step = 190.0 if (options.show_ip or max_sw_lbl > 76.0) else 165.0
            sw_needed = sw_step + 70.0 + 2.0 * (max_sw_lbl + 18.0) + 28.0
        elif n_sw > 2:
            sw_step = max(175.0, max_sw_lbl + 96.0)
            sw_needed = (n_sw - 1) * sw_step + 70.0 + 2.0 * (max_sw_lbl + 18.0) + 28.0
        else:
            sw_step = 165.0
            sw_needed = 300.0 + max_sw_lbl
        zone_sw_step[z] = sw_step
        z_vlbl_est = zone_vlabel(z, lang) if tms else zone_vlabel("servers_short", lang)
        z_tw_est, _ = measure_text_box(z_vlbl_est, ZONE_FONT_SIZE)
        z_left_pad_est = max(32.0, z_tw_est + 14.0)
        if n_tm > DENSE_TERMINAL_THRESHOLD:
            tm_cols = min(n_tm, 5)
            tm_needed = tm_cols * 96.0 + z_left_pad_est + 36.0
        else:
            # Give extra horizontal spacing when wireless labels sit between terminals
            tm_needed = n_tm * 144.0 + 82.0
        sv_needed = n_sv * 170.0 + 80.0
        zone_widths[z] = max(360.0, sw_needed, tm_needed, sv_needed)

    zone_gap = 36.0
    zones_total_w = sum(zone_widths.values()) + max(0, len(active_zones) - 1) * zone_gap

    # Core row geometry: LEFT secops box, CENTER core switches (with outer label margin), RIGHT cluster/server box
    ops_cols = 2 if len(secops_devs) > 3 else 1
    ops_rows = (len(secops_devs) + ops_cols - 1) // ops_cols if secops_devs else 0
    ops_box_w = (ops_cols * 124.0 + 44.0) if secops_devs else 0.0
    ops_box_h = max(168.0, 46.0 + ops_rows * 94.0) if secops_devs else 0.0

    vm_cols = min(max(len(vm_pool), 1), 4)
    vm_rows = (len(vm_pool) + vm_cols - 1) // vm_cols if has_vm_cluster else 0
    cluster_w = max(370.0, vm_cols * 110.0 + 36.0) if has_vm_cluster else 0.0
    cluster_h = max(168.0, 68.0 + vm_rows * 94.0) if has_vm_cluster else 0.0

    phys_core_cols = min(max(len(core_phys_servers), 1), 3)
    phys_core_rows = (len(core_phys_servers) + phys_core_cols - 1) // phys_core_cols if core_phys_servers else 0
    phys_core_w = max(230.0, phys_core_cols * 140.0 + 40.0) if core_phys_servers else 0.0
    phys_core_h = (56.0 + phys_core_rows * 84.0) if core_phys_servers else 0.0

    right_box_w = cluster_w if has_vm_cluster else phys_core_w
    right_box_h = cluster_h if has_vm_cluster else phys_core_h

    core_sw_lbl_max = max((_est_lbl_w(d) for d in core_sw_devs), default=80.0)
    core_sw_step = max(185.0, core_sw_lbl_max + 92.0) if len(core_sw_devs) > 2 else 190.0
    core_sw_span = max(0, len(core_sw_devs) - 1) * core_sw_step + 70.0
    # Leave generous horizontal room for outer labels + horizontal edge labels (SPAN镜像 / SSH/RDP审计)
    wing_gap = max(230.0, core_sw_lbl_max + 150.0) if (ops_box_w or right_box_w) else 80.0
    if ops_box_w or right_box_w:
        core_center_total = core_sw_span + 2.0 * wing_gap
        # Symmetric around center_x
        half_needed = core_sw_span / 2.0 + wing_gap + max(ops_box_w, right_box_w) + 56.0
        core_needed_w = half_needed * 2.0
    else:
        core_needed_w = max(560.0, core_sw_span + 2.0 * (core_sw_lbl_max + 48.0))

    band_w = max(1240.0, zones_total_w + 96.0, core_needed_w)
    page_w = band_w + 90.0
    band_x = 45.0
    center_x = page_w / 2.0

    # Vertical bands (generous inter-band corridors for 100% orthogonal parallel tracks)
    y_cloud = 54.0
    y_sec = 156.0
    sec_h = 112.0 if border_fws else 0.0

    y_core = (y_sec + sec_h + 78.0) if border_fws else 154.0
    core_center_h = 248.0 if separate_router_row else 164.0
    core_h = max(core_center_h, ops_box_h + 44.0, right_box_h + 44.0)
    if not separate_router_row and not ops_box_w and not right_box_w:
        core_h = 164.0
    y_cursor = y_core + core_h + 84.0

    show_ot_row = bool(ot_fws) and not is_l3
    y_ot_row = y_cursor
    ot_row_h = 116.0 if show_ot_row else 0.0
    if show_ot_row:
        y_cursor += ot_row_h + 80.0

    y_agg = y_cursor
    agg_h = 122.0 if is_l3 else 0.0
    if is_l3:
        y_cursor += agg_h + 88.0

    has_access_band = bool(active_zones)
    has_any_zone_subbox = any(zones_term[z] or zones_servers[z] for z in active_zones)
    has_dense_term = any(len(zones_term[z]) > DENSE_TERMINAL_THRESHOLD for z in active_zones)
    max_dense_rows = max(
        ((len(zones_term[z]) + 4) // 5 for z in active_zones if len(zones_term[z]) > DENSE_TERMINAL_THRESHOLD),
        default=1,
    )
    y_access = y_cursor
    if has_access_band:
        has_term_any = any(zones_term[z] for z in active_zones)
        if has_dense_term:
            term_box_h = max(124.0, 26.0 + max_dense_rows * 106.0)
            access_h = 162.0 + term_box_h + 24.0
        else:
            access_h = 304.0 if has_term_any else (272.0 if has_any_zone_subbox else 142.0)
        y_cursor += access_h + 36.0
    else:
        access_h = 0.0
        y_cursor += 28.0

    y_legend = y_cursor
    page_h = int(y_legend + 168.0)

    tier_name = t("log_tier_l3" if is_l3 else "log_tier_l2", lang)
    tab_name = t("log_tab_l3" if is_l3 else "log_tab_l2", lang)
    proj = options.project_title or model.site.project_name
    full_title = f"{proj} {tier_name}" if proj else tier_name

    root = add_diagram_page(mxfile, tab_name, "logical-network", int(page_w), page_h)

    add_text(root, "title", full_title, 45, 14, 720, 32, font_size=TITLE_FONT_SIZE, font_color="#005073", bold=True, font_family=ff)
    ver, mdate, _, _, _ = resolve_version_meta(model.site, options)
    add_text(root, "version_top", t("meta_version_top", lang, version=ver, mod_date=mdate), page_w - 385, 20, 340, 22, font_size=SECONDARY_FONT_SIZE, font_color="#4B5563", align="right", font_family=ff)

    node_ids: dict[int, str] = {}
    node_rects: dict[str, Rect] = {}
    obstacles: list[Obstacle] = []
    zone_borders: list[Rect] = []
    used_zones: set[str] = set()
    used_icons: set[str] = set()
    used_links: set[str] = set()
    zone_label_overrides: dict[str, str] = {}
    direct_edges: list[tuple[str, str, str, str, str, str, dict | None]] = []
    # tuple: (edge_id, src_id, dst_id, plane, label, arrow_style, explicit_anchors_dict)

    def _place_dev(
        dev: DeviceNode,
        cid: str,
        x: float,
        y: float,
        w: float,
        h: float,
        label_side: str = "bottom",
        compact: bool = False,
        font_size: int = DEVICE_FONT_SIZE,
        min_label_width: float | None = None,
    ) -> None:
        lbl = _device_label(dev, options, compact=compact)
        is_grp = icons.get(dev.icon_key).is_group
        ov = {"fontFamily": ff} if is_grp else {**side_label_style(label_side, font_size=font_size, spacing=6), "fontFamily": ff}
        icons.place_icon(
            root, dev.icon_key, cid, x, y, label=lbl, width=w, height=h,
            style_overrides=ov, label_font_size=font_size, min_label_width=min_label_width,
        )
        nr = Rect(x, y, w, h)
        node_rects[cid] = nr
        if is_grp:
            # Composite groups: register icon body & bottom label separately
            body_h = max(24.0, h - 26.0)
            obstacles.append(Obstacle(Rect(x, y, w, body_h), "node", cid))
            tw, th = measure_text_box(lbl, font_size)
            obstacles.append(Obstacle(Rect(x + (w - tw) / 2.0, y + body_h + 2.0, tw, th), "label", cid))
        else:
            obstacles.append(Obstacle(nr, "node", cid))
            lr = node_label_rect(nr, lbl, label_side, font_size, spacing=6.0 if label_side in ("left", "right") else 3.0)
            if lr:
                obstacles.append(Obstacle(lr, "label", cid))
        used_icons.add(dev.icon_key)

    # 1. External Network (Cloud) - RIGHT label so vertical bottom links never cut text
    cloud_ids: list[str] = []
    if external_devs:
        total_cw = len(external_devs) * 160.0 - 70.0
        cx0 = center_x - total_cw / 2.0
        for i, d in enumerate(external_devs):
            cid = f"dev_{d.id}"
            node_ids[d.id] = cid
            cloud_ids.append(cid)
            w, h = _icon_dims(d)
            _place_dev(d, cid, cx0 + i * 160.0, y_cloud, w, h, label_side=_paired_label_side(i, len(external_devs)))
    else:
        cid = "external_cloud_virtual"
        cloud_ids.append(cid)
        ext_lbl = t("log_external_net", lang)
        icons.place_icon(
            root, "cloud", cid, center_x - 45.0, y_cloud, label=ext_lbl, width=90, height=64,
            style_overrides={**side_label_style("right", DEVICE_FONT_SIZE, spacing=6), "fontFamily": ff}, label_font_size=DEVICE_FONT_SIZE,
        )
        nr = Rect(center_x - 45.0, y_cloud, 90.0, 64.0)
        node_rects[cid] = nr
        obstacles.append(Obstacle(nr, "node", cid))
        lr = node_label_rect(nr, ext_lbl, "right", DEVICE_FONT_SIZE, spacing=6.0)
        if lr:
            obstacles.append(Obstacle(lr, "label", cid))
        used_icons.add("cloud")

    # 2. Border Security Boundary Band (cohesive outer container for cross-box links)
    border_fw_ids = {d.id for d in border_fws}
    ot_fw_ids = {d.id for d in ot_fws}
    if border_fws:
        max_fw_lbl = max((_est_lbl_w(d) for d in border_fws), default=70.0)
        fw_step = max(185.0, max_fw_lbl + 100.0) if len(border_fws) > 2 else 190.0
        fw_span = (len(border_fws) - 1) * fw_step + 90.0
        sec_w = max(390.0, fw_span + 2.0 * (max_fw_lbl + 32.0) + 42.0)
        sec_x = center_x - sec_w / 2.0
        sec_rect = Rect(sec_x, y_sec, sec_w, sec_h)
        sec_vlbl = zone_vlabel("security_boundary", lang)
        add_zone_box(
            root, "security_boundary", sec_vlbl, sec_x, y_sec, sec_w, sec_h,
            fill="#FFF1F2", stroke="#DC2626", font_size=ZONE_FONT_SIZE, spacing_left=6, font_family=ff,
        )
        node_rects["security_boundary"] = sec_rect
        zone_borders.append(sec_rect)
        _register_zone_title_obstacle(obstacles, "security_boundary", sec_rect, sec_vlbl, ZONE_FONT_SIZE, "left", "middle", spacing_left=6)
        used_zones.add("security_boundary")
        fx0 = sec_x + 28.0 + (sec_w - 36.0 - fw_span) / 2.0
        for i, d in enumerate(border_fws):
            cid = f"dev_{d.id}"
            node_ids[d.id] = cid
            w, h = _icon_dims(d)
            _place_dev(d, cid, fx0 + i * fw_step, y_sec + (sec_h - h) / 2.0, w, h, label_side=_paired_label_side(i, len(border_fws)))
        if not external_devs:
            direct_edges.append((
                "virt_ext_security_boundary",
                cloud_ids[0],
                "security_boundary",
                "external_link",
                "",
                "",
                {"exitX": 0.5, "exitY": 1.0, "entryX": 0.5, "entryY": 0.0},
            ))

    # 3. Core Layer Band
    core_vlabel = zone_vlabel("core_agg" if has_core_agg else "core_network", lang)
    core_area_rect = Rect(band_x, y_core, band_w, core_h)
    add_zone_box(
        root, "core_area", core_vlabel, band_x, y_core, band_w, core_h,
        fill="#EAF4FF", stroke="#1D70B8", font_size=ZONE_FONT_SIZE, spacing_left=6, font_family=ff,
    )
    zone_borders.append(core_area_rect)
    _register_zone_title_obstacle(obstacles, "core_area", core_area_rect, core_vlabel, ZONE_FONT_SIZE, "left", "middle", spacing_left=6)
    used_zones.add("core_network")

    # 3a. Routers sub-row (when both router & core switches exist)
    if separate_router_row:
        r_span = (len(router_devs) - 1) * 185.0 + 70.0
        rx0 = center_x - r_span / 2.0
        ry = y_core + 24.0
        for i, d in enumerate(router_devs):
            cid = f"dev_{d.id}"
            node_ids[d.id] = cid
            w, h = _icon_dims(d)
            _place_dev(d, cid, rx0 + i * 185.0, ry, w, h, label_side=_paired_label_side(i, len(router_devs)))
        core_sw_y = ry + 114.0
    else:
        core_sw_y = y_core + (core_h - 70.0) / 2.0

    # 3b. Core switches (centered on the unified axis, outer LEFT/RIGHT labels)
    sw_list = core_sw_devs if core_sw_devs else router_devs
    core_sw_ids: list[str] = []
    sw_span = max(0, len(sw_list) - 1) * core_sw_step + 70.0
    csx0 = center_x - sw_span / 2.0
    for i, d in enumerate(sw_list):
        cid = f"dev_{d.id}"
        node_ids[d.id] = cid
        core_sw_ids.append(cid)
        w, h = _icon_dims(d)
        _place_dev(d, cid, csx0 + i * core_sw_step, core_sw_y, w, h, label_side=_paired_label_side(i, len(sw_list)))

    # 3c. Optional LEFT wing: Security Ops outer box (aggregate links horizontally to core_sw_ids[0]!)
    ops_id_set = {d.id for d in secops_devs}
    if secops_devs:
        ox = band_x + 42.0
        oy = y_core + (core_h - ops_box_h) / 2.0
        secops_box_lbl = t("log_secops_box", lang)
        add_zone_box(
            root, "secops_pool", secops_box_lbl, ox, oy, ops_box_w, ops_box_h,
            fill="#FFFBEB", stroke="#D97706", font_size=12, align="center", valign="top",
            spacing_left=0, spacing_top=8, font_color="#B45309", font_family=ff,
        )
        ops_rect = Rect(ox, oy, ops_box_w, ops_box_h)
        node_rects["secops_pool"] = ops_rect
        zone_borders.append(ops_rect)
        # Register secops_pool body as obstacle so non-secops edges never cut across its appliances!
        obstacles.append(Obstacle(ops_rect, "node", "secops_pool"))
        _register_zone_title_obstacle(obstacles, "secops_pool", ops_rect, secops_box_lbl, 12, "center", "top", spacing_top=8)
        used_zones.add("security_ops")
        for idx, d in enumerate(secops_devs):
            r = idx // ops_cols
            c = idx % ops_cols
            cid = f"dev_{d.id}"
            node_ids[d.id] = cid
            w, h = 54.0, 76.0
            step_x = (ops_box_w - 24.0) / ops_cols
            ix = ox + 12.0 + c * step_x + (step_x - w) / 2.0
            iy = oy + 38.0 + r * 92.0
            icons.place_icon(root, d.icon_key, cid, ix, iy, label=_device_label(d, options, compact=True), width=w, height=h, label_font_size=SECONDARY_FONT_SIZE, min_label_width=96)
            used_icons.add(d.icon_key)

        # Aggregate real cables between secops_devs and core switches by link_plane
        core_sw_id_set = {d.id for d in sw_list}
        ops_plane_cables: dict[str, list[CableLink]] = defaultdict(list)
        for c in model.cables:
            if (c.a_device_id in ops_id_set and c.b_device_id in core_sw_id_set) or (
                c.b_device_id in ops_id_set and c.a_device_id in core_sw_id_set
            ):
                da, db = dev_map.get(c.a_device_id), dev_map.get(c.b_device_id)
                pl = infer_link_plane(c, da, db)
                norm_pl = "tap_mirror" if pl == "tap_mirror" else "audit_log"
                ops_plane_cables[norm_pl].append(c)

        if ops_plane_cables and core_sw_ids:
            left_core_cid = core_sw_ids[0]
            lc_rect = node_rects[left_core_cid]
            plane_order = [p for p in ("tap_mirror", "audit_log") if p in ops_plane_cables]
            # Place horizontal lines cleanly ABOVE and BELOW left core switch's LEFT label!
            if len(plane_order) == 1:
                y_targets = [lc_rect.y + 8.0]
            else:
                y_targets = [lc_rect.y + 8.0, lc_rect.bottom - 8.0]
            for p_idx, pl in enumerate(plane_order):
                cables = ops_plane_cables[pl]
                protos = list(dict.fromkeys(c.protocol for c in cables if c.protocol))
                lbl_parts = []
                if options.show_bandwidth:
                    agg_bw = aggregate_parallel_bandwidth(cables)
                    if agg_bw:
                        lbl_parts.append(agg_bw)
                if options.show_protocol and protos:
                    lbl_parts.append(" / ".join(protos))
                lbl = " ".join(lbl_parts)
                ty = y_targets[min(p_idx, len(y_targets) - 1)]
                exit_y = max(0.08, min(0.92, (ty - oy) / ops_box_h))
                entry_y = max(0.08, min(0.92, (ty - lc_rect.y) / lc_rect.h))
                direct_edges.append((
                    f"ops_agg_{pl}",
                    "secops_pool",
                    left_core_cid,
                    pl,
                    lbl,
                    "",
                    {"exitX": 1.0, "exitY": exit_y, "entryX": 0.0, "entryY": entry_y},
                ))

    # 3d. Optional RIGHT wing: REAL VM Cluster box (outer horizontal link to rightmost core switch)
    cluster_legend_label = ""
    if has_vm_cluster:
        px = band_x + band_w - cluster_w - 24.0
        py = y_core + (core_h - cluster_h) / 2.0
        add_zone_box(
            root, "cluster_pool", "", px, py, cluster_w, cluster_h,
            fill="#F8FAFC", stroke="#64748B", font_size=12, align="left", valign="top",
            spacing_left=12, spacing_top=8,
        )
        cl_rect = Rect(px, py, cluster_w, cluster_h)
        node_rects["cluster_pool"] = cl_rect
        zone_borders.append(cl_rect)
        obstacles.append(Obstacle(cl_rect, "node", "cluster_pool"))
        used_zones.add("server_pool")
        cluster_legend_label = cluster_title[:12]
        host_names = [d.name for d in phys_pool]
        title_html = t("log_cluster_title", lang, name=cluster_title)
        add_text(root, "cluster_title", title_html, px + 16, py + 8, cluster_w - 32, 22, font_size=12, font_color="#005073", bold=True, font_family=ff)
        tw, th = measure_text_box(title_html, 12)
        obstacles.append(Obstacle(Rect(px + 16, py + 8, tw, th), "zone_title", "cluster_title"))
        if host_names:
            hosts_joined = join_sep(lang).join(host_names[:4]) + (t("etc_suffix", lang) if len(host_names) > 4 else "")
            sub_txt = t("log_cluster_hosts", lang, hosts=hosts_joined)
            add_text(root, "cluster_sub", sub_txt, px + 16, py + 28, cluster_w - 32, 18, font_size=SECONDARY_FONT_SIZE, font_color="#64748B", font_family=ff)

        y_vm_start = py + (52.0 if host_names else 40.0)
        cell_w = (cluster_w - 28.0) / vm_cols
        for idx, d in enumerate(vm_pool):
            r = idx // vm_cols
            c = idx % vm_cols
            cid = f"vm_{d.id}"
            w, h = _icon_dims(d, compact=True)
            ix = px + 14.0 + c * cell_w + (cell_w - w) / 2.0
            iy = y_vm_start + r * 92.0
            icons.place_icon(root, d.icon_key, cid, ix, iy, label=_device_label(d, options, compact=True), width=w, height=h, label_font_size=SECONDARY_FONT_SIZE, min_label_width=96)
            used_icons.add(d.icon_key)

        for _sdid in srv_pool_acc_ids:
            node_ids[_sdid] = "cluster_pool"
        phys_pool_ids = {d.id for d in phys_pool} | srv_pool_acc_ids
        has_host_link = any(
            (c.a_device_id in {s.id for s in sw_list} and c.b_device_id in phys_pool_ids)
            or (c.b_device_id in {s.id for s in sw_list} and c.a_device_id in phys_pool_ids)
            for c in model.cables
        )
        if has_host_link and core_sw_ids:
            right_cid = core_sw_ids[-1]
            rc_rect = node_rects[right_cid]
            # Align strictly horizontally, clearing right core switch's RIGHT label!
            ty = rc_rect.y + 10.0
            exit_y = max(0.08, min(0.92, (ty - rc_rect.y) / rc_rect.h))
            entry_y = max(0.08, min(0.92, (ty - py) / cluster_h))
            direct_edges.append((
                f"link_core_cluster_{right_cid}",
                right_cid,
                "cluster_pool",
                "core_uplink",
                "",
                "",
                {"exitX": 1.0, "exitY": exit_y, "entryX": 0.0, "entryY": entry_y},
            ))

    elif core_phys_servers:
        px = band_x + band_w - phys_core_w - 24.0
        py = y_core + (core_h - phys_core_h) / 2.0
        psrv_lbl = t("log_phys_servers", lang)
        add_zone_box(
            root, "phys_srv_zone", psrv_lbl, px, py, phys_core_w, phys_core_h,
            fill="#F8FAFC", stroke="#64748B", font_size=12, align="left", valign="top",
            spacing_left=12, spacing_top=8, font_color="#334155", font_family=ff,
        )
        _register_zone_title_obstacle(obstacles, "phys_srv_zone", Rect(px, py, phys_core_w, phys_core_h), psrv_lbl, 12, "left", "top", spacing_left=12, spacing_top=8)
        used_zones.add("server_pool")
        cluster_legend_label = psrv_lbl
        for idx, d in enumerate(core_phys_servers):
            r = idx // phys_core_cols
            c = idx % phys_core_cols
            cid = f"dev_{d.id}"
            node_ids[d.id] = cid
            w, h = _icon_dims(d)
            _place_dev(d, cid, px + 18.0 + c * 140.0, py + 42.0 + r * 84.0, w, h, label_side="bottom")

    # 4. Aggregation Layer Band (L3) + Industrial Boundary
    if is_l3:
        if ot_fws:
            max_ot_lbl = max((_est_lbl_w(d) for d in ot_fws), default=70.0)
            ot_step = 195.0
            ot_span = (len(ot_fws) - 1) * ot_step + 90.0
            ot_w = max(360.0, ot_span + 78.0)
            agg_x = band_x + ot_w + 34.0
            agg_w = band_w - ot_w - 34.0
            ot_rect = Rect(band_x, y_agg, ot_w, agg_h)
            ot_vlbl = zone_vlabel("ot_security_boundary", lang)
            add_zone_box(
                root, "ot_security_boundary", ot_vlbl, band_x, y_agg, ot_w, agg_h,
                fill="#FFF1F2", stroke="#DC2626", font_size=12, spacing_left=6, font_family=ff,
            )
            node_rects["ot_security_boundary"] = ot_rect
            zone_borders.append(ot_rect)
            _register_zone_title_obstacle(obstacles, "ot_security_boundary", ot_rect, ot_vlbl, 12, "left", "middle", spacing_left=6)
            used_zones.add("security_boundary")
            ot_ordered = order_by_barycenter(
                ot_fws, lambda d: d.id,
                lambda did: [node_rects[node_ids[p]].cx for p in adj_map.get(did, ()) if p in node_ids],
            )
            ofx0 = band_x + 28.0 + (ot_w - 36.0 - ot_span) / 2.0
            for i, d in enumerate(ot_ordered):
                cid = f"dev_{d.id}"
                node_ids[d.id] = cid
                w, h = _icon_dims(d)
                # Leaf (only top links to core) -> BOTTOM label
                _place_dev(d, cid, ofx0 + i * ot_step, y_agg + 16.0, w, h, label_side="bottom")
        else:
            agg_x = band_x
            agg_w = band_w
        agg_rect = Rect(agg_x, y_agg, agg_w, agg_h)
        agg_vlbl = zone_vlabel("aggregation", lang)
        add_zone_box(
            root, "agg_band", agg_vlbl, agg_x, y_agg, agg_w, agg_h,
            fill="#F8FAFC", stroke="#CBD5E1", font_size=ZONE_FONT_SIZE, spacing_left=6, font_family=ff,
        )
        zone_borders.append(agg_rect)
        _register_zone_title_obstacle(obstacles, "agg_band", agg_rect, agg_vlbl, ZONE_FONT_SIZE, "left", "middle", spacing_left=6)
        used_zones.add("aggregation")
        if agg_devs:
            max_agg_lbl = max((_est_lbl_w(d) for d in agg_devs), default=80.0)
            agg_step = max(185.0, max_agg_lbl + 94.0) if len(agg_devs) > 2 else 190.0
            agg_span = (len(agg_devs) - 1) * agg_step + 70.0
            ax0 = (center_x - agg_span / 2.0) if not ot_fws else (agg_x + (agg_w - agg_span) / 2.0)
            if ot_fws:
                ax0 = max(ax0, agg_x + 36.0 + max_agg_lbl + 18.0)
            agg_ordered = order_by_barycenter(
                agg_devs, lambda d: d.id,
                lambda did: [node_rects[node_ids[p]].cx for p in adj_map.get(did, ()) if p in node_ids],
            )
            for i, d in enumerate(agg_ordered):
                cid = f"dev_{d.id}"
                node_ids[d.id] = cid
                w, h = _icon_dims(d)
                _place_dev(d, cid, ax0 + i * agg_step, y_agg + (agg_h - h) / 2.0, w, h, label_side=_paired_label_side(i, len(agg_ordered)))
    elif show_ot_row:
        ot_step = 195.0
        ot_span = (len(ot_fws) - 1) * ot_step + 90.0
        ot_w = max(380.0, ot_span + 96.0)
        ot_x = center_x - ot_w / 2.0
        ot_rect = Rect(ot_x, y_ot_row, ot_w, ot_row_h)
        ot_vlbl2 = zone_vlabel("ot_security_boundary", lang)
        add_zone_box(
            root, "ot_security_boundary", ot_vlbl2, ot_x, y_ot_row, ot_w, ot_row_h,
            fill="#FFF1F2", stroke="#DC2626", font_size=ZONE_FONT_SIZE, spacing_left=6, font_family=ff,
        )
        node_rects["ot_security_boundary"] = ot_rect
        zone_borders.append(ot_rect)
        _register_zone_title_obstacle(obstacles, "ot_security_boundary", ot_rect, ot_vlbl2, ZONE_FONT_SIZE, "left", "middle", spacing_left=6)
        used_zones.add("security_boundary")
        ofx0 = ot_x + 28.0 + (ot_w - 36.0 - ot_span) / 2.0
        for i, d in enumerate(ot_fws):
            cid = f"dev_{d.id}"
            node_ids[d.id] = cid
            w, h = _icon_dims(d)
            _place_dev(d, cid, ofx0 + i * ot_step, y_ot_row + 16.0, w, h, label_side="bottom")

    # 5. Access Layer Band + Colored Business Zones
    collapsed_zone_map: dict[int, str] = {}  # terminal dev_id -> zone_<z> outer box id
    if has_access_band:
        access_rect = Rect(band_x, y_access, band_w, access_h)
        acc_vlbl = zone_vlabel("access", lang)
        add_zone_box(
            root, "access_band", acc_vlbl, band_x, y_access, band_w, access_h,
            fill="#FFFFFF", stroke="#CBD5E1", font_size=ZONE_FONT_SIZE, spacing_left=6, font_family=ff,
        )
        zone_borders.append(access_rect)
        _register_zone_title_obstacle(obstacles, "access_band", access_rect, acc_vlbl, ZONE_FONT_SIZE, "left", "middle", spacing_left=6)
        start_x = band_x + 38.0 + max(0.0, (band_w - 58.0 - zones_total_w) / 2.0)
        zx = start_x
        for z in active_zones:
            zw = zone_widths[z]
            zstyle = ZONE_STYLE_MAP.get(z, {"label": z, "vlabel": z, "fill": "#EFFAF1", "stroke": "#2E7D32"})
            used_zones.add(z)
            sws = zones_access[z]
            sw_x_centers: dict[int, float] = {}
            if sws:
                # Order access switches by barycenter of upstream peers (agg/core)
                sw_ordered = order_by_barycenter(
                    sws, lambda d: d.id,
                    lambda did: [node_rects[node_ids[p]].cx for p in adj_map.get(did, ()) if p in node_ids],
                )
                sw_step = zone_sw_step[z]
                sw_span = (len(sw_ordered) - 1) * sw_step + 70.0
                sx0 = zx + (zw - sw_span) / 2.0
                for i, d in enumerate(sw_ordered):
                    cid = f"dev_{d.id}"
                    node_ids[d.id] = cid
                    w, h = _icon_dims(d)
                    x = sx0 + i * sw_step
                    y = y_access + 14.0
                    # Paired access switches use outer LEFT/RIGHT labels; single uses RIGHT
                    _place_dev(d, cid, x, y, w, h, label_side=_paired_label_side(i, len(sw_ordered)))
                    sw_x_centers[d.id] = x + w / 2.0

            tms = zones_term[z]
            srvs = zones_servers[z]
            if tms or srvs:
                zy = y_access + 160.0  # >= 76px clear gap below access switch bottoms for multi-track corridors!
                is_dense_zone = len(tms) > DENSE_TERMINAL_THRESHOLD
                if is_dense_zone:
                    tm_rows = (len(tms) + 4) // 5
                    zh = max(124.0, 26.0 + tm_rows * 106.0)
                else:
                    zh = 122.0 if tms else 92.0
                z_label = zone_vlabel(z, lang) if tms else zone_vlabel("servers_short", lang)
                if not tms and srvs:
                    zone_label_overrides[z] = t("log_leg_area_srv", lang)
                zid = f"zone_{z}"
                zrect = Rect(zx, zy, zw, zh)
                add_zone_box(
                    root, zid, z_label, zx, zy, zw, zh,
                    fill=zstyle["fill"], stroke=zstyle["stroke"], font_size=ZONE_FONT_SIZE, spacing_left=6, font_family=ff,
                )
                zone_borders.append(zrect)
                _register_zone_title_obstacle(obstacles, zid, zrect, z_label, ZONE_FONT_SIZE, "left", "middle", spacing_left=6)
                if tms:
                    if is_dense_zone:
                        node_rects[zid] = Rect(zx, zy, zw, zh)
                        z_tw_act, _ = measure_text_box(z_label, ZONE_FONT_SIZE)
                        left_pad = max(32.0, z_tw_act + 14.0)
                        cols = min(len(tms), 5)
                        cell_w = (zw - left_pad - 14.0) / cols
                        for i, d in enumerate(tms):
                            collapsed_zone_map[d.id] = zid
                            cid = f"dev_{d.id}"
                            r_i = i // cols
                            c_i = i % cols
                            w, h = _icon_dims(d)
                            ix = zx + left_pad + c_i * cell_w + (cell_w - w) / 2.0
                            iy = zy + 16.0 + r_i * 104.0
                            icons.place_icon(root, d.icon_key, cid, ix, iy, label=_device_label(d, options), width=w, height=h, label_font_size=DEVICE_FONT_SIZE)
                            used_icons.add(d.icon_key)
                    else:
                        # Sparse zone (<= 4 terminals): barycenter order under parent access switches!
                        tms_ordered = order_by_barycenter(
                            tms, lambda d: d.id,
                            lambda did: [sw_x_centers[p] for p in adj_map.get(did, ()) if p in sw_x_centers],
                        )
                        tm_step = min(148.0, (zw - 56.0) / max(len(tms_ordered), 1))
                        tm_span = (len(tms_ordered) - 1) * tm_step + 68.0
                        tx0 = zx + 30.0 + max(0.0, (zw - 38.0 - tm_span) / 2.0)
                        distinct_tm_ideals = True
                        if len(tms_ordered) == 2:
                            p0 = [sw_x_centers[p] for p in adj_map.get(tms_ordered[0].id, ()) if p in sw_x_centers]
                            p1 = [sw_x_centers[p] for p in adj_map.get(tms_ordered[1].id, ()) if p in sw_x_centers]
                            if not (p0 and p1) or abs((sum(p1) / len(p1)) - (sum(p0) / len(p0))) < max(tm_step, 110.0):
                                distinct_tm_ideals = False
                        placed_tm_xs: list[float] = []
                        for i, d in enumerate(tms_ordered):
                            cid = f"dev_{d.id}"
                            node_ids[d.id] = cid
                            w, h = _icon_dims(d)
                            parents_x = [sw_x_centers[p] for p in adj_map.get(d.id, ()) if p in sw_x_centers]
                            ix = tx0 + i * tm_step
                            if len(tms_ordered) <= 2 and parents_x and distinct_tm_ideals:
                                ideal_ix = sum(parents_x) / len(parents_x) - w / 2.0
                                if zx + 34.0 <= ideal_ix <= zx + zw - w - 16.0:
                                    if all(abs(ideal_ix - px_prev) >= w + 28.0 for px_prev in placed_tm_xs):
                                        ix = ideal_ix
                            placed_tm_xs.append(ix)
                            iy = zy + (zh - h - 22.0) / 2.0
                            _place_dev(d, cid, ix, iy, w, h, label_side="bottom")
                elif srvs:
                    used_positions: list[float] = []
                    for i, d in enumerate(srvs):
                        cid = f"dev_{d.id}"
                        node_ids[d.id] = cid
                        w, h = _icon_dims(d)
                        pid = server_parent_access.get(d.id)
                        if pid and pid in sw_x_centers:
                            ix = sw_x_centers[pid] - w / 2.0
                        else:
                            s_step = 165.0
                            s_span = (len(srvs) - 1) * s_step + w
                            ix = zx + 28.0 + (zw - 36.0 - s_span) / 2.0 + i * s_step
                        for ux in used_positions:
                            if abs(ix - ux) < w + 24.0:
                                ix = ux + w + 28.0
                        used_positions.append(ix)
                        _place_dev(d, cid, ix, zy + 14.0, w, h, label_side="bottom")
            zx += zw + zone_gap

    # 6. Aggregate parallel physical cables into clean logical edges
    def _map_outer_box(did: int, peer_id: int) -> str | None:
        if did in border_fw_ids and peer_id not in border_fw_ids and "security_boundary" in node_rects:
            return "security_boundary"
        if did in ot_fw_ids and peer_id not in ot_fw_ids and "ot_security_boundary" in node_rects:
            return "ot_security_boundary"
        return collapsed_zone_map.get(did) or node_ids.get(did)

    def _agg_edge_label(cables: list[CableLink]) -> tuple[str, str]:
        proto = next((c.protocol for c in cables if c.protocol), "")
        roles = {c.ha_role for c in cables if c.ha_role}
        ha_role = next(iter(roles)) if len(roles) == 1 else ""
        is_vpn = any(c.is_vpn for c in cables)
        agg_bw = aggregate_parallel_bandwidth(cables)
        parts: list[str] = []
        if is_vpn:
            parts.append("🔒VPN")
        if ha_role == "active":
            parts.append(t("ha_active", lang))
        elif ha_role == "standby":
            parts.append(t("ha_standby", lang))
        elif ha_role == "ha_sync":
            parts.append(t("ha_sync", lang))
        if options.show_bandwidth and agg_bw:
            parts.append(agg_bw)
        if options.show_protocol and proto:
            parts.append(proto)
        return " ".join(parts), data_flow_arrow_style(proto, enabled=options.show_protocol)

    grouped_cables: dict[tuple[str, str, str], list[CableLink]] = defaultdict(list)
    for cable in model.cables:
        da = dev_map.get(cable.a_device_id)
        db = dev_map.get(cable.b_device_id)
        if not da or not db:
            continue
        if has_vm_cluster and (
            da.net_layer == "resource_pool" or db.net_layer == "resource_pool"
            or da.id in srv_pool_acc_ids or db.id in srv_pool_acc_ids
        ):
            continue
        if secops_devs and ((da.id in ops_id_set and db.net_layer in ("core", "core_agg")) or (db.id in ops_id_set and da.net_layer in ("core", "core_agg"))):
            continue
        src_cid = _map_outer_box(da.id, db.id)
        dst_cid = _map_outer_box(db.id, da.id)
        if not src_cid or not dst_cid or src_cid == dst_cid:
            continue
        plane = infer_link_plane(cable, da, db)
        pair_key = (min(src_cid, dst_cid), max(src_cid, dst_cid), plane)
        grouped_cables[pair_key].append(cable)

    edge_meta: list[tuple[str, str, str, str, str, str, dict | None]] = list(direct_edges)
    for (cid_a, cid_b, plane), cables in grouped_cables.items():
        c0 = cables[0]
        ekey = f"cable_{c0.id}"
        ra, rb = node_rects.get(cid_a), node_rects.get(cid_b)
        src_id, dst_id = cid_a, cid_b
        if ra and rb and (ra.cy > rb.cy + 20 or (abs(ra.cy - rb.cy) <= 20 and ra.cx > rb.cx)):
            src_id, dst_id = cid_b, cid_a
        lbl, arrow_s = _agg_edge_label(cables)
        exp_anc: dict | None = None
        if "security_boundary" in (src_id, dst_id) and ra and rb:
            sec_is_src = (src_id == "security_boundary")
            sec_r = node_rects["security_boundary"]
            peer_r = node_rects[dst_id if sec_is_src else src_id]
            if peer_r.cy > sec_r.bottom:
                bx = max(0.15, min(0.85, (peer_r.cx - sec_r.x) / sec_r.w))
                exp_anc = (
                    {"exitX": bx, "exitY": 1.0, "entryX": 0.5, "entryY": 0.0}
                    if sec_is_src else
                    {"exitX": 0.5, "exitY": 0.0, "entryX": bx, "entryY": 1.0}
                )
        edge_meta.append((ekey, src_id, dst_id, plane, lbl, arrow_s, exp_anc))

    if "ot_security_boundary" in node_rects:
        ot_r = node_rects["ot_security_boundary"]
        ot_top_edges = [
            (i, e) for i, e in enumerate(edge_meta)
            if e[6] is None and "ot_security_boundary" in (e[1], e[2])
            and node_rects[e[2] if e[1] == "ot_security_boundary" else e[1]].cy < ot_r.y
        ]
        ot_top_edges.sort(key=lambda t: node_rects[t[1][2] if t[1][1] == "ot_security_boundary" else t[1][1]].cx)
        top_slots = _slot_positions(len(ot_top_edges)) if len(ot_top_edges) != 2 else [0.35, 0.65]
        for (idx, e), sx_pos in zip(ot_top_edges, top_slots):
            ekey, src_id, dst_id, pl, lbl, arr, _ = e
            ot_is_dst = (dst_id == "ot_security_boundary")
            peer_id = src_id if ot_is_dst else dst_id
            peer_r = node_rects[peer_id]
            has_other_down = any(
                oe[0] != ekey and peer_id in (oe[1], oe[2]) and oe[3] != "stack"
                and node_rects.get(oe[2] if oe[1] == peer_id else oe[1], peer_r).cy > peer_r.bottom
                for oe in edge_meta
            )
            px_pos = 0.32 if (has_other_down and ot_r.cx < peer_r.cx) else (0.68 if has_other_down else 0.5)
            anc = (
                {"exitX": px_pos, "exitY": 1.0, "entryX": sx_pos, "entryY": 0.0}
                if ot_is_dst else
                {"exitX": sx_pos, "exitY": 0.0, "entryX": px_pos, "entryY": 1.0}
            )
            edge_meta[idx] = (ekey, src_id, dst_id, pl, lbl, arr, anc)

        ot_bot_edges = [
            (i, e) for i, e in enumerate(edge_meta)
            if e[6] is None and "ot_security_boundary" in (e[1], e[2])
            and node_rects[e[2] if e[1] == "ot_security_boundary" else e[1]].cy > ot_r.bottom
        ]
        ot_bot_edges.sort(key=lambda t: node_rects[t[1][2] if t[1][1] == "ot_security_boundary" else t[1][1]].cx)
        bot_slots = _slot_positions(len(ot_bot_edges)) if len(ot_bot_edges) != 2 else [0.32, 0.68]
        for (idx, e), sx_pos in zip(ot_bot_edges, bot_slots):
            ekey, src_id, dst_id, pl, lbl, arr, _ = e
            ot_is_src = (src_id == "ot_security_boundary")
            peer_r = node_rects[dst_id if ot_is_src else src_id]
            if ot_r.x + 0.16 * ot_r.w <= peer_r.cx <= ot_r.right - 0.16 * ot_r.w:
                bx = (peer_r.cx - ot_r.x) / ot_r.w
            else:
                bx = sx_pos
            anc = (
                {"exitX": bx, "exitY": 1.0, "entryX": 0.5, "entryY": 0.0}
                if ot_is_src else
                {"exitX": 0.5, "exitY": 0.0, "entryX": bx, "entryY": 1.0}
            )
            edge_meta[idx] = (ekey, src_id, dst_id, pl, lbl, arr, anc)

    # Reserve already-assigned explicit bottom/top slots so auto_anchors never collide with them
    reserved_slots: dict[tuple[str, str], list[float]] = defaultdict(list)
    for _ek, src_id, dst_id, _pl, _lbl, _arr, exp_anc in edge_meta:
        if exp_anc is None:
            continue
        if exp_anc.get("exitY") == 1.0:
            reserved_slots[(src_id, "bottom")].append(exp_anc["exitX"])
        elif exp_anc.get("exitY") == 0.0:
            reserved_slots[(src_id, "top")].append(exp_anc["exitX"])
        if exp_anc.get("entryY") == 1.0:
            reserved_slots[(dst_id, "bottom")].append(exp_anc["entryX"])
        elif exp_anc.get("entryY") == 0.0:
            reserved_slots[(dst_id, "top")].append(exp_anc["entryX"])

    auto_pairs = [(e[0], e[1], e[2]) for e in edge_meta if e[6] is None]
    auto_anchors = _compute_rect_anchors(auto_pairs, node_rects, reserved_slots=reserved_slots)

    use_straight = (options.routing_mode or "straight").lower() != "orthogonal"
    route_specs: list[EdgeRouteSpec] = []
    anchor_map: dict[str, tuple[float, float, float, float]] = {}
    for ekey, src_id, dst_id, _pl, _lbl, _arr, exp_anc in edge_meta:
        if exp_anc is not None:
            ex, ey, nx, ny = exp_anc["exitX"], exp_anc["exitY"], exp_anc["entryX"], exp_anc["entryY"]
            anchor_map[ekey] = (ex, ey, nx, ny)
        else:
            ex, ey, nx, ny = auto_anchors[ekey]
            anchor_map[ekey] = (ex, ey, nx, ny)
        route_specs.append(EdgeRouteSpec(
            ekey, src_id, dst_id, ex, ey, nx, ny,
            force_orthogonal=(not use_straight),
            allow_straight=use_straight,
        ))

    corridor_ys: list[float] = []
    if border_fws:
        corridor_ys.append((y_cloud + 64.0 + y_sec) / 2.0)
        mid_s_c = (y_sec + sec_h + y_core) / 2.0
        corridor_ys.extend([mid_s_c - TRACK, mid_s_c, mid_s_c + TRACK])
    if separate_router_row:
        corridor_ys.append(y_core + 24.0 + 68.0 + 23.0)
    if is_l3:
        mid_c_a = (y_core + core_h + y_agg) / 2.0
        corridor_ys.extend([mid_c_a - TRACK, mid_c_a, mid_c_a + TRACK])
        mid_a_ac = (y_agg + agg_h + y_access) / 2.0
        corridor_ys.extend([mid_a_ac - TRACK, mid_a_ac, mid_a_ac + TRACK])
    elif show_ot_row:
        mid_c_o = (y_core + core_h + y_ot_row) / 2.0
        corridor_ys.extend([mid_c_o - TRACK, mid_c_o, mid_c_o + TRACK])
        mid_o_ac = (y_ot_row + ot_row_h + y_access) / 2.0
        corridor_ys.extend([mid_o_ac - TRACK, mid_o_ac, mid_o_ac + TRACK])
    elif has_access_band:
        mid_c_ac = (y_core + core_h + y_access) / 2.0
        corridor_ys.extend([mid_c_ac - TRACK, mid_c_ac, mid_c_ac + TRACK])
    if has_access_band:
        mid_sw_z = (y_access + 84.0 + y_access + 160.0) / 2.0
        corridor_ys.extend([mid_sw_z - TRACK, mid_sw_z, mid_sw_z + TRACK])

    waypoints, polylines = route_edges(
        route_specs, node_rects, obstacles, track=TRACK,
        corridor_ys=corridor_ys, canvas_rect=Rect(0, 0, page_w, page_h),
        zone_borders=zone_borders,
    )
    label_rels = place_edge_labels(
        [(ekey, polylines[ekey], lbl, SECONDARY_FONT_SIZE) for ekey, _s, _d, _p, lbl, _a, _e in edge_meta if lbl and ekey in polylines],
        obstacles,
        polylines,
        zone_borders=zone_borders,
    )

    for ekey, src_id, dst_id, plane, lbl, arrow_s, _exp in edge_meta:
        used_links.add(plane)
        ex, ey, nx, ny = anchor_map[ekey]
        anc_s = f"exitX={fmt_anchor(ex)};exitY={fmt_anchor(ey)};entryX={fmt_anchor(nx)};entryY={fmt_anchor(ny)};"
        add_edge(
            root, ekey, src_id, dst_id,
            _logical_edge_style(plane, anc_s, arrow_style=arrow_s, corner_style=options.corner_style, font_family=ff),
            value=lbl,
            points=waypoints.get(ekey) or None,
            label_rel_x=label_rels.get(ekey, 0.0),
            label_font_size=SECONDARY_FONT_SIZE,
            font_family=ff,
        )

    # 7. Dynamic Legend + Version Footer
    leg_w = _draw_logical_legend(
        root, icons, band_x, y_legend, used_zones, used_icons, used_links,
        cluster_legend_label=cluster_legend_label,
        zone_label_overrides=zone_label_overrides,
        lang=lang,
    )
    desc_parts = [t("log_desc_sec_bnd", lang), t("log_desc_core", lang)]
    if is_l3:
        desc_parts.append(t("log_desc_agg", lang))
    if has_access_band:
        desc_parts.append(t("log_desc_access", lang))
    if has_vm_cluster:
        desc_parts.append(t("log_desc_cluster", lang, name=cluster_title))
    elif phys_pool:
        desc_parts.append(t("log_desc_phys_srv", lang))
    desc = t(
        "log_desc_template", lang,
        site=site_display_name(model.site, lang),
        tier=t("log_tier_word_l3" if is_l3 else "log_tier_word_l2", lang),
        parts=join_sep(lang).join(desc_parts),
    )
    footer_x = max(band_x + leg_w + 20.0, band_x + band_w - 300.0)
    add_version_footer(
        root, "version_footer", footer_x, y_legend + 4.0,
        band_x + band_w - footer_x, 122, tier_name, model.site, options, desc,
    )
