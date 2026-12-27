"""Page 3: Security Architecture Diagram.

Strictly data-driven:
- Outer-box horizontal links for cluster (`sec_srv_zone` <-> left core) and `sec_ops_zone` (<-> right core)
- Smart LEFT/RIGHT/TOP/BOTTOM labels (zero lines through device names)
- Barycenter ordering in C and D domains (0 crossings) + dense terminal zone outer-box collapse
- Obstacle-avoiding orthogonal routing with parallel track spreading + collision-free edge labels
"""

from __future__ import annotations

from collections import defaultdict
import xml.etree.ElementTree as ET

from ..i18n import drawio_font_family, get_lang, meta_sep, t, zone_label
from ..icon_library import IconLibrary
from ..models_data import CableLink, DeviceNode, DiagramOptions, TopologyModel, ZONE_STYLE_MAP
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
    add_diagram_page,
    add_edge,
    add_legend_line,
    add_text,
    add_vertex,
    add_zone_box,
    data_flow_arrow_style,
    edge_corner_style,
    fmt_anchor,
    fmt_num,
    format_edge_label,
    infer_link_plane,
    resolve_version_meta,
    side_label_style,
)

SEC_DOMAIN_ORDER = [
    "dmz",
    "wms_zone_a",
    "wms_zone_b",
    "production",
    "office",
    "management",
]

DENSE_TERMINAL_THRESHOLD = 4


def _sec_edge_style(plane: str, extra: str = "", arrow_style: str = "", corner_style: str = "rounded", font_family: str = FONT_FAMILY) -> str:
    end_a = arrow_style or "endArrow=none;"
    corner = edge_corner_style(corner_style)
    if plane == "tap_mirror":
        return f"html=1;{corner}{end_a}strokeColor=#7C3AED;strokeWidth=2;fontSize={SECONDARY_FONT_SIZE};labelBackgroundColor=#FFFFFF;fontFamily={font_family};{extra}"
    if plane in ("audit_log", "management", "bmc"):
        return f"html=1;{corner}{end_a}strokeColor=#C2410C;strokeWidth=2;fontSize={SECONDARY_FONT_SIZE};labelBackgroundColor=#FFFFFF;fontFamily={font_family};{extra}"
    if plane in ("storage_front", "storage_back", "prod_fiber"):
        return f"html=1;{corner}{end_a}strokeColor=#EAB308;strokeWidth=2.5;fontSize={SECONDARY_FONT_SIZE};labelBackgroundColor=#FFFFFF;fontFamily={font_family};{extra}"
    if plane == "stack":
        return f"html=1;{corner}{end_a}strokeColor=#000000;strokeWidth=4;fontSize={SECONDARY_FONT_SIZE};labelBackgroundColor=#FFFFFF;fontFamily={font_family};{extra}"
    if plane == "wireless":
        return f"html=1;{corner}{end_a}strokeColor=#00B050;strokeWidth=2;dashed=1;dashPattern=4 4;fontSize={SECONDARY_FONT_SIZE};labelBackgroundColor=#FFFFFF;fontFamily={font_family};{extra}"
    return f"html=1;{corner}{end_a}strokeColor=#1D70B8;strokeWidth=2;fontSize={SECONDARY_FONT_SIZE};labelBackgroundColor=#FFFFFF;fontFamily={font_family};{extra}"


def _sec_icon_dims(dev: DeviceNode, compact: bool = False) -> tuple[float, float]:
    if dev.icon_key == "server":
        return 92.0, 38.0
    if dev.icon_key in ("firewall", "ot_firewall", "cloud", "ac"):
        return 80.0, 56.0
    if compact:
        return 50.0, 72.0
    return 64.0, 64.0


def _paired_side(idx: int, count: int) -> str:
    if count <= 1:
        return "right"
    if count == 2:
        return "left" if idx == 0 else "right"
    return "left" if idx == 0 else "right"


def _slot_positions(n: int) -> list[float]:
    if n <= 1:
        return [0.5]
    if n == 2:
        return [0.32, 0.68]
    if n == 3:
        return [0.25, 0.5, 0.75]
    step = 0.56 / (n - 1)
    return [round(0.22 + i * step, 3) for i in range(n)]


def render_security_diagram(
    mxfile: ET.Element,
    model: TopologyModel,
    icons: IconLibrary,
    options: DiagramOptions,
) -> None:
    """Render Page 3: Strictly data-driven Security Architecture Diagram."""
    lang = get_lang(options)
    ff = drawio_font_family(lang)
    phys_devs = [d for d in model.devices if not d.is_vm]
    dev_map = {d.id: d for d in phys_devs}
    adj_map: dict[int, set[int]] = defaultdict(set)
    for c in model.cables:
        adj_map[c.a_device_id].add(c.b_device_id)
        adj_map[c.b_device_id].add(c.a_device_id)

    ext_devs = [d for d in phys_devs if d.net_layer == "external"]
    border_fws = [d for d in phys_devs if d.net_layer == "security_boundary" and d.icon_key != "ot_firewall"]
    ot_fws = [d for d in phys_devs if d.net_layer == "security_boundary" and d.icon_key == "ot_firewall"]
    core_devs = [d for d in phys_devs if d.net_layer in ("core", "core_agg")]
    router_devs = [d for d in core_devs if d.icon_key == "router"]
    core_sws = [d for d in core_devs if d.icon_key != "router"]
    agg_devs = [d for d in phys_devs if d.net_layer == "aggregation"]
    sec_ops_devs = [d for d in model.devices if d.net_layer == "security_ops" or d.security_zone == "security_ops"]
    vm_pool = [d for d in model.devices if d.is_vm and d not in sec_ops_devs]
    phys_pool = [d for d in phys_devs if d.net_layer == "resource_pool" and d not in sec_ops_devs]
    access_devs = [d for d in phys_devs if d.net_layer == "access"]
    term_devs = [d for d in phys_devs if d.net_layer == "terminal"]

    def _dev_lbl(d: DeviceNode, compact: bool = False) -> str:
        if not compact and options.show_ip and d.short_ip:
            return f"{d.name}<br><font style='font-size:10px;' color='#4B5563'>{d.short_ip}</font>"
        return d.name

    def _est_lbl_w(d: DeviceNode, fs: float = DEVICE_FONT_SIZE) -> float:
        w, _ = measure_text_box(_dev_lbl(d), fs)
        return max(w, 60.0)

    has_vm_pool = bool(vm_pool)
    srv_pool_devs = vm_pool if has_vm_pool else phys_pool
    collapse_srv_box = has_vm_pool or len(phys_pool) >= 3

    zone_access: dict[str, list[DeviceNode]] = defaultdict(list)
    zone_term: dict[str, list[DeviceNode]] = defaultdict(list)
    for d in term_devs:
        z = d.security_zone or "production"
        if z in ("wcs_zone_a", "wcs_zone_b"):
            z = z.replace("wcs_", "wms_")
        zone_term[z].append(d)
    collapsed_srv_acc_ids: set[int] = set()
    for d in access_devs:
        z = d.security_zone or "production"
        if z in ("wcs_zone_a", "wcs_zone_b"):
            z = z.replace("wcs_", "wms_")
        if z == "server_pool" and collapse_srv_box and not zone_term.get("server_pool"):
            collapsed_srv_acc_ids.add(d.id)
            continue
        zone_access[z].append(d)

    has_dmz_pool = any(d.security_zone == "dmz" for d in (vm_pool + phys_pool))
    domains = list(dict.fromkeys(
        [z for z in SEC_DOMAIN_ORDER if z in zone_access or z in zone_term]
        + [z for z in sorted(set(zone_access) | set(zone_term)) if z not in SEC_DOMAIN_ORDER]
    ))
    show_srv_col = bool(srv_pool_devs)
    show_ops_col = bool(sec_ops_devs)
    active_cols = (1 if show_srv_col else 0) + 1 + (1 if show_ops_col else 0)
    separate_router = bool(router_devs and core_sws)

    # Compute generous heights inside A. 中心网络与服务器区 for 90-deg orthogonal tracks & labels
    top_box_h = 614.0 if (agg_devs or ot_fws or separate_router) else 444.0
    if has_vm_pool and len(vm_pool) > 6:
        top_box_h = max(top_box_h, 626.0)
    if not show_ops_col and not has_vm_pool and not agg_devs and not ot_fws:
        top_box_h = 506.0 if separate_router else 410.0

    # Compute minimum width for core column so outer LEFT/RIGHT labels never clip
    core_lbl_max = max((_est_lbl_w(d) for d in (core_sws or router_devs)), default=72.0)
    fw_lbl_max = max((_est_lbl_w(d) for d in border_fws), default=72.0)
    sub_lbl_max = max((_est_lbl_w(d, SECONDARY_FONT_SIZE) for d in (ot_fws + agg_devs)), default=72.0)
    if ot_fws and agg_devs:
        min_mid_w = max(
            840.0,
            2.0 * (len(ot_fws[:2]) * 155.0 + sub_lbl_max) + 140.0,
            (len(core_sws[:2]) - 1) * 185.0 + 70.0 + 2.0 * (core_lbl_max + 48.0),
        )
    else:
        min_mid_w = max(
            520.0,
            (len(core_sws[:2]) - 1) * 185.0 + 70.0 + 2.0 * (core_lbl_max + 48.0),
            (len(border_fws[:2]) - 1) * 185.0 + 80.0 + 2.0 * (fw_lbl_max + 44.0),
        )

    if active_cols == 3:
        col_left_w = 340.0 if has_vm_pool else 280.0
        col_right_w = 300.0 if len(sec_ops_devs) > 3 else 250.0
        col_mid_w = min_mid_w
        min_top_w = col_left_w + col_mid_w + col_right_w + 48.0 + 2.0 * 156.0  # wide gaps for horizontal edge labels!
    elif active_cols == 2:
        col_left_w = 340.0 if show_srv_col and has_vm_pool else (320.0 if show_srv_col and len(srv_pool_devs) == 2 else (290.0 if show_srv_col else 0.0))
        col_right_w = 270.0 if show_ops_col else 0.0
        col_mid_w = min_mid_w
        min_top_w = col_left_w + col_mid_w + col_right_w + 48.0 + 110.0
    else:
        col_left_w = 0.0
        col_right_w = 0.0
        col_mid_w = min_mid_w
        min_top_w = col_mid_w + 48.0

    # Domain column width must accommodate paired access switch outer labels cleanly
    max_dom_sw_needed = 440.0
    for z in domains:
        sws = zone_access[z]
        if sws:
            swl = max((_est_lbl_w(d) for d in sws), default=70.0)
            n_sw = len(sws)
            step = 180.0 if n_sw == 2 else max(170.0, swl + 90.0)
            needed = (n_sw - 1) * step + 64.0 + 2.0 * (swl + 24.0)
            max_dom_sw_needed = max(max_dom_sw_needed, needed)

    dom_gap = 28.0
    min_dom_total = (len(domains) * max_dom_sw_needed + max(0, len(domains) - 1) * dom_gap) if domains else 0.0
    top_box_w = max(min_top_w, min_dom_total)
    page_w = top_box_w + 80.0
    top_box_x = 40.0
    top_box_y = 62.0

    use_straight = (options.routing_mode or "straight").lower() != "orthogonal"
    a_to_c_gap = 124.0 if (domains and any(zone_access.values())) else 48.0
    y_mid = top_box_y + top_box_h + a_to_c_gap
    mid_h = 178.0 if (domains and any(zone_access.values())) else 0.0
    c_to_d_gap = 74.0 if use_straight else 58.0
    y_bot = y_mid + (mid_h + c_to_d_gap if mid_h else 0.0)
    has_dense_term = any(len(zone_term[z]) > DENSE_TERMINAL_THRESHOLD for z in domains)
    max_dense_rows = max(
        ((len(zone_term[z]) + 4) // 5 for z in domains if len(zone_term[z]) > DENSE_TERMINAL_THRESHOLD),
        default=1,
    )
    bot_h = (max(198.0, 86.0 + max_dense_rows * 102.0) if has_dense_term else 198.0) if (domains and any(zone_term.values())) else 0.0
    policy_gap = 48.0 if (bot_h and len(domains) >= 2) else 28.0
    y_legend = y_bot + (bot_h + policy_gap if bot_h else 28.0)
    page_h = int(y_legend + 108.0)

    sec_title_base = t("sec_title", lang)
    root = add_diagram_page(mxfile, t("sec_tab", lang), "security-architecture", int(page_w), page_h)

    proj = options.project_title or model.site.project_name
    title_txt = f"{proj} {sec_title_base}" if proj else sec_title_base
    add_text(root, "sec_title", title_txt, 40, 14, 680, 32, font_size=TITLE_FONT_SIZE, font_color="#005073", bold=True, font_family=ff)
    ver, mdate, author, reviewer, _ = resolve_version_meta(model.site, options)
    add_text(root, "sec_ver_top", t("meta_version_top", lang, version=ver, mod_date=mdate), page_w - 380, 18, 340, 22, font_size=SECONDARY_FONT_SIZE, font_color="#4B5563", align="right", font_family=ff)

    node_ids: dict[int, str] = {}
    node_rects: dict[str, Rect] = {}
    obstacles: list[Obstacle] = []
    zone_route_obstacles: list[Obstacle] = []
    zone_route_rects: dict[str, Rect] = {}
    zone_borders: list[Rect] = []
    used_links: set[str] = set()
    used_box_kinds: set[str] = set()
    direct_edges: list[tuple[str, str, str, str, str, str, dict | None]] = []

    def _place_dev(
        dev: DeviceNode,
        cid: str,
        x: float,
        y: float,
        w: float,
        h: float,
        label_side: str = "bottom",
        compact: bool = False,
        fs: int = DEVICE_FONT_SIZE,
        min_lw: float | None = None,
    ) -> None:
        lbl = _dev_lbl(dev, compact=compact)
        is_grp = icons.get(dev.icon_key).is_group
        ov = {"fontFamily": ff} if is_grp else {**side_label_style(label_side, font_size=fs, spacing=6), "fontFamily": ff}
        icons.place_icon(root, dev.icon_key, cid, x, y, label=lbl, width=w, height=h, style_overrides=ov, label_font_size=fs, min_label_width=min_lw)
        nr = Rect(x, y, w, h)
        node_rects[cid] = nr
        if is_grp:
            body_h = max(24.0, h - 26.0)
            obstacles.append(Obstacle(Rect(x, y, w, body_h), "node", cid))
            tw, th = measure_text_box(lbl, fs)
            obstacles.append(Obstacle(Rect(x + (w - tw) / 2.0, y + body_h + 2.0, tw, th), "label", cid))
        else:
            obstacles.append(Obstacle(nr, "node", cid))
            sp_lbl = 6.0 if label_side in ("left", "right") else (4.0 if label_side == "top" else 3.0)
            lr = node_label_rect(nr, lbl, label_side, fs, spacing=sp_lbl)
            if lr:
                obstacles.append(Obstacle(lr, "label", cid))

    def _reg_zt(cid: str, rect: Rect, value: str, fs: float = 12.0, sl: float = 12.0, st: float = 8.0) -> None:
        tw, th = measure_text_box(value, fs)
        if tw > 0 and th > 0:
            obstacles.append(Obstacle(Rect(rect.x + sl, rect.y + st, tw, th), "zone_title", cid))

    # =========================================================================
    # A. 中心网络与服务器区
    # =========================================================================
    outer_title = t("sec_center_outer", lang)
    outer_rect = Rect(top_box_x, top_box_y, top_box_w, top_box_h)
    add_zone_box(
        root, "sec_center_outer", outer_title,
        outer_rect.x, outer_rect.y, outer_rect.w, outer_rect.h,
        fill="#EAF4FF", stroke="#1D70B8", font_size=13, dashed=False,
        align="left", valign="top", spacing_left=14, spacing_top=8, font_color="#005073", arc_size=4, font_family=ff,
    )
    zone_borders.append(outer_rect)
    _reg_zt("sec_center_outer", outer_rect, outer_title, 13, 14, 8)

    inner_y = top_box_y + 38.0
    inner_h = top_box_h - 56.0
    # Distribute extra horizontal space into gaps between sub-columns for clean horizontal wing links
    extra_w = top_box_w - 48.0 - (col_left_w + col_mid_w + col_right_w)
    if active_cols == 3:
        col_gap = max(156.0, extra_w / 2.0)
        col_mid_w_eff = col_mid_w + max(0.0, extra_w - 2.0 * col_gap)
    elif active_cols == 2:
        col_gap = max(92.0, extra_w)
        col_mid_w_eff = col_mid_w
    else:
        col_gap = 0.0
        col_mid_w_eff = top_box_w - 48.0

    cx_cursor = top_box_x + 24.0

    # Left column: 服务器与业务资源区 / DMZ
    if show_srv_col:
        col_left_x = cx_cursor
        cx_cursor += col_left_w + col_gap
        srv_fill = "#FFF7ED" if has_dmz_pool else "#FFFFFF"
        srv_stroke = "#EA580C" if has_dmz_pool else "#1D70B8"
        srv_title = t("sec_dmz_zone" if has_dmz_pool else "sec_srv_zone", lang)
        if has_dmz_pool:
            used_box_kinds.add("dmz")
        srv_rect = Rect(col_left_x, inner_y, col_left_w, inner_h)
        add_zone_box(
            root, "sec_srv_zone", srv_title, srv_rect.x, srv_rect.y, srv_rect.w, srv_rect.h,
            fill=srv_fill, stroke=srv_stroke, font_size=12, dashed=has_dmz_pool,
            align="left", valign="top", spacing_left=12, spacing_top=8, font_color=srv_stroke, arc_size=5, font_family=ff,
        )
        _reg_zt("sec_srv_zone", srv_rect, srv_title, 12, 12, 8)
        node_rects["sec_srv_zone"] = srv_rect
        zone_route_rects["sec_srv_zone"] = srv_rect
        zone_route_obstacles.append(Obstacle(srv_rect, "node", "sec_srv_zone"))
        zone_borders.append(srv_rect)

        # Two physical servers sit side-by-side with TOP labels so BOTH have unobstructed vertical bottom exits!
        two_phys_side_by_side = (not has_vm_pool and len(srv_pool_devs) == 2)
        srv_pool_id_set = {d.id for d in srv_pool_devs}
        core_target_ids = {d.id for d in (core_sws if core_sws else router_devs)}
        acc_target_ids = {d.id for d in access_devs}
        has_srv_to_core_link = any(
            (c.a_device_id in srv_pool_id_set and c.b_device_id in core_target_ids)
            or (c.b_device_id in srv_pool_id_set and c.a_device_id in core_target_ids)
            for c in model.cables
        )
        has_srv_to_acc_link = any(
            (c.a_device_id in srv_pool_id_set and c.b_device_id in acc_target_ids)
            or (c.b_device_id in srv_pool_id_set and c.a_device_id in acc_target_ids)
            for c in model.cables
        )
        y_sec_core_est = inner_y + 106.0 + (140.0 if border_fws else 0.0) + (106.0 if separate_router else 0.0)
        two_phys_align_core_bot = (two_phys_side_by_side and has_srv_to_acc_link and not has_srv_to_core_link)
        cols = 3 if (has_vm_pool and len(srv_pool_devs) >= 3) else (min(max(len(srv_pool_devs), 1), 2) if (has_vm_pool or two_phys_side_by_side) else 1)
        cell_w = (col_left_w - 28.0) / cols
        row_step = 94.0 if has_vm_pool else 96.0
        for idx, d in enumerate(srv_pool_devs[:9]):
            r = idx // cols
            c = idx % cols
            cid = f"sec_vm_{d.id}" if d.is_vm else f"sec_dev_{d.id}"
            if not d.is_vm:
                node_ids[d.id] = cid
            w, h = _sec_icon_dims(d, compact=has_vm_pool)
            ix = col_left_x + 14.0 + c * cell_w + (cell_w - w) / 2.0
            if has_vm_pool:
                base_iy = inner_y + 44.0
            elif two_phys_align_core_bot:
                base_iy = y_sec_core_est + 64.0 - h
            elif two_phys_side_by_side:
                base_iy = inner_y + 104.0
            else:
                base_iy = inner_y + 76.0
            iy = base_iy + r * row_step
            if has_vm_pool:
                icons.place_icon(root, d.icon_key, cid, ix, iy, label=d.name, width=w, height=h, label_font_size=SECONDARY_FONT_SIZE, min_label_width=96)
            elif two_phys_side_by_side:
                _place_dev(d, cid, ix, iy, w, h, label_side="top", fs=DEVICE_FONT_SIZE)
            else:
                # Single physical server: LEFT label keeps right & bottom sides 100% open for core/access links!
                _place_dev(d, cid, ix, iy, w, h, label_side="left", fs=DEVICE_FONT_SIZE)

        if collapse_srv_box:
            for hp in phys_pool:
                node_ids[hp.id] = "sec_srv_zone"
            for s_id in collapsed_srv_acc_ids:
                node_ids[s_id] = "sec_srv_zone"

    # Center column: 核心交换与边界区
    col_mid_x = cx_cursor
    cx_cursor += col_mid_w_eff + col_gap
    core_title = t("sec_core_zone", lang)
    core_rect = Rect(col_mid_x, inner_y, col_mid_w_eff, inner_h)
    add_zone_box(
        root, "sec_core_zone", core_title, core_rect.x, core_rect.y, core_rect.w, core_rect.h,
        fill="#FFFFFF", stroke="#2E7D32", font_size=12, dashed=False,
        align="left", valign="top", spacing_left=12, spacing_top=8, font_color="#2E7D32", arc_size=5, font_family=ff,
    )
    _reg_zt("sec_core_zone", core_rect, core_title, 12, 12, 8)
    zone_route_rects["sec_core_zone"] = core_rect
    zone_route_obstacles.append(Obstacle(core_rect, "node", "sec_core_zone"))
    zone_borders.append(core_rect)
    mid_cx = col_mid_x + col_mid_w_eff / 2.0

    # External cloud (RIGHT label so vertical bottom links stay clear)
    cloud_id = "sec_ext_cloud"
    cloud_lbl = ext_devs[0].name if ext_devs else t("log_external_net", lang)
    icons.place_icon(
        root, "cloud", cloud_id, mid_cx - 40.0, inner_y + 18.0, label=cloud_lbl, width=80, height=52,
        style_overrides={**side_label_style("right", DEVICE_FONT_SIZE, 6), "fontFamily": ff}, label_font_size=DEVICE_FONT_SIZE,
    )
    cr = Rect(mid_cx - 40.0, inner_y + 18.0, 80.0, 52.0)
    node_rects[cloud_id] = cr
    obstacles.append(Obstacle(cr, "node", cloud_id))
    clr = node_label_rect(cr, cloud_lbl, "right", DEVICE_FONT_SIZE, spacing=6.0)
    if clr:
        obstacles.append(Obstacle(clr, "label", cloud_id))
    for d in ext_devs:
        node_ids[d.id] = cloud_id

    cur_y = inner_y + 106.0
    y_sec_fw = cur_y
    y_sec_router = 0.0
    if border_fws:
        fw_step = 185.0
        fw_span = (len(border_fws[:2]) - 1) * fw_step + 80.0
        fx0 = mid_cx - fw_span / 2.0
        for i, d in enumerate(border_fws[:2]):
            cid = f"sec_dev_{d.id}"
            node_ids[d.id] = cid
            _place_dev(d, cid, fx0 + i * fw_step, cur_y, 80.0, 52.0, label_side=_paired_side(i, len(border_fws[:2])))
            if not ext_devs:
                direct_edges.append((f"sec_virt_ext_{d.id}", cloud_id, cid, "business", "", "", None))
        cur_y += 140.0

    if separate_router:
        y_sec_router = cur_y
        rx0 = mid_cx - ((len(router_devs[:2]) - 1) * 165.0 + 62.0) / 2.0
        for i, d in enumerate(router_devs[:2]):
            cid = f"sec_dev_{d.id}"
            node_ids[d.id] = cid
            _place_dev(d, cid, rx0 + i * 165.0, cur_y, 62.0, 62.0, label_side=_paired_side(i, len(router_devs[:2])))
        cur_y += 106.0

    y_sec_core = cur_y
    sw_list = core_sws if core_sws else router_devs
    core_sw_cids: list[str] = []
    if sw_list:
        c_step = 190.0
        c_span = (len(sw_list[:2]) - 1) * c_step + 64.0
        cx0 = mid_cx - c_span / 2.0
        for i, d in enumerate(sw_list[:2]):
            cid = f"sec_dev_{d.id}"
            node_ids[d.id] = cid
            core_sw_cids.append(cid)
            _place_dev(d, cid, cx0 + i * c_step, cur_y, 64.0, 64.0, label_side=_paired_side(i, len(sw_list[:2])))
        cur_y += 116.0

    # Bottom sub-row inside 核心交换与边界区: >= 28px clear bottom padding beneath icon + label!
    bot_sub_y = inner_y + inner_h - 104.0
    if bot_sub_y < cur_y + 4.0:
        bot_sub_y = cur_y + 4.0
    if ot_fws and agg_devs:
        ot_step = 155.0
        ot_base = col_mid_x + 96.0
        for i, d in enumerate(ot_fws[:2]):
            cid = f"sec_dev_{d.id}"
            node_ids[d.id] = cid
            _place_dev(d, cid, ot_base + i * ot_step, bot_sub_y + 4.0, 72.0, 48.0, label_side=_paired_side(i, len(ot_fws[:2])), fs=SECONDARY_FONT_SIZE)
        agg_step = 155.0
        agg_span = (len(agg_devs[:2]) - 1) * agg_step + 60.0
        agg_base = col_mid_x + col_mid_w_eff - agg_span - 96.0
        for i, d in enumerate(agg_devs[:2]):
            cid = f"sec_dev_{d.id}"
            node_ids[d.id] = cid
            _place_dev(d, cid, agg_base + i * agg_step, bot_sub_y, 60.0, 60.0, label_side=_paired_side(i, len(agg_devs[:2])), fs=SECONDARY_FONT_SIZE)
    elif ot_fws:
        o_step = 165.0
        o_span = (len(ot_fws[:2]) - 1) * o_step + 76.0
        ox0 = mid_cx - o_span / 2.0
        for i, d in enumerate(ot_fws[:2]):
            cid = f"sec_dev_{d.id}"
            node_ids[d.id] = cid
            _place_dev(d, cid, ox0 + i * o_step, bot_sub_y + 4.0, 76.0, 50.0, label_side="bottom", fs=SECONDARY_FONT_SIZE)
    elif agg_devs:
        a_step = 185.0
        a_span = (len(agg_devs[:2]) - 1) * a_step + 62.0
        ax0 = mid_cx - a_span / 2.0
        for i, d in enumerate(agg_devs[:2]):
            cid = f"sec_dev_{d.id}"
            node_ids[d.id] = cid
            _place_dev(d, cid, ax0 + i * a_step, bot_sub_y, 62.0, 62.0, label_side=_paired_side(i, len(agg_devs[:2])), fs=DEVICE_FONT_SIZE)

    # Outer-box horizontal link: sec_srv_zone right edge -> adjacent left core switch ONLY
    if show_srv_col and collapse_srv_box and core_sw_cids:
        phys_pool_ids = {d.id for d in phys_pool} | collapsed_srv_acc_ids
        core_id_set = {d.id for d in sw_list[:2]}
        has_srv_core = any(
            (c.a_device_id in phys_pool_ids and c.b_device_id in core_id_set)
            or (c.b_device_id in phys_pool_ids and c.a_device_id in core_id_set)
            for c in model.cables
        )
        if has_srv_core:
            left_core = core_sw_cids[0]
            lcr = node_rects[left_core]
            srv_r = node_rects["sec_srv_zone"]
            # Attach cleanly near upper edge of left core switch to clear its LEFT label!
            ty = lcr.y + 8.0
            direct_edges.append((
                "sec_srv_cluster_link",
                "sec_srv_zone",
                left_core,
                "business",
                "",
                "",
                {
                    "exitX": 1.0,
                    "exitY": max(0.08, min(0.92, (ty - srv_r.y) / srv_r.h)),
                    "entryX": 0.0,
                    "entryY": max(0.08, min(0.92, (ty - lcr.y) / lcr.h)),
                },
            ))

    # Right column: B. 集中安全运维管理区 (aggregate links horizontally to adjacent right core switch!)
    ops_id_set = {d.id for d in sec_ops_devs}
    if show_ops_col:
        col_right_x = cx_cursor
        ops_title = t("sec_ops_zone", lang)
        ops_rect = Rect(col_right_x, inner_y, col_right_w, inner_h)
        add_zone_box(
            root, "sec_ops_zone", ops_title, ops_rect.x, ops_rect.y, ops_rect.w, ops_rect.h,
            fill="#FFFFFF", stroke="#D97706", font_size=12, dashed=False,
            align="left", valign="top", spacing_left=12, spacing_top=8, font_color="#B45309", arc_size=5, font_family=ff,
        )
        _reg_zt("sec_ops_zone", ops_rect, ops_title, 12, 12, 8)
        node_rects["sec_ops_zone"] = ops_rect
        zone_route_rects["sec_ops_zone"] = ops_rect
        zone_route_obstacles.append(Obstacle(ops_rect, "node", "sec_ops_zone"))
        zone_borders.append(ops_rect)
        ops_cols = 2 if len(sec_ops_devs) > 3 else 1
        step_x = (col_right_w - 36.0) / ops_cols
        for idx, d in enumerate(sec_ops_devs[:6]):
            c = idx // 3
            r = idx % 3
            cid = f"sec_ops_{d.id}"
            ix = col_right_x + 18.0 + c * step_x + (step_x - 54.0) / 2.0
            iy = inner_y + 44.0 + r * 96.0
            icons.place_icon(root, d.icon_key, cid, ix, iy, label=d.name, width=54, height=72, label_font_size=SECONDARY_FONT_SIZE, min_label_width=96)

        core_sw_id_set = {d.id for d in sw_list[:2]}
        ops_plane_cables: dict[str, list[CableLink]] = defaultdict(list)
        for c in model.cables:
            if (c.a_device_id in ops_id_set and c.b_device_id in core_sw_id_set) or (
                c.b_device_id in ops_id_set and c.a_device_id in core_sw_id_set
            ):
                da, db = dev_map.get(c.a_device_id), dev_map.get(c.b_device_id)
                pl = infer_link_plane(c, da, db)
                norm_pl = "tap_mirror" if pl == "tap_mirror" else "audit_log"
                ops_plane_cables[norm_pl].append(c)

        if ops_plane_cables and core_sw_cids:
            right_core = core_sw_cids[-1]
            rcr = node_rects[right_core]
            plane_order = [p for p in ("tap_mirror", "audit_log") if p in ops_plane_cables]
            y_targets = [rcr.y + 8.0] if len(plane_order) == 1 else [rcr.y + 8.0, rcr.bottom - 8.0]
            for p_idx, pl in enumerate(plane_order):
                cables = ops_plane_cables[pl]
                protos = list(dict.fromkeys(c.protocol for c in cables if c.protocol))
                lbl = ""
                if options.show_protocol and protos:
                    joined = " / ".join(protos)
                    jw, _ = measure_text_box(joined, SECONDARY_FONT_SIZE)
                    lbl = "<br>".join(protos) if (len(protos) >= 2 and jw > col_gap - 30.0) else joined
                ty = y_targets[min(p_idx, len(y_targets) - 1)]
                direct_edges.append((
                    f"sec_ops_agg_{pl}",
                    right_core,
                    "sec_ops_zone",
                    pl,
                    lbl,
                    "",
                    {
                        "exitX": 1.0,
                        "exitY": max(0.08, min(0.92, (ty - rcr.y) / rcr.h)),
                        "entryX": 0.0,
                        "entryY": max(0.08, min(0.92, (ty - ops_rect.y) / ops_rect.h)),
                    },
                ))

    # =========================================================================
    # C. 业务作业域 (Middle) & D. 控制与设备终端区 (Bottom)
    # =========================================================================
    collapsed_zone_map: dict[int, str] = {}
    if domains:
        dom_w = (top_box_w - dom_gap * max(0, len(domains) - 1)) / len(domains)
        for idx, z in enumerate(domains):
            dx = top_box_x + idx * (dom_w + dom_gap)
            zmeta = ZONE_STYLE_MAP.get(z, {"label": z, "fill": "#EFF6FF", "stroke": "#1D70B8"})
            is_dmz = (z == "dmz")
            if is_dmz:
                used_box_kinds.add("dmz")
            sws = zone_access[z]
            tms = zone_term[z]
            sw_x_centers: dict[int, float] = {}

            if mid_h and sws:
                c_label = t("sec_dom_c", lang, idx=idx + 1, label=zone_label(z, lang))
                crect = Rect(dx, y_mid, dom_w, mid_h)
                add_zone_box(
                    root, f"sec_dom_c_{z}", c_label, crect.x, crect.y, crect.w, crect.h,
                    fill="#FFF7ED" if is_dmz else ("#F0F7FF" if idx % 2 == 0 else zmeta["fill"]),
                    stroke="#EA580C" if is_dmz else ("#1D70B8" if idx % 2 == 0 else zmeta["stroke"]),
                    font_size=12, dashed=is_dmz, align="left", valign="top", spacing_left=12, spacing_top=8,
                    font_color="#EA580C" if is_dmz else "#005073", arc_size=5, font_family=ff,
                )
                _reg_zt(f"sec_dom_c_{z}", crect, c_label, 12, 12, 8)
                zone_borders.append(crect)
                sw_ord = order_by_barycenter(
                    sws, lambda d: d.id,
                    lambda did: [node_rects[node_ids[p]].cx for p in adj_map.get(did, ()) if p in node_ids],
                )
                max_sw_l = max((_est_lbl_w(d) for d in sw_ord), default=70.0)
                step = min(195.0, max(160.0, (dom_w - 2.0 * (max_sw_l + 32.0) - 64.0) / max(len(sw_ord) - 1, 1))) if len(sw_ord) > 1 else 160.0
                sx0 = dx + (dom_w - ((len(sw_ord) - 1) * step + 64.0)) / 2.0
                if use_straight and sw_ord:
                    c_tw, c_th = measure_text_box(c_label, 12)
                    c_zt_exp = Rect(dx + 12.0, y_mid + 8.0, c_tw, c_th).expand(4.5)
                    iy_c = y_mid + 64.0
                    def _c_hits_title(test_sx0: float, test_step: float) -> bool:
                        for si_t, d_t in enumerate(sw_ord):
                            sw_cx = test_sx0 + si_t * test_step + 32.0
                            for pid_t in adj_map.get(d_t.id, ()):
                                if pid_t not in node_ids or node_ids[pid_t] in ("sec_srv_zone", "sec_ops_zone"):
                                    continue
                                pr_t = node_rects.get(node_ids[pid_t])
                                if pr_t is None or pr_t.cy >= top_box_y + top_box_h:
                                    continue
                                dy_seg = iy_c - pr_t.bottom
                                if dy_seg <= 1.0:
                                    continue
                                # Estimate anchor matching side_buckets ordering (left child -> 0.32, right -> 0.68)
                                px0_t = pr_t.cx if sw_cx < pr_t.cx else (pr_t.x + pr_t.w * 0.68)
                                for yt in (c_zt_exp.y, c_zt_exp.bottom):
                                    t_p = (yt - pr_t.bottom) / dy_seg
                                    if 0.0 <= t_p <= 1.0:
                                        xt = px0_t + t_p * (sw_cx - px0_t)
                                        if c_zt_exp.x <= xt <= c_zt_exp.right:
                                            return True
                        return False
                    if _c_hits_title(sx0, step):
                        right_lbl_w = _est_lbl_w(sw_ord[-1]) + 10.0 if len(sw_ord) > 1 else (_est_lbl_w(sw_ord[0]) + 10.0)
                        # Try shifting right first, then gently tightening step down to 160px if needed
                        found_c = False
                        for cand_step in (step, min(step, 176.0), 160.0):
                            max_sx0 = dx + dom_w - 14.0 - right_lbl_w - ((len(sw_ord) - 1) * cand_step + 64.0)
                            cand_x = sx0
                            while cand_x <= max_sx0 + 0.1:
                                if not _c_hits_title(cand_x, cand_step):
                                    sx0, step = cand_x, cand_step
                                    found_c = True
                                    break
                                cand_x += 8.0
                            if found_c:
                                break
                for si, d in enumerate(sw_ord):
                    cid = f"sec_dev_{d.id}"
                    node_ids[d.id] = cid
                    ix = sx0 + si * step
                    iy = y_mid + 64.0
                    _place_dev(d, cid, ix, iy, 64.0, 64.0, label_side=_paired_side(si, len(sw_ord)), fs=DEVICE_FONT_SIZE)
                    sw_x_centers[d.id] = ix + 32.0

            if bot_h and tms:
                d_label = t("sec_dom_d", lang, idx=idx + 1, label=zone_label(z, lang))
                drect = Rect(dx, y_bot, dom_w, bot_h)
                zid = f"sec_dom_d_{z}"
                add_zone_box(
                    root, zid, d_label, drect.x, drect.y, drect.w, drect.h,
                    fill="#F8FAFC", stroke="#334155", font_size=12, dashed=False,
                    align="left", valign="top", spacing_left=12, spacing_top=8, font_color="#1E293B", arc_size=5, font_family=ff,
                )
                _reg_zt(zid, drect, d_label, 12, 12, 8)
                zone_borders.append(drect)
                if len(tms) > DENSE_TERMINAL_THRESHOLD:
                    node_rects[zid] = drect
                    cols = min(len(tms), 5)
                    cell_w = (dom_w - 32.0) / cols
                    for ti, d in enumerate(tms):
                        collapsed_zone_map[d.id] = zid
                        r_i = ti // cols
                        c_i = ti % cols
                        w, h = _sec_icon_dims(d, compact=True)
                        ix = dx + 16.0 + c_i * cell_w + (cell_w - w) / 2.0
                        iy = y_bot + 62.0 + r_i * 98.0
                        icons.place_icon(root, d.icon_key, f"sec_dev_{d.id}", ix, iy, label=d.name, width=w, height=h, label_font_size=SECONDARY_FONT_SIZE, min_label_width=92)
                else:
                    tms_ord = order_by_barycenter(
                        tms, lambda d: d.id,
                        lambda did: [sw_x_centers[p] for p in adj_map.get(did, ()) if p in sw_x_centers],
                    )
                    t_step = min(118.0, (dom_w - 40.0) / max(len(tms_ord), 1))
                    tx0 = dx + (dom_w - ((len(tms_ord) - 1) * t_step + 60.0)) / 2.0
                    if use_straight and tms_ord:
                        d_tw, d_th = measure_text_box(d_label, 12)
                        d_zt_exp = Rect(dx + 12.0, y_bot + 8.0, d_tw, d_th).expand(7.0)
                        iy_d = y_bot + 66.0
                        y_sw_bot = y_mid + 64.0 + 64.0
                        def _d_hits_title(test_tx0: float) -> bool:
                            for ti_t, d_t in enumerate(tms_ord):
                                wt, _ht = _sec_icon_dims(d_t, compact=(d_t.icon_key in ("plc", "hmi", "ipc")))
                                tm_cx = test_tx0 + ti_t * t_step + wt / 2.0
                                for pid_t in adj_map.get(d_t.id, ()):
                                    if pid_t not in sw_x_centers:
                                        continue
                                    sw_cx_t = sw_x_centers[pid_t]
                                    dy_seg = iy_d - y_sw_bot
                                    if dy_seg <= 1.0:
                                        continue
                                    for off_x in (-12.0, 0.0, 12.0):
                                        px0_t = sw_cx_t + off_x
                                        for yt in (d_zt_exp.y, d_zt_exp.bottom):
                                            t_p = (yt - y_sw_bot) / dy_seg
                                            if 0.0 <= t_p <= 1.0:
                                                xt = px0_t + t_p * (tm_cx - px0_t)
                                                if d_zt_exp.x <= xt <= d_zt_exp.right:
                                                    return True
                            return False
                        if _d_hits_title(tx0):
                            span_d = (len(tms_ord) - 1) * t_step + 60.0
                            max_tx0 = dx + dom_w - 28.0 - span_d
                            cand_tx = tx0
                            while cand_tx <= max_tx0 + 0.1:
                                if not _d_hits_title(cand_tx):
                                    tx0 = cand_tx
                                    break
                                cand_tx += 8.0
                    distinct_parent_ideals = True
                    if len(tms_ord) == 2:
                        p0 = [sw_x_centers[p] for p in adj_map.get(tms_ord[0].id, ()) if p in sw_x_centers]
                        p1 = [sw_x_centers[p] for p in adj_map.get(tms_ord[1].id, ()) if p in sw_x_centers]
                        if not (p0 and p1) or abs((sum(p1) / len(p1)) - (sum(p0) / len(p0))) < max(t_step, 110.0):
                            distinct_parent_ideals = False
                    for ti, d in enumerate(tms_ord):
                        cid = f"sec_dev_{d.id}"
                        node_ids[d.id] = cid
                        w, h = _sec_icon_dims(d, compact=(d.icon_key in ("plc", "hmi", "ipc")))
                        parents_x = [sw_x_centers[p] for p in adj_map.get(d.id, ()) if p in sw_x_centers]
                        ix = tx0 + ti * t_step
                        if len(tms_ord) <= 2 and parents_x and distinct_parent_ideals:
                            ideal = sum(parents_x) / len(parents_x) - w / 2.0
                            if dx + 20.0 <= ideal <= dx + dom_w - w - 20.0:
                                ix = ideal
                                if use_straight:
                                    d_tw2, d_th2 = measure_text_box(d_label, 12)
                                    zt_r2 = dx + 12.0 + d_tw2 + 12.0
                                    if ix + w / 2.0 < zt_r2 and (zt_r2 - w / 2.0) <= dx + dom_w - w - 20.0:
                                        ix = zt_r2 - w / 2.0
                        iy = y_bot + 66.0
                        _place_dev(d, cid, ix, iy, w, h, label_side="bottom", fs=DEVICE_FONT_SIZE if w >= 64 else SECONDARY_FONT_SIZE, min_lw=96)

        if bot_h and len(domains) >= 2:
            pol_w = 720.0 if lang == "en" else 580.0
            add_text(
                root, "sec_isolation_policy",
                t("sec_isolation_policy", lang),
                top_box_x + (top_box_w - pol_w) / 2.0, y_bot + bot_h + 10.0, pol_w, 18,
                font_size=SECONDARY_FONT_SIZE, font_color="#DC2626", bold=True, align="center", font_family=ff,
            )

    # =========================================================================
    # Collect REAL NetBox cables & route with layout_engine
    # =========================================================================
    grouped_cables: dict[tuple[str, str, str], list[CableLink]] = defaultdict(list)
    for cable in model.cables:
        da, db = dev_map.get(cable.a_device_id), dev_map.get(cable.b_device_id)
        if not da or not db:
            continue
        # Skip individual secops <-> core links (already aggregated on sec_ops_zone outer border!)
        if show_ops_col and ((da.id in ops_id_set and db.net_layer in ("core", "core_agg")) or (db.id in ops_id_set and da.net_layer in ("core", "core_agg"))):
            continue
        # Skip cluster/large-pool host <-> core/access (outer link already handled on sec_srv_zone!)
        if collapse_srv_box and (
            da.net_layer == "resource_pool" or db.net_layer == "resource_pool"
            or da.id in collapsed_srv_acc_ids or db.id in collapsed_srv_acc_ids
        ):
            continue
        src_cid = collapsed_zone_map.get(da.id) or node_ids.get(da.id)
        dst_cid = collapsed_zone_map.get(db.id) or node_ids.get(db.id)
        if not src_cid or not dst_cid or src_cid == dst_cid:
            continue
        plane = infer_link_plane(cable, da, db)
        if plane == "business" and ({da.net_layer, db.net_layer} in ({"aggregation", "access"}, {"security_boundary", "access"})):
            if "生产" in da.name or "生产" in db.name:
                plane = "prod_fiber"
        pair_key = (min(src_cid, dst_cid), max(src_cid, dst_cid), plane)
        grouped_cables[pair_key].append(cable)

    edge_meta: list[tuple[str, str, str, str, str, str, dict | None]] = list(direct_edges)
    for (cid_a, cid_b, plane), cables in grouped_cables.items():
        c0 = cables[0]
        ra, rb = node_rects.get(cid_a), node_rects.get(cid_b)
        src_cid, dst_cid = cid_a, cid_b
        if ra and rb and (ra.cy > rb.cy + 20 or (abs(ra.cy - rb.cy) <= 20 and ra.cx > rb.cx)):
            src_cid, dst_cid = cid_b, cid_a
        lbl = ""
        if c0.is_vpn or (options.show_protocol and c0.protocol):
            lbl = format_edge_label(c0, options, include_ports=False, include_bandwidth=False)
            if lbl and lbl.startswith(t("ha_active", lang)):
                lbl = c0.protocol if (options.show_protocol and c0.protocol) else lbl
        arrow_s = data_flow_arrow_style(c0.protocol, enabled=options.show_protocol)
        edge_meta.append((f"sec_cable_{c0.id}", src_cid, dst_cid, plane, lbl, arrow_s, None))

    # Assign distributed anchors using facing sides
    side_buckets: dict[tuple[str, str], list[tuple[float, str, bool]]] = defaultdict(list)
    fixed_anc: dict[str, dict[str, float]] = {}
    for ekey, src, dst, pl, _l, _a, exp in edge_meta:
        if exp is not None:
            fixed_anc[ekey] = dict(exp)
            continue
        sr, dr = node_rects.get(src), node_rects.get(dst)
        if not sr or not dr:
            continue
        # Isolate horizontal stack/HA peer links at exact shared Y (never slanted by side_buckets!)
        if pl == "stack" and abs(sr.cy - dr.cy) < 30.0:
            mid_y = (sr.cy + dr.cy) / 2.0
            ex = 1.0 if dr.cx >= sr.cx else 0.0
            nx = 0.0 if dr.cx >= sr.cx else 1.0
            fixed_anc[ekey] = {
                "exitX": ex, "exitY": max(0.1, min(0.9, (mid_y - sr.y) / sr.h)),
                "entryX": nx, "entryY": max(0.1, min(0.9, (mid_y - dr.y) / dr.h)),
            }
            continue
        cross_a_to_c = (sr.cy < top_box_y + top_box_h and dr.cy > top_box_y + top_box_h)
        gy = max(dr.y - sr.bottom, sr.y - dr.bottom)
        gx = max(dr.x - sr.right, sr.x - dr.right)
        # Physical server -> core links exit rightward cleanly toward sec_core_zone
        srv_to_core = (not has_vm_pool and src.startswith("sec_dev_") and dst.startswith("sec_dev_") and show_srv_col and sr.cy < top_box_y + top_box_h and dr.cy < top_box_y + top_box_h and (sr.cx < col_mid_x < dr.cx or dr.cx < col_mid_x < sr.cx) and not cross_a_to_c)
        if srv_to_core:
            es, en = ("right", "left") if dr.cx >= sr.cx else ("left", "right")
            side_buckets[(src, es)].append((dr.cy, ekey, True))
            side_buckets[(dst, en)].append((sr.cy, ekey, False))
        # Vertical inter-layer links always exit bottom / enter top for crisp orthogonal bus tracks
        elif cross_a_to_c or gy >= 20.0:
            es, en = ("bottom", "top") if dr.cy >= sr.cy else ("top", "bottom")
            side_buckets[(src, es)].append((dr.cx, ekey, True))
            side_buckets[(dst, en)].append((sr.cx, ekey, False))
        elif gx >= gy:
            es, en = ("right", "left") if dr.cx >= sr.cx else ("left", "right")
            side_buckets[(src, es)].append((dr.cy, ekey, True))
            side_buckets[(dst, en)].append((sr.cy, ekey, False))
        else:
            es, en = ("bottom", "top") if dr.cy >= sr.cy else ("top", "bottom")
            side_buckets[(src, es)].append((dr.cx, ekey, True))
            side_buckets[(dst, en)].append((sr.cx, ekey, False))

    gap_y = top_box_y + top_box_h + a_to_c_gap / 2.0

    for (_nid, side), items in side_buckets.items():
        items_s = sorted(items, key=lambda t: (t[0], t[1]))
        for (_, ekey, is_src), pos in zip(items_s, _slot_positions(len(items_s))):
            d = fixed_anc.setdefault(ekey, {})
            if side == "top":
                fx, fy = pos, 0.0
            elif side == "bottom":
                fx, fy = pos, 1.0
            elif side == "left":
                fx, fy = 0.0, pos
            else:
                fx, fy = 1.0, pos
            if is_src:
                d["exitX"], d["exitY"] = fx, fy
            else:
                d["entryX"], d["entryY"] = fx, fy

    # Ensure A->C vertical entry drops never clip C-domain title text (e.g. C1. 生产区（业务接入域）)
    c_title_rects = [o.rect for o in obstacles if o.kind == "zone_title" and o.owner_id.startswith("sec_dom_c_")]
    cross_entries: list[tuple[str, float, float]] = []
    for ekey, src, dst, _p, _l, _a, _exp in edge_meta:
        sr, dr = node_rects.get(src), node_rects.get(dst)
        if not (sr and dr and sr.cy < top_box_y + top_box_h and dr.cy > top_box_y + top_box_h):
            continue
        d = fixed_anc.setdefault(ekey, {})
        ex = d.get("exitX", 0.5)
        nx = d.get("entryX", 0.5)
        dx_a = dr.x + dr.w * nx
        for zt in c_title_rects:
            if zt.x - 4.0 <= dx_a <= zt.right + 6.0 and dr.y > zt.bottom:
                safe_x = zt.right + 10.0
                if safe_x <= dr.right - 6.0:
                    nx = round((safe_x - dr.x) / dr.w, 3)
                    d["entryX"] = nx
                    dx_a = dr.x + dr.w * nx
        sx_a = sr.x + sr.w * ex
        cross_entries.append((ekey, sx_a, dx_a))

    # Greedy interval packing of ALL A->C cross-zone horizontal runs inside the dedicated A-to-C channel!
    # Guarantees ZERO lines enter B. 集中安全运维管理区, C2. 办公区, or loop underneath C switches.
    cross_entries_sorted = sorted(cross_entries, key=lambda t: (min(t[1], t[2]), -(abs(t[2] - t[1]))))
    track_intervals: list[list[tuple[float, float]]] = []
    cross_track_idx: dict[str, int] = {}
    for ekey, sx_a, dx_a in cross_entries_sorted:
        if abs(sx_a - dx_a) < 1.5:
            cross_track_idx[ekey] = -1
            continue
        lo, hi = min(sx_a, dx_a), max(sx_a, dx_a)
        placed = -1
        for ti, ivs in enumerate(track_intervals):
            if all(hi + 18.0 <= a or lo - 18.0 >= b for a, b in ivs):
                ivs.append((lo, hi))
                placed = ti
                break
        if placed < 0:
            placed = len(track_intervals)
            track_intervals.append([(lo, hi)])
        cross_track_idx[ekey] = placed

    # Avoid vertical-leg collinear overlap where one edge's exit_x ~= another edge's entry_x:
    # ensure the exit-leg edge runs on an upper track (smaller index) than the entry-leg edge.
    for _ in range(len(cross_entries_sorted) * 2):
        swapped = False
        for k1, sx1, _dx1 in cross_entries_sorted:
            t1 = cross_track_idx.get(k1, -1)
            if t1 < 0:
                continue
            for k2, _sx2, dx2 in cross_entries_sorted:
                if k1 == k2:
                    continue
                t2 = cross_track_idx.get(k2, -1)
                if t2 < 0 or t1 <= t2:
                    continue
                if abs(sx1 - dx2) < 6.0:
                    # Move k1 to an upper track (swap indices t1 and t2 if horizontally disjoint, else bump)
                    cross_track_idx[k1], cross_track_idx[k2] = t2, t1
                    swapped = True
                    break
            if swapped:
                break
        if not swapped:
            break

    n_cross_tracks = max(max(cross_track_idx.values(), default=-1) + 1, 1)
    usable_top = top_box_y + top_box_h + 18.0
    usable_bot = y_mid - 18.0
    if n_cross_tracks == 1:
        cross_ys = [(usable_top + usable_bot) / 2.0]
    else:
        step_y = min(TRACK, (usable_bot - usable_top) / (n_cross_tracks - 1))
        span_y = step_y * (n_cross_tracks - 1)
        y0_tr = (usable_top + usable_bot - span_y) / 2.0
        cross_ys = [round(y0_tr + i * step_y, 2) for i in range(n_cross_tracks)]

    corridor_ys = list(cross_ys)
    if border_fws:
        corridor_ys.append((inner_y + 70.0 + y_sec_fw) / 2.0)
        mid_fw_c = (y_sec_fw + 52.0 + (y_sec_router if separate_router else y_sec_core)) / 2.0
        corridor_ys.extend([mid_fw_c - TRACK, mid_fw_c, mid_fw_c + TRACK])
    if separate_router:
        corridor_ys.append((y_sec_router + 62.0 + y_sec_core) / 2.0)
    if ot_fws or agg_devs:
        mid_c_sub = (y_sec_core + 64.0 + bot_sub_y) / 2.0
        corridor_ys.extend([mid_c_sub - TRACK, mid_c_sub, mid_c_sub + TRACK])
    if mid_h and bot_h:
        mid_c_d = (y_mid + mid_h + y_bot) / 2.0
        corridor_ys.extend([mid_c_d - TRACK, mid_c_d, mid_c_d + TRACK])
        # Also offer a clear interior track between D-box title (bottom ~y_bot+28) and D-row icons (top ~y_bot+66)
        corridor_ys.append(y_bot + 47.0)

    def _ignore_zones_for(src_id: str, dst_id: str) -> tuple[str, ...]:
        ig: list[str] = []
        sr_z = node_rects.get(src_id)
        dr_z = node_rects.get(dst_id)
        for zid, zr in zone_route_rects.items():
            if src_id == zid or dst_id == zid:
                ig.append(zid)
                continue
            s_in = sr_z is not None and (sr_z.cx >= zr.x - 2.0 and sr_z.cx <= zr.right + 2.0 and sr_z.cy >= zr.y - 2.0 and sr_z.cy <= zr.bottom + 2.0)
            d_in = dr_z is not None and (dr_z.cx >= zr.x - 2.0 and dr_z.cx <= zr.right + 2.0 and dr_z.cy >= zr.y - 2.0 and dr_z.cy <= zr.bottom + 2.0)
            if s_in or d_in:
                ig.append(zid)
        return tuple(ig)

    fw_cid_set = {node_ids[d.id] for d in border_fws[:2] if d.id in node_ids}
    core_cid_set = set(core_sw_cids)
    fw_core_cross_slot = 0

    route_specs: list[EdgeRouteSpec] = []
    anchor_map: dict[str, tuple[float, float, float, float]] = {}
    for ekey, src, dst, _p, _l, _a, _exp in edge_meta:
        d = fixed_anc.get(ekey, {})
        ex, ey, nx, ny = d.get("exitX", 0.5), d.get("exitY", 1.0), d.get("entryX", 0.5), d.get("entryY", 0.0)
        anchor_map[ekey] = (ex, ey, nx, ny)
        sr, dr = node_rects.get(src), node_rects.get(dst)
        cross_a_to_c = bool(sr and dr and sr.cy < top_box_y + top_box_h and dr.cy > top_box_y + top_box_h)
        is_cross_container = (src in ("sec_srv_zone", "sec_ops_zone") or dst in ("sec_srv_zone", "sec_ops_zone")) or (cross_a_to_c and not use_straight)
        fixed_pts = None
        lock_fixed = False
        # In orthogonal mode, push fw<->core diagonal cross-links to the lower half of the corridor
        # so straight vertical trunks keep wide empty upper space for protocol labels (e.g. HTTP/HTTPS).
        is_fw_core_cross = (
            (not use_straight) and (not separate_router) and sr is not None and dr is not None
            and ((src in fw_cid_set and dst in core_cid_set) or (dst in fw_cid_set and src in core_cid_set))
            and abs((sr.x + sr.w * ex) - (dr.x + dr.w * nx)) > 30.0
        )
        if is_fw_core_cross:
            # Route left->right fw1->core2 out of fw1 RIGHT side (well below HA line) so fw1->core1's vertical
            # segment keeps >100px of pure white space for HTTP/HTTPS; route fw2->core1 along lower corridor.
            if sr.cx < dr.cx:
                ex, ey = 1.0, 0.82
                anchor_map[ekey] = (ex, ey, nx, ny)
                dx_a = dr.x + dr.w * nx
                mid_x = round((sr.right + dr.x) / 2.0, 2)
                tr_y = round(y_sec_core - 38.0, 2)
                fixed_pts = [(mid_x, sr.y + sr.h * ey), (mid_x, tr_y), (dx_a, tr_y)]
            else:
                sx_a = sr.x + sr.w * ex
                dx_a = dr.x + dr.w * nx
                tr_y = round(y_sec_core - 22.0 - fw_core_cross_slot * TRACK, 2)
                fw_core_cross_slot += 1
                fixed_pts = [(sx_a, tr_y), (dx_a, tr_y)]
            lock_fixed = True
        elif (not use_straight) and cross_a_to_c and ekey in cross_track_idx:
            ti = cross_track_idx[ekey]
            sx_a = sr.x + sr.w * ex
            dx_a = dr.x + dr.w * nx
            tr_y = cross_ys[ti] if ti >= 0 else gap_y
            def _vleg_clear(vx: float, y1: float, y2: float) -> bool:
                ylo, yhi = min(y1, y2), max(y1, y2)
                for o in obstacles:
                    if o.owner_id in (src, dst):
                        continue
                    r = o.rect
                    pad_x = 8.0 if o.kind == "node" else 4.0
                    if (r.x - pad_x) <= vx <= (r.right + pad_x) and yhi > (r.y - 3.0) and ylo < (r.bottom + 3.0):
                        return False
                return True

            hit_c_title = [
                zt for zt in c_title_rects
                if (zt.x - 6.0) <= dx_a <= (zt.right + 6.0) and dr.y > zt.bottom
            ]
            if hit_c_title and _vleg_clear(sx_a, sr.bottom + 1.0, tr_y):
                clear_x = hit_c_title[0].right + 14.0
                in_c_y = y_mid + 45.0
                fixed_pts = [(sx_a, tr_y), (clear_x, tr_y), (clear_x, in_c_y), (dx_a, in_c_y)]
                lock_fixed = True
            elif _vleg_clear(sx_a, sr.bottom + 1.0, tr_y) and _vleg_clear(dx_a, tr_y, dr.y - 1.0):
                fixed_pts = [(sx_a, tr_y), (dx_a, tr_y)] if ti >= 0 else []
                lock_fixed = True
            else:
                fixed_pts = None
        # Keep C->D vertical links clear of D-domain title text & D top border (route inside C->D gap!)
        if (not use_straight) and (not cross_a_to_c) and mid_h and bot_h and sr and dr and sr.cy > y_mid and sr.cy < y_mid + mid_h and dr.cy > y_bot:
            sx_a = sr.x + sr.w * ex
            dx_a = dr.x + dr.w * nx
            hit_d_title = [
                o.rect for o in obstacles
                if o.kind == "zone_title" and o.owner_id.startswith("sec_dom_d_")
                and (o.rect.x - 6.0) <= dx_a <= (o.rect.right + 6.0)
                and dr.y > o.rect.bottom
            ]
            if hit_d_title:
                zt_d = hit_d_title[0]
                clear_x = zt_d.right + 14.0
                mid_cd_y = (y_mid + mid_h + y_bot) / 2.0
                in_d_y = y_bot + 47.0
                fixed_pts = [(sx_a, mid_cd_y), (clear_x, mid_cd_y), (clear_x, in_d_y), (dx_a, in_d_y)]
                lock_fixed = True
        # Cross-zone channels (A<->B, A<->srv, A->C1/C2/C3) ALWAYS stay orthogonal;
        # intra-box vertical/peer links & C->D downlinks follow routing_mode.
        edge_ortho = is_cross_container or (fixed_pts is not None) or (not use_straight)
        route_specs.append(EdgeRouteSpec(
            ekey, src, dst, ex, ey, nx, ny,
            force_orthogonal=edge_ortho,
            fixed_points=fixed_pts,
            ignore_owners=_ignore_zones_for(src, dst),
            allow_straight=(not edge_ortho),
            lock_fixed=lock_fixed,
        ))

    corridor_xs: list[float] = []
    if show_srv_col:
        gap_l_mid = col_left_x + col_left_w + col_gap / 2.0
        corridor_xs.extend([gap_l_mid - TRACK, gap_l_mid, gap_l_mid + TRACK])
    if show_ops_col:
        gap_r_mid = col_mid_x + col_mid_w_eff + col_gap / 2.0
        corridor_xs.extend([gap_r_mid - TRACK, gap_r_mid, gap_r_mid + TRACK])

    waypoints, polylines = route_edges(
        route_specs, node_rects, obstacles + zone_route_obstacles, track=TRACK,
        corridor_xs=corridor_xs, corridor_ys=corridor_ys,
        canvas_rect=Rect(0, 0, page_w, page_h),
        zone_borders=zone_borders,
    )
    label_rels = place_edge_labels(
        [(ekey, polylines[ekey], lbl, SECONDARY_FONT_SIZE) for ekey, _s, _d, _p, lbl, _a, _e in edge_meta if lbl and ekey in polylines],
        obstacles,
        polylines,
        zone_borders=zone_borders,
    )

    for ekey, src_cid, dst_cid, plane, lbl, arrow_s, _exp in edge_meta:
        used_links.add(plane)
        ex, ey, nx, ny = anchor_map[ekey]
        anc_s = f"exitX={fmt_anchor(ex)};exitY={fmt_anchor(ey)};entryX={fmt_anchor(nx)};entryY={fmt_anchor(ny)};"
        add_edge(
            root, ekey, src_cid, dst_cid,
            _sec_edge_style(plane, anc_s, arrow_style=arrow_s, corner_style=options.corner_style, font_family=ff),
            value=lbl, points=waypoints.get(ekey) or None,
            label_rel_x=label_rels.get(ekey, 0.0),
            label_font_size=SECONDARY_FONT_SIZE,
            font_family=ff,
        )

    # =========================================================================
    # Dynamic Security Legend + Version Footer
    # =========================================================================
    leg_specs = [
        ("business", "#1D70B8", 2, False, t("sec_leg_business", lang)),
        ("prod_fiber", "#EAB308", 2.5, False, t("sec_leg_prod_fiber", lang)),
        ("audit_log", "#C2410C", 2, False, t("sec_leg_audit_log", lang)),
        ("tap_mirror", "#7C3AED", 2, False, t("sec_leg_tap_mirror", lang)),
        ("stack", "#000000", 4, False, t("sec_leg_stack", lang)),
        ("wireless", "#00B050", 2, True, t("sec_leg_wireless", lang)),
    ]
    norm_used: set[str] = set()
    for lk in used_links:
        if lk in ("audit_log", "management", "bmc"):
            norm_used.add("audit_log")
        elif lk in ("storage_front", "storage_back", "prod_fiber"):
            norm_used.add("prod_fiber")
        elif lk == "tap_mirror":
            norm_used.add("tap_mirror")
        elif lk == "stack":
            norm_used.add("stack")
        elif lk == "wireless":
            norm_used.add("wireless")
        else:
            norm_used.add("business")

    lx = 44.0
    step_lx = 160.0 if lang == "en" else 152.0
    for key, col, lw, dash, lbl in leg_specs:
        if key not in norm_used:
            continue
        add_legend_line(root, f"sleg_l_{key}", lx, y_legend + 18, lx + 40, y_legend + 18, col, lw, dashed=dash)
        add_text(root, f"sleg_t_{key}", lbl, lx + 46, y_legend + 8, 108 if lang == "en" else 98, 20, font_size=SECONDARY_FONT_SIZE, font_family=ff)
        lx += step_lx
    if "dmz" in used_box_kinds:
        add_vertex(
            root, "sleg_box_dmz", "",
            "rounded=1;whiteSpace=wrap;html=1;fillColor=#FFF7ED;strokeColor=#EA580C;strokeWidth=2;dashed=1;dashPattern=6 4;",
            lx, y_legend + 8, 32, 20,
        )
        add_text(root, "sleg_box_dmz_t", t("sec_leg_dmz", lang), lx + 38, y_legend + 8, 86, 20, font_size=SECONDARY_FONT_SIZE, font_family=ff)

    sep = meta_sep(lang)
    colon = ": " if lang == "en" else "："
    v_lines = [t("sec_footer_line", lang, version=ver, mod_date=mdate)]
    if author or reviewer:
        v_lines.append(sep.join([p for p in [f"{t('meta_author', lang)}{colon}{author}" if author else "", f"{t('meta_reviewer', lang)}{colon}{reviewer}" if reviewer else ""] if p]))
    add_text(root, "sec_footer", "<br>".join(v_lines), page_w - 410, y_legend + 6, 370, 50, font_size=SECONDARY_FONT_SIZE, font_color="#4B5563", align="right", valign="top", font_family=ff)
