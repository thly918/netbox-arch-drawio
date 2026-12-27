"""Page 2: Physical Network Architecture Diagram.

Features strict non-overlapping columns & dedicated routing corridors, badge-attached XGE port
links (zero lines cutting badge digits), dynamic server port orientation, barycenter ordering,
obstacle-avoiding orthogonal routing with parallel track spreading, and unified typography.
"""

from __future__ import annotations

from collections import defaultdict
import xml.etree.ElementTree as ET

from ..i18n import drawio_font_family, get_lang, meta_sep, semicolon_sep, t
from ..icon_library import IconLibrary
from ..models_data import CableLink, DeviceNode, DiagramOptions, InterfaceInfo, TopologyModel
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
    edge_corner_style,
    fmt_anchor,
    fmt_num,
    format_edge_label,
    infer_link_plane,
    resolve_version_meta,
    side_label_style,
)


def _phys_edge_style(plane: str, extra: str = "", corner_style: str = "rounded", font_family: str = FONT_FAMILY) -> str:
    corner = edge_corner_style(corner_style)
    if plane == "stack":
        return f"endArrow=none;html=1;{corner}strokeColor=#000000;strokeWidth=5;fontSize={SECONDARY_FONT_SIZE};fontFamily={font_family};{extra}"
    if plane == "management":
        return f"endArrow=none;html=1;{corner}strokeColor=#00B050;strokeWidth=1.8;fontSize=9;labelBackgroundColor=#FFFFFF;fontFamily={font_family};{extra}"
    if plane in ("storage_front", "storage_back"):
        return f"endArrow=none;html=1;{corner}strokeColor=#000000;strokeWidth=1.5;fontSize=9;labelBackgroundColor=#FFFFFF;fontFamily={font_family};{extra}"
    if plane == "business":
        return f"endArrow=none;html=1;{corner}strokeColor=#EAB308;strokeWidth=2;fontSize=9;labelBackgroundColor=#FFFFFF;fontFamily={font_family};{extra}"
    if plane == "bmc":
        return f"endArrow=none;html=1;{corner}strokeColor=#FF0000;strokeWidth=1.6;fontSize=9;labelBackgroundColor=#FFFFFF;fontFamily={font_family};{extra}"
    if plane == "wireless":
        return f"endArrow=none;html=1;{corner}strokeColor=#00B050;strokeWidth=2;dashed=1;dashPattern=4 4;fontSize=9;labelBackgroundColor=#FFFFFF;fontFamily={font_family};{extra}"
    if plane == "external_link":
        return f"endArrow=classic;endFill=1;endSize=7;html=1;{corner}strokeColor=#00AEEF;strokeWidth=2;dashed=1;dashPattern=6 4;fontSize=9;labelBackgroundColor=#FFFFFF;fontFamily={font_family};{extra}"
    return f"endArrow=none;html=1;{corner}strokeColor=#00AEEF;strokeWidth=2;fontSize=9;labelBackgroundColor=#FFFFFF;fontFamily={font_family};{extra}"


def _draw_server_chassis(
    root: ET.Element,
    dev: DeviceNode,
    dev_cables: list[CableLink],
    dev_center_y: dict[int, float],
    x: float,
    y: float,
    w: float,
    h: float,
    options: DiagramOptions,
    node_rects: dict[str, Rect],
    obstacles: list[Obstacle],
    dev_center_x: dict[int, float] | None = None,
) -> tuple[dict[str, str], dict[str, str], list[str], list[tuple[str, str, str]], set[str]]:
    """Draw a physical server chassis with dynamically oriented ports.

    When an XGE port has a numeric bond badge, cables attach directly to the outer edge
    of the badge cell so no line ever crosses a badge digit.
    """
    lang = get_lang(options)
    ff = drawio_font_family(lang)
    pid = f"srv_{dev.id}"
    srv_cy = y + h / 2.0
    body_id = f"{pid}_body"
    add_vertex(root, body_id, "", "rounded=0;whiteSpace=wrap;html=1;fillColor=#E5E7EB;strokeColor=#4B5563;strokeWidth=1.5;", x, y, w, h)
    body_rect = Rect(x, y, w, h)
    node_rects[body_id] = body_rect
    obstacles.append(Obstacle(body_rect, "node", body_id))

    lbl = dev.name + (f"<br><font style='font-size:10px;'>{dev.short_ip}</font>" if (options.show_ip and dev.short_ip) else "")
    plate_w = min(w - 28.0, max(98.0, len(dev.name) * 9.5 + 24.0))
    plate_h = 34.0 if (options.show_ip and dev.short_ip) else 24.0
    add_vertex(
        root,
        f"{pid}_name",
        lbl,
        f"rounded=1;arcSize=12;whiteSpace=wrap;html=1;fillColor=#111827;strokeColor=#111827;fontColor=#FFFFFF;fontSize={DEVICE_FONT_SIZE};fontStyle=1;fontFamily={ff};",
        x + 12.0,
        y + (h - plate_h) / 2.0,
        plate_w,
        plate_h,
    )

    connected_names: set[str] = set()
    cable_by_iface: dict[str, CableLink] = {}
    peer_by_iface: dict[str, int] = {}
    for c in dev_cables:
        if c.a_device_id == dev.id:
            connected_names.add(c.a_interface)
            cable_by_iface[c.a_interface] = c
            peer_by_iface[c.a_interface] = c.b_device_id
        elif c.b_device_id == dev.id:
            connected_names.add(c.b_interface)
            cable_by_iface[c.b_interface] = c
            peer_by_iface[c.b_interface] = c.a_device_id

    all_ifaces: list[InterfaceInfo] = []
    seen_names: set[str] = set()
    for iface in dev.interfaces:
        if connected_names and iface.name not in connected_names:
            continue
        all_ifaces.append(iface)
        seen_names.add(iface.name)
    for if_name, c in cable_by_iface.items():
        if if_name in seen_names:
            continue
        all_ifaces.append(InterfaceInfo(id=0, name=if_name, if_type=c.a_if_type if c.a_device_id == dev.id else c.b_if_type))

    top_ports: list[InterfaceInfo] = []
    bot_ports: list[InterfaceInfo] = []
    for iface in all_ifaces:
        peer_id = peer_by_iface.get(iface.name)
        peer_y = dev_center_y.get(peer_id) if peer_id is not None else None
        if peer_y is not None:
            if peer_y < srv_cy:
                top_ports.append(iface)
            else:
                bot_ports.append(iface)
        else:
            if iface.port_category == "xge":
                bot_ports.append(iface)
            else:
                top_ports.append(iface)

    def _sort_key(inf: InterfaceInfo) -> tuple[int, str]:
        cat_ord = {"ge": 0, "xge": 1, "mgmt": 2}.get(inf.port_category, 1)
        return (cat_ord, inf.name)

    top_ports.sort(key=_sort_key)
    bot_ports.sort(key=_sort_key)

    port_cells: dict[str, str] = {}
    port_side: dict[str, str] = {}
    bond_notes: list[str] = []
    xge_badges: list[tuple[str, str, str]] = []
    used_port_cats: set[str] = set()

    def _port_style(cat: str) -> tuple[str, str, str]:
        if cat == "mgmt":
            return "#F2F2F2", "#FF0000", "2"
        if cat == "xge":
            return "#D9EAF7", "#0070C0", "2"
        return "#BFBFBF", "#111827", "1.2"

    def _render_side(ports: list[InterfaceInfo], side: str) -> None:
        nonlocal has_ge_bond
        if not ports:
            return
        is_top = side == "top"
        ge_list = [p for p in ports if p.port_category == "ge"]
        xge_list = [p for p in ports if p.port_category == "xge"]
        mgmt_list = [p for p in ports if p.port_category == "mgmt"]
        main_list = ge_list + xge_list
        py = y if is_top else (y + h - 20.0)

        mgmt_on_left = False
        if dev_center_x and mgmt_list:
            srv_cx = x + w / 2.0
            peer_xs = [
                dev_center_x[peer_by_iface[m.name]]
                for m in mgmt_list[:2]
                if peer_by_iface.get(m.name) in dev_center_x
            ]
            if peer_xs and (sum(peer_xs) / len(peer_xs)) < srv_cx:
                mgmt_on_left = True

        if main_list:
            step = (38.0 if (mgmt_on_left and len(main_list) == 4 and w >= 244.0) else (36.0 if len(main_list) <= 5 else 30.0))
            positions: list[tuple[InterfaceInfo, float]] = []
            total_main_w = 0.0
            for idx, iface in enumerate(main_list):
                if idx > 0:
                    total_main_w += step
                    if iface.port_category != main_list[idx - 1].port_category:
                        total_main_w += 14.0
            total_main_w += 20.0 if main_list[-1].port_category == "xge" else 18.0
            plate_right = x + 12.0 + plate_w
            right_zone_left = plate_right + 18.0
            right_zone_right = x + w - 16.0
            if mgmt_on_left:
                mgmt_reserve = 20.0 + min(len(mgmt_list), 2) * 32.0 + 28.0
                avail_w = (x + w - 18.0) - (x + mgmt_reserve)
                cur_x = x + mgmt_reserve + max(0.0, (avail_w - total_main_w) / 2.0)
            elif (not (top_ports and bot_ports)) and total_main_w <= (right_zone_right - right_zone_left):
                # Single-sided chassis: place ports cleanly to the RIGHT of the black nameplate
                cur_x = right_zone_left + (right_zone_right - right_zone_left - total_main_w) / 2.0
            else:
                cur_x = (x + 26.0) if (is_top or len(main_list) >= 3) else (x + w / 2.0 - (len(main_list) * step - 12.0) / 2.0)
                if not is_top and len(main_list) == 1:
                    cur_x = x + w / 2.0 - 10.0
            for idx, iface in enumerate(main_list):
                if idx > 0 and iface.port_category != main_list[idx - 1].port_category:
                    cur_x += 14.0
                positions.append((iface, cur_x))
                cur_x += step

            ge_bond_groups: dict[str, list[float]] = defaultdict(list)
            xge_bond_counter = 0
            for idx, (iface, px) in enumerate(positions):
                cat = iface.port_category
                used_port_cats.add(cat)
                fill, stroke, sw = _port_style(cat)
                cid = f"{pid}_{side}_{cat}_{idx}"
                pw = 20.0 if cat == "xge" else 18.0
                add_vertex(root, cid, "", f"rounded=0;whiteSpace=wrap;html=1;fillColor={fill};strokeColor={stroke};strokeWidth={sw};", px, py, pw, 20.0)
                node_rects[cid] = Rect(px, py, pw, 20.0)
                lbl_y = (py + 21.0) if is_top else (py - 16.0)
                short_if = iface.name if len(iface.name) <= 6 else ("XGE" if cat == "xge" else "GE")
                add_text(root, f"{cid}_lbl", short_if, px - 10.0, lbl_y, pw + 20.0, 14.0, font_size=9, bold=True, align="center", font_family=ff)
                obstacles.append(Obstacle(Rect(px - 6.0, lbl_y, pw + 12.0, 14.0), "label", f"{cid}_lbl"))

                attach_id = cid
                c = cable_by_iface.get(iface.name)
                gkey = iface.lag_name or (c.bond_group if c else "")
                if cat == "ge" and gkey:
                    ge_bond_groups[gkey].append(px)
                elif cat == "xge" and gkey:
                    xge_bond_counter += 1
                    pl = (c.link_plane if c else "") or ""
                    kind = "storage" if pl in ("storage_front", "storage_back") else "business"
                    digits = "".join(ch for ch in iface.name if ch.isdigit())
                    num_txt = digits or str(xge_bond_counter)
                    xge_badges.append((num_txt, kind, gkey))
                    by = (py - 22.0) if is_top else (y + h + 4.0)
                    if kind == "storage":
                        b_style = f"rounded=0;whiteSpace=wrap;html=1;fillColor=#111827;strokeColor=#111827;fontColor=#FFFFFF;fontSize=10;fontStyle=1;fontFamily={ff};"
                    else:
                        b_style = f"rounded=0;whiteSpace=wrap;html=1;fillColor=#FFD700;strokeColor=#B45309;fontColor=#111827;fontSize=10;fontStyle=1;fontFamily={ff};"
                    bid = f"{cid}_badge"
                    brect = Rect(px + 1.0, by, 18.0, 18.0)
                    add_vertex(root, bid, num_txt, b_style, brect.x, brect.y, brect.w, brect.h)
                    node_rects[bid] = brect
                    obstacles.append(Obstacle(brect, "badge", bid))
                    # Attach cable directly to outer edge of badge so NO line ever cuts badge digit!
                    attach_id = bid

                port_cells[iface.name] = attach_id
                port_side[iface.name] = side

            for gkey, xs in ge_bond_groups.items():
                if len(xs) >= 2:
                    ox = min(xs) - 6.0
                    ow = (max(xs) + 18.0) - ox + 6.0
                    oy = (py - 20.0) if is_top else (y + h + 4.0)
                    add_vertex(
                        root,
                        f"{pid}_{side}_bond_{gkey}",
                        "",
                        "ellipse;whiteSpace=wrap;html=1;dashed=1;dashPattern=3 3;strokeColor=#0070C0;strokeWidth=2;fillColor=none;",
                        ox, oy, ow, 16.0,
                    )
                    has_ge_bond = True
                    bond_notes.append(t("phys_lacp_ge", lang, lag_key=gkey, cnt=len(xs)))

            if len(xge_badges) >= 2:
                by_kind: dict[str, int] = defaultdict(int)
                for _, knd, _ in xge_badges:
                    by_kind[knd] += 1
                for knd, cnt in by_kind.items():
                    if cnt >= 2:
                        plane_nm = t("phys_plane_storage" if knd == "storage" else "phys_plane_biz", lang)
                        bond_notes.append(t("phys_lacp_xge", lang, plane=plane_nm, cnt=cnt, bw=cnt * 10))

        if mgmt_list:
            for idx, iface in enumerate(mgmt_list[:2]):
                used_port_cats.add("mgmt")
                px = (x + 20.0 + idx * 32.0) if mgmt_on_left else (x + w - 34.0 - idx * 32.0)
                cid = f"{pid}_{side}_mgmt_{idx}"
                port_cells[iface.name] = cid
                port_side[iface.name] = side
                add_vertex(root, cid, "", "rounded=0;whiteSpace=wrap;html=1;fillColor=#F2F2F2;strokeColor=#FF0000;strokeWidth=2;", px, py, 18.0, 20.0)
                node_rects[cid] = Rect(px, py, 18.0, 20.0)
                lbl_y = (py + 21.0) if is_top else (py - 16.0)
                add_text(root, f"{cid}_lbl", "Mgmt", px - 14.0, lbl_y, 46.0, 14.0, font_size=9, bold=True, align="center", font_family=ff)
                obstacles.append(Obstacle(Rect(px - 10.0, lbl_y, 38.0, 14.0), "label", f"{cid}_lbl"))

    has_ge_bond = False
    _render_side(top_ports, "top")
    _render_side(bot_ports, "bottom")
    return port_cells, port_side, bond_notes, xge_badges, used_port_cats, has_ge_bond


def render_physical_diagram(
    mxfile: ET.Element,
    model: TopologyModel,
    icons: IconLibrary,
    options: DiagramOptions,
) -> None:
    """Render Page 2: Physical Network Architecture Diagram."""
    lang = get_lang(options)
    ff = drawio_font_family(lang)
    phys_devs = [d for d in model.devices if not d.is_vm]
    dev_map = {d.id: d for d in phys_devs}
    cables_by_dev: dict[int, list[CableLink]] = defaultdict(list)
    adj_map: dict[int, set[int]] = defaultdict(set)
    for c in model.cables:
        cables_by_dev[c.a_device_id].append(c)
        cables_by_dev[c.b_device_id].append(c)
        adj_map[c.a_device_id].add(c.b_device_id)
        adj_map[c.b_device_id].add(c.a_device_id)

    ext_devs = [d for d in phys_devs if d.net_layer == "external"]
    sec_devs = [d for d in phys_devs if d.net_layer == "security_boundary"]
    border_fws = [d for d in sec_devs if d.icon_key != "ot_firewall"]
    ot_fws = [d for d in sec_devs if d.icon_key == "ot_firewall"]
    core_devs = [d for d in phys_devs if d.net_layer in ("core", "core_agg")]
    router_devs = [d for d in core_devs if d.icon_key == "router"]
    core_sws = [d for d in core_devs if d.icon_key != "router"]
    agg_sws = [d for d in phys_devs if d.net_layer == "aggregation"]
    servers = [d for d in phys_devs if d.net_layer == "resource_pool"]
    sec_appliances = [d for d in phys_devs if d.net_layer == "security_ops"]
    lower_sws = [d for d in phys_devs if d.net_layer == "access"]
    downlink_devs = [d for d in phys_devs if d.net_layer == "terminal"]

    def _dev_lbl(d: DeviceNode) -> str:
        if options.show_ip and d.short_ip:
            return f"{d.name}<br><font style='font-size:10px;' color='#4B5563'>{d.short_ip}</font>"
        return d.name

    def _est_w(d: DeviceNode, fs: float = DEVICE_FONT_SIZE) -> float:
        w, _ = measure_text_box(_dev_lbl(d), fs)
        return max(w, 60.0)

    # Strict non-overlapping column layout with dedicated empty routing corridors
    has_left_wing = bool(ot_fws or sec_appliances)
    has_right_wing = bool(agg_sws)
    has_wings = has_left_wing or has_right_wing

    # Determine server placement purely from real cables (no site-name hardcoding):
    # If servers uplink ONLY to access switches (no core/agg/fw links), place them cleanly below access.
    srv_id_set = {d.id for d in servers}
    upper_srv_layers = {"core", "core_agg", "aggregation", "security_boundary"}
    has_upper_srv_link = False
    has_lower_srv_link = False
    for c in model.cables:
        da_c, db_c = dev_map.get(c.a_device_id), dev_map.get(c.b_device_id)
        if not da_c or not db_c:
            continue
        if (da_c.id in srv_id_set and db_c.net_layer in upper_srv_layers) or (
            db_c.id in srv_id_set and da_c.net_layer in upper_srv_layers
        ):
            has_upper_srv_link = True
        if (da_c.id in srv_id_set and db_c.net_layer == "access") or (
            db_c.id in srv_id_set and da_c.net_layer == "access"
        ):
            has_lower_srv_link = True
    servers_below_access = bool(servers and lower_sws and has_lower_srv_link and not has_upper_srv_link)

    # Classify access switches into server-data-attached (prod) vs wing/other (left OT / right mgmt+office).
    # Switches connected to servers ONLY via BMC/Mgmt cables stay in other_sws under management.
    def _has_non_bmc_server_link(sw: DeviceNode) -> bool:
        for c in cables_by_dev.get(sw.id, ()):
            oid = c.b_device_id if c.a_device_id == sw.id else c.a_device_id
            if oid not in srv_id_set:
                continue
            if infer_link_plane(c, dev_map.get(c.a_device_id), dev_map.get(c.b_device_id)) != "bmc":
                return True
        return False

    prod_sws = [d for d in lower_sws if _has_non_bmc_server_link(d)]
    other_sws = [d for d in lower_sws if d not in prod_sws]
    if not prod_sws:
        prod_sws = list(lower_sws)
        other_sws = []

    ot_fw_id_set = {d.id for d in ot_fws}

    def _links_to_ot_fw(sw: DeviceNode) -> bool:
        return any(
            (c.b_device_id if c.a_device_id == sw.id else c.a_device_id) in ot_fw_id_set
            for c in cables_by_dev.get(sw.id, ())
        )

    left_other_sws = [d for d in other_sws if _links_to_ot_fw(d)]
    if left_other_sws:
        left_ids = {d.id for d in left_other_sws}
        left_zones = {d.security_zone for d in left_other_sws if d.security_zone}
        for d in other_sws:
            if d.id not in left_ids and d.security_zone in left_zones:
                left_other_sws.append(d)
    left_other_id_set = {d.id for d in left_other_sws}
    right_other_sws = [d for d in other_sws if d.id not in left_other_id_set]

    # Pure topological trigger for 3-column layout: left OT/SecOps/Prod, center Core/Agg/Office+Mgmt, right Servers.
    agg_id_set = {d.id for d in agg_sws}
    prod_sw_init_set = {d.id for d in prod_sws}
    agg_links_to_prod = any(
        (c.a_device_id in agg_id_set and c.b_device_id in prod_sw_init_set)
        or (c.b_device_id in agg_id_set and c.a_device_id in prod_sw_init_set)
        for c in model.cables
    )
    servers_in_right_wing = bool(
        servers and agg_sws and has_left_wing and not servers_below_access and not agg_links_to_prod
    )

    if servers_in_right_wing:
        srv_w = 248.0 if len(servers) >= 3 else 244.0
        srv_gap = 36.0 if len(servers) >= 3 else 48.0
    else:
        srv_w = 270.0 if len(servers) >= 3 else 250.0
        srv_gap = 64.0 if len(servers) >= 3 else (110.0 if servers_below_access else 320.0)
    srv_h = 122.0 if options.show_ip else 96.0
    servers_total_w = len(servers) * srv_w + max(0, len(servers) - 1) * srv_gap

    left_box_x = 64.0 if ot_fws else 34.0
    left_box_w = 240.0 if has_left_wing else 0.0
    lane_left_w = (196.0 if ot_fws else 140.0) if has_left_wing else 0.0
    right_box_w = 240.0 if has_right_wing else 0.0
    lane_right_w = (164.0 if ot_fws else 132.0) if has_right_wing else 0.0

    center_min_w = max(servers_total_w, len(prod_sws) * 195.0 + 180.0, 540.0)
    # Pre-compute exact outer label margins for left/right other_sws grouped by zone
    other_by_zone: dict[str, list[DeviceNode]] = defaultdict(list)
    for d in right_other_sws:
        other_by_zone[d.security_zone or "other"].append(d)
    pref_z = ("office", "management") if servers_in_right_wing else ("management", "office")
    other_z_order = [z for z in pref_z if z in other_by_zone] + [z for z in sorted(other_by_zone) if z not in pref_z]
    max_other_lbl = max((_est_w(d, SECONDARY_FONT_SIZE) for d in right_other_sws), default=84.0)
    max_left_lbl = max((_est_w(d, SECONDARY_FONT_SIZE) for d in left_other_sws), default=84.0)
    max_prod_lbl = max((_est_w(d, DEVICE_FONT_SIZE if len(lower_sws) <= 2 else SECONDARY_FONT_SIZE) for d in prod_sws), default=84.0)
    max_agg_lbl = max((_est_w(d, DEVICE_FONT_SIZE) for d in agg_sws), default=76.0)
    other_pair_step = 160.0 if servers_in_right_wing else 175.0
    other_zone_gap = max(215.0, 2.0 * max_other_lbl + 60.0) if servers_in_right_wing else max(215.0, 2.0 * max_other_lbl + 76.0)
    other_span_total = sum((len(other_by_zone[z]) - 1) * other_pair_step + 68.0 for z in other_z_order) + max(0, len(other_z_order) - 1) * other_zone_gap

    left_other_x0 = 0.0
    left_other_right_edge = 0.0
    left_pair_step = 148.0 if servers_in_right_wing else other_pair_step
    if left_other_sws:
        left_other_x0 = max(left_box_x + 40.0, 34.0 + 18.0 + max_left_lbl + 10.0) if not servers_in_right_wing else max(124.0, 28.0 + 12.0 + max_left_lbl + 6.0)
        left_other_span = (len(left_other_sws) - 1) * left_pair_step + 68.0
        left_other_right_edge = left_other_x0 + left_other_span + max_left_lbl + 6.0

    agg_box_w = 0.0
    agg_box_x = 0.0
    agg_pair_gap = 296.0
    srv_x0 = 0.0
    if servers_in_right_wing:
        agg_box_w = max(460.0, agg_pair_gap + 68.0 + 2.0 * (max_agg_lbl + 26.0))
        half_center_needed = max(other_span_total / 2.0 + max_other_lbl + 6.0, agg_box_w / 2.0)
        min_center_left = max(left_box_x + left_box_w + lane_left_w, left_other_right_edge + 56.0)
        center_x = min_center_left + half_center_needed
        center_left_x = center_x - half_center_needed
        center_right_x = center_x + half_center_needed
        agg_box_x = center_x - agg_box_w / 2.0
        right_mid_lbl_edge = center_x + other_span_total / 2.0 + max_other_lbl + 6.0
        srv_x0 = max(agg_box_x + agg_box_w + 136.0, right_mid_lbl_edge + 76.0)
        page_w = int(max(1800.0, srv_x0 + servers_total_w + 92.0))
    elif has_wings and right_other_sws:
        prod_half = ((len(prod_sws) - 1) * 240.0 + 68.0) / 2.0 + max_prod_lbl + 36.0
        center_block_w = max(servers_total_w, prod_half * 2.0)
        min_center_left = left_box_x + left_box_w + lane_left_w
        if left_other_sws:
            min_center_left = max(min_center_left, left_other_right_edge + 56.0 + max_prod_lbl - max(0.0, (servers_total_w - ((len(prod_sws) - 1) * 240.0 + 68.0)) / 2.0))
        needed_w = min_center_left + center_block_w + max(lane_right_w, 80.0) + max(right_box_w, other_span_total + max_other_lbl + 60.0) + 56.0
        page_w = int(max(1800.0, needed_w))
        center_left_x = left_box_x + left_box_w + lane_left_w if has_left_wing else 40.0
        center_x = center_left_x + max(servers_total_w, (len(prod_sws) - 1) * 240.0 + 68.0 + 2.0 * max_prod_lbl) / 2.0 + 20.0
        if left_other_sws:
            min_px0 = left_other_right_edge + max_prod_lbl + 56.0
            prod_half_no_lbl = ((len(prod_sws) - 1) * 240.0 + 68.0) / 2.0
            center_x = max(center_x, min_px0 + prod_half_no_lbl)
        center_right_x = page_w - 30.0 - right_box_w - lane_right_w
    elif has_wings:
        page_w = int(max(1440.0, left_box_x + left_box_w + lane_left_w + center_min_w + lane_right_w + right_box_w + 56.0))
        center_left_x = left_box_x + left_box_w + lane_left_w if has_left_wing else 40.0
        center_right_x = (page_w - 30.0 - right_box_w - lane_right_w) if has_right_wing else (page_w - 40.0)
        center_x = (center_left_x + center_right_x) / 2.0
    else:
        page_w = int(max(1080.0, servers_total_w + 220.0, len(lower_sws) * 200.0 + 240.0))
        center_left_x = 40.0
        center_right_x = page_w - 40.0
        center_x = (center_left_x + center_right_x) / 2.0

    # Vertical rows with generous multi-track corridor heights (zero hugging/gluing)
    y_cloud = 54.0
    y_fw = 140.0
    has_router_row = bool(router_devs and core_sws)
    y_router = (y_fw + 132.0) if border_fws else 142.0
    y_core = (y_router + 132.0) if has_router_row else ((y_fw + 172.0) if border_fws else 150.0)
    left_wing_start_y = y_core + (220.0 if servers_in_right_wing else (228.0 if (ot_fws and len(sec_appliances) >= 3) else (196.0 if has_left_wing else 148.0)))
    otfw_box_h_est = (124.0 if options.show_ip else 104.0) if ot_fws else 0.0
    secops_row_h = 104.0 if options.show_ip else 90.0
    secops_step = 100.0 if options.show_ip else 88.0
    secops_box_h_est = (36.0 + len(sec_appliances) * secops_row_h + (28.0 if options.show_ip else 0.0)) if sec_appliances else 0.0
    left_wing_bot_est = left_wing_start_y
    if ot_fws:
        left_wing_bot_est += otfw_box_h_est + 26.0
    if sec_appliances:
        left_wing_bot_est += secops_box_h_est

    y_agg = y_core + 250.0
    if servers_in_right_wing:
        agg_box_h_est = 128.0
        agg_box_bot_est = (y_agg - 30.0) + agg_box_h_est
        y_srv = y_agg + 72.0
        y_lower = max(y_srv + srv_h + 210.0, left_wing_bot_est + 60.0, agg_box_bot_est + 108.0)
        y_down = y_lower + 158.0
        y_legend = y_down + (116.0 if downlink_devs else 32.0)
    elif servers_below_access:
        y_lower = y_core + 168.0
        y_srv = y_lower + 158.0
        y_down = y_srv + srv_h + (140.0 if has_wings else 112.0)
        y_legend = (y_down + 116.0) if downlink_devs else (y_srv + srv_h + 44.0)
        agg_box_h_est = (42.0 + len(agg_sws) * 114.0) if agg_sws else 0.0
        agg_box_bot_est = (y_srv - 30.0 + agg_box_h_est) if agg_sws else 0.0
    else:
        y_srv = y_core + (320.0 if (has_wings and ot_fws) else (304.0 if has_wings else 172.0))
        agg_box_h_est = (42.0 + len(agg_sws) * 114.0) if agg_sws else 0.0
        agg_box_bot_est = (y_srv - 30.0 + agg_box_h_est) if agg_sws else 0.0
        y_lower = (y_srv + srv_h + (162.0 if has_wings else 112.0)) if servers else (y_core + 180.0)
        if ot_fws and sec_appliances:
            y_lower = max(y_lower, left_wing_bot_est + 68.0)
        if agg_sws and right_other_sws:
            y_lower = max(y_lower, agg_box_bot_est + 104.0)
        y_down = y_lower + (176.0 if (has_wings and len(downlink_devs) >= 8) else (158.0 if has_wings else 128.0))
        y_legend = y_down + (116.0 if downlink_devs else 32.0)
    page_h = int(y_legend + 142.0)

    root = add_diagram_page(mxfile, t("phys_tab", lang), "physical-network", page_w, page_h)

    proj = options.project_title or model.site.project_name
    phys_title_base = t("phys_title", lang)
    title_txt = f"{proj} {phys_title_base}" if proj else phys_title_base
    add_text(root, "phys_title", title_txt, 40, 14, 680, 32, font_size=TITLE_FONT_SIZE, font_color="#005073", bold=True, font_family=ff)
    ver, mdate, author, reviewer, _ = resolve_version_meta(model.site, options)
    add_text(root, "phys_ver_top", t("meta_version_top", lang, version=ver, mod_date=mdate), page_w - 380, 18, 340, 22, font_size=SECONDARY_FONT_SIZE, font_color="#4B5563", align="right", font_family=ff)

    node_ids: dict[int, str] = {}
    node_rects: dict[str, Rect] = {}
    obstacles: list[Obstacle] = []
    zone_borders: list[Rect] = []
    dev_center_y: dict[int, float] = {}
    used_planes: set[str] = set()
    used_ports: set[str] = set()
    all_bond_notes: list[str] = []
    any_ge_bond = False
    any_xge_bond_storage = False
    any_xge_bond_biz = False
    direct_edges: list[tuple[str, str, str, str, float, float, float, float, str]] = []

    def _place_icon_obs(
        dev: DeviceNode,
        cid: str,
        x: float,
        y: float,
        w: float,
        h: float,
        label_side: str = "bottom",
        fs: int = DEVICE_FONT_SIZE,
        min_lw: float | None = None,
    ) -> None:
        lbl = _dev_lbl(dev)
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
            lr = node_label_rect(nr, lbl, label_side, fs, spacing=6.0 if label_side in ("left", "right") else 3.0)
            if lr:
                obstacles.append(Obstacle(lr, "label", cid))

    # 1. External Cloud
    cloud_id = "phys_external_cloud"
    cloud_label = ext_devs[0].name if ext_devs else t("phys_ext_cloud", lang)
    cloud_rect = Rect(center_x - 62.0, y_cloud, 124.0, 44.0)
    add_vertex(
        root, cloud_id, cloud_label,
        f"shape=cloud;whiteSpace=wrap;html=1;fillColor=#D9EAF7;strokeColor=#00AEEF;strokeWidth=2;fontSize={DEVICE_FONT_SIZE};fontStyle=1;fontFamily={ff};",
        cloud_rect.x, cloud_rect.y, cloud_rect.w, cloud_rect.h,
    )
    node_rects[cloud_id] = cloud_rect
    obstacles.append(Obstacle(cloud_rect, "node", cloud_id))
    for d in ext_devs:
        node_ids[d.id] = cloud_id
        dev_center_y[d.id] = cloud_rect.cy

    # 2. Border Firewall(s) - RIGHT for single, LEFT/RIGHT for pair (distributed cloud entryX)
    if border_fws:
        fw_step = 190.0
        fw_span = (len(border_fws) - 1) * fw_step + 76.0
        fx0 = center_x - fw_span / 2.0
        n_fw = len(border_fws)
        cloud_slots = [0.5] if n_fw == 1 else ([0.34, 0.66] if n_fw == 2 else [round(0.22 + k * 0.56 / (n_fw - 1), 4) for k in range(n_fw)])
        for i, d in enumerate(border_fws):
            cid = f"phys_dev_{d.id}"
            node_ids[d.id] = cid
            dev_center_y[d.id] = y_fw + 27.0
            ls = "right" if n_fw == 1 else ("left" if i == 0 else "right")
            _place_icon_obs(d, cid, fx0 + i * fw_step, y_fw, 76.0, 54.0, label_side=ls)
            direct_edges.append((f"phys_fw_cloud_{d.id}", cid, cloud_id, "external_link", 0.5, 0.0, cloud_slots[i], 1.0, ""))
            used_planes.add("external_link")
        fw_lbl_txt = t("phys_fw_label", lang)
        fw_tw, fw_th = measure_text_box(fw_lbl_txt, SECONDARY_FONT_SIZE)
        lbl_x = fx0 + fw_span + (100.0 if len(border_fws) >= 2 or len(border_fws) == 1 else 20.0)
        add_text(root, "fw_gateway_label", fw_lbl_txt, lbl_x, y_fw + 16.0, max(126.0, fw_tw + 12.0), 20, font_size=SECONDARY_FONT_SIZE, font_color="#DC2626", bold=True, font_family=ff)
        obstacles.append(Obstacle(Rect(lbl_x, y_fw + 16.0, max(108.0, fw_tw), max(18.0, fw_th)), "zone_title", "fw_gateway_label"))

    # 3a. Router sub-row (single centered -> RIGHT label)
    if has_router_row:
        r_span = (len(router_devs) - 1) * 185.0 + 68.0
        rx0 = center_x - r_span / 2.0
        for i, d in enumerate(router_devs):
            cid = f"phys_dev_{d.id}"
            node_ids[d.id] = cid
            dev_center_y[d.id] = y_router + 34.0
            ls = "right" if len(router_devs) == 1 else ("left" if i == 0 else "right")
            _place_icon_obs(d, cid, rx0 + i * 185.0, y_router, 68.0, 68.0, label_side=ls)

    # 3b. Core Switches (outer LEFT/RIGHT labels; larger 80x80 icon in 3-col layout)
    core_list = core_sws if core_sws else router_devs
    if core_list:
        core_sz = 80.0 if servers_in_right_wing else 70.0
        u_gap = 280.0 if servers_in_right_wing else (180.0 if (not has_wings and len(core_list) == 2) else 330.0)
        u_span = (len(core_list) - 1) * u_gap + core_sz
        ux0 = center_x - u_span / 2.0
        for i, d in enumerate(core_list):
            cid = f"phys_dev_{d.id}"
            node_ids[d.id] = cid
            dev_center_y[d.id] = y_core + core_sz / 2.0
            ls = "right" if len(core_list) == 1 else ("left" if i == 0 else "right")
            _place_icon_obs(d, cid, ux0 + i * u_gap, y_core, core_sz, core_sz, label_side=ls)

    # 4a. Left wing: Industrial OT Firewalls & Security Ops appliances
    left_cur_y = left_wing_start_y
    otfw_box_bottom = left_cur_y
    secops_box_bottom = left_cur_y
    if ot_fws:
        otfw_box_h = 124.0 if options.show_ip else 104.0
        otfw_lbl = t("phys_otfw_box", lang)
        add_vertex(
            root, "phys_otfw_box", otfw_lbl,
            f"rounded=1;whiteSpace=wrap;html=1;fillColor=#FFF1F2;strokeColor=#DC2626;strokeWidth=1.5;dashed=1;dashPattern=6 4;fontSize={SECONDARY_FONT_SIZE};fontColor=#B91C1C;fontStyle=1;align=center;verticalAlign=top;spacingTop=6;fontFamily={ff};",
            left_box_x, left_cur_y, left_box_w, otfw_box_h,
        )
        zone_borders.append(Rect(left_box_x, left_cur_y, left_box_w, otfw_box_h))
        tw, th = measure_text_box(otfw_lbl, SECONDARY_FONT_SIZE)
        obstacles.append(Obstacle(Rect(left_box_x + (left_box_w - tw) / 2.0, left_cur_y + 6.0, tw, th), "zone_title", "phys_otfw_box"))
        for i, d in enumerate(ot_fws[:2]):
            cid = f"phys_dev_{d.id}"
            node_ids[d.id] = cid
            dev_center_y[d.id] = left_cur_y + 54.0
            ix = left_box_x + 16.0 + i * 116.0
            _place_icon_obs(d, cid, ix, left_cur_y + 30.0, 74.0, 44.0, label_side="bottom", fs=SECONDARY_FONT_SIZE)
        otfw_box_bottom = left_cur_y + otfw_box_h
        left_cur_y += otfw_box_h + 26.0
        secops_box_bottom = left_cur_y

    if sec_appliances:
        ap_h = secops_box_h_est
        secops_lbl = t("phys_secops_box", lang)
        add_vertex(
            root, "phys_secops_box", secops_lbl,
            f"rounded=1;whiteSpace=wrap;html=1;fillColor=#FFFBEB;strokeColor=#D97706;strokeWidth=1.5;dashed=1;dashPattern=6 4;fontSize={SECONDARY_FONT_SIZE};fontColor=#B45309;fontStyle=1;align=center;verticalAlign=top;spacingTop=6;fontFamily={ff};",
            left_box_x, left_cur_y, left_box_w, ap_h,
        )
        zone_borders.append(Rect(left_box_x, left_cur_y, left_box_w, ap_h))
        tw, th = measure_text_box(secops_lbl, SECONDARY_FONT_SIZE)
        obstacles.append(Obstacle(Rect(left_box_x + (left_box_w - tw) / 2.0, left_cur_y + 6.0, tw, th), "zone_title", "phys_secops_box"))
        for i, d in enumerate(sec_appliances):
            cid = f"phys_dev_{d.id}"
            node_ids[d.id] = cid
            iy = left_cur_y + 30.0 + i * secops_step
            dev_center_y[d.id] = iy + 32.0
            _place_icon_obs(d, cid, left_box_x + (left_box_w - 54.0) / 2.0, iy, 54.0, 68.0, label_side="bottom", fs=SECONDARY_FONT_SIZE, min_lw=136)
        secops_box_bottom = left_cur_y + ap_h

    # 4b. Aggregation switches (centered horizontal pair directly under cores when servers_in_right_wing, else right wing)
    if agg_sws and servers_in_right_wing:
        ah = 128.0
        ay = y_agg - 30.0
        agg_lbl = t("phys_agg_box", lang)
        add_vertex(
            root, "phys_agg_box", agg_lbl,
            f"rounded=1;whiteSpace=wrap;html=1;fillColor=#F8FAFC;strokeColor=#64748B;strokeWidth=1.5;dashed=1;dashPattern=6 4;fontSize={SECONDARY_FONT_SIZE};fontColor=#334155;fontStyle=1;align=center;verticalAlign=top;spacingTop=6;fontFamily={ff};",
            agg_box_x, ay, agg_box_w, ah,
        )
        zone_borders.append(Rect(agg_box_x, ay, agg_box_w, ah))
        tw, th = measure_text_box(agg_lbl, SECONDARY_FONT_SIZE)
        obstacles.append(Obstacle(Rect(agg_box_x + (agg_box_w - tw) / 2.0, ay + 6.0, tw, th), "zone_title", "phys_agg_box"))
        n_agg = len(agg_sws)
        agg_span = (n_agg - 1) * agg_pair_gap + 68.0
        ax0 = center_x - agg_span / 2.0
        for i, d in enumerate(agg_sws):
            cid = f"phys_dev_{d.id}"
            node_ids[d.id] = cid
            iy = y_agg
            dev_center_y[d.id] = iy + 34.0
            ls = "left" if (n_agg >= 2 and i == 0) else "right"
            _place_icon_obs(d, cid, ax0 + i * agg_pair_gap, iy, 68.0, 68.0, label_side=ls, fs=DEVICE_FONT_SIZE)
    elif agg_sws:
        rx = page_w - 30.0 - right_box_w
        ah = 42.0 + len(agg_sws) * 114.0
        agg_lbl = t("phys_agg_box", lang)
        add_vertex(
            root, "phys_agg_box", agg_lbl,
            f"rounded=1;whiteSpace=wrap;html=1;fillColor=#F8FAFC;strokeColor=#64748B;strokeWidth=1.5;dashed=1;dashPattern=6 4;fontSize={SECONDARY_FONT_SIZE};fontColor=#334155;fontStyle=1;align=center;verticalAlign=top;spacingTop=6;fontFamily={ff};",
            rx, y_srv - 30.0, right_box_w, ah,
        )
        zone_borders.append(Rect(rx, y_srv - 30.0, right_box_w, ah))
        tw, th = measure_text_box(agg_lbl, SECONDARY_FONT_SIZE)
        obstacles.append(Obstacle(Rect(rx + (right_box_w - tw) / 2.0, y_srv - 24.0, tw, th), "zone_title", "phys_agg_box"))
        for i, d in enumerate(agg_sws):
            cid = f"phys_dev_{d.id}"
            node_ids[d.id] = cid
            iy = y_srv + 8.0 + i * 112.0
            dev_center_y[d.id] = iy + 34.0
            _place_icon_obs(d, cid, rx + 26.0, iy, 68.0, 68.0, label_side="right", fs=DEVICE_FONT_SIZE)

    # 5. Pre-register Y positions & X layout of lower access switches before drawing server ports
    lower_pos: list[tuple[DeviceNode, float, float, str]] = []
    if lower_sws:
        # Group other_sws by security zone so pairs stay together
        prod_ordered = order_by_barycenter(
            prod_sws, lambda d: d.id,
            lambda did: [node_rects[node_ids[p]].cx for p in adj_map.get(did, ()) if p in node_ids],
        )
        p_sw_w = 70.0 if (not has_wings and len(prod_ordered) == 2) else 68.0
        p_gap = 180.0 if (not has_wings and len(prod_ordered) == 2) else 240.0
        p_span = (len(prod_ordered) - 1) * p_gap + p_sw_w
        px0 = center_x - p_span / 2.0
        def _is_pair_neighbor(d1: DeviceNode, d2: DeviceNode) -> bool:
            if d1.security_zone and d1.security_zone == d2.security_zone:
                return True
            for c in cables_by_dev.get(d1.id, ()):
                oid = c.b_device_id if c.a_device_id == d1.id else c.a_device_id
                if oid == d2.id and infer_link_plane(c, dev_map.get(c.a_device_id), dev_map.get(c.b_device_id)) == "stack":
                    return True
            return False

        def _pair_label_sides(seq: list[DeviceNode]) -> list[str]:
            n = len(seq)
            if n <= 1:
                return ["right"] * n
            out = ["right"] * n
            idx = 0
            while idx < n:
                if idx + 1 < n and _is_pair_neighbor(seq[idx], seq[idx + 1]):
                    out[idx] = "left"
                    out[idx + 1] = "right"
                    idx += 2
                else:
                    out[idx] = "left" if idx == 0 else "right"
                    idx += 1
            return out

        if left_other_sws:
            lo_sides = _pair_label_sides(left_other_sws)
            for i, d in enumerate(left_other_sws):
                lower_pos.append((d, left_other_x0 + i * left_pair_step, y_lower, lo_sides[i]))
                dev_center_y[d.id] = y_lower + 34.0

        if servers_in_right_wing:
            # Center office + management access switches directly beneath agg_sws, put prod_sws under right-wing servers
            mid_cursor = center_x - other_span_total / 2.0
            for z in other_z_order:
                zlist = other_by_zone[z]
                z_sides = _pair_label_sides(zlist)
                for i, d in enumerate(zlist):
                    lower_pos.append((d, mid_cursor + i * other_pair_step, y_lower, z_sides[i]))
                    dev_center_y[d.id] = y_lower + 34.0
                mid_cursor += (len(zlist) - 1) * other_pair_step + 68.0 + other_zone_gap
            prod_center_x = srv_x0 + servers_total_w / 2.0
            px0 = prod_center_x - p_span / 2.0
            prod_sides = _pair_label_sides(prod_ordered)
            for i, d in enumerate(prod_ordered):
                lower_pos.append((d, px0 + i * p_gap, y_lower, prod_sides[i]))
                dev_center_y[d.id] = y_lower + 34.0
        else:
            prod_sides = _pair_label_sides(prod_ordered)
            for i, d in enumerate(prod_ordered):
                lower_pos.append((d, px0 + i * p_gap, y_lower, prod_sides[i]))
                dev_center_y[d.id] = y_lower + 34.0

            if right_other_sws:
                # Strictly separate prod_sws[-1] RIGHT label from right_other_sws[0] LEFT label
                min_start = px0 + p_span + max_prod_lbl + max_other_lbl + 56.0
                right_cursor = max(min_start, page_w - 40.0 - max_other_lbl - 24.0 - other_span_total)
                for z in other_z_order:
                    zlist = other_by_zone[z]
                    z_sides = _pair_label_sides(zlist)
                    for i, d in enumerate(zlist):
                        lower_pos.append((d, right_cursor + i * other_pair_step, y_lower, z_sides[i]))
                        dev_center_y[d.id] = y_lower + 34.0
                    right_cursor += (len(zlist) - 1) * other_pair_step + 68.0 + other_zone_gap

    dev_center_x: dict[int, float] = {d.id: nr.cx for d in phys_devs if d.id in node_ids and (nr := node_rects.get(node_ids[d.id])) is not None}
    for d, px, _py, _ls in lower_pos:
        dev_center_x[d.id] = px + (70.0 if (not has_wings and len(lower_pos) == 2) else 68.0) / 2.0
    for d in downlink_devs:
        dev_center_y[d.id] = y_down + 34.0
    for d in servers:
        dev_center_y[d.id] = y_srv + srv_h / 2.0

    # 6. Servers (right wing when servers_in_right_wing, else centered; dynamic top/bottom ports + adaptive Mgmt side)
    port_cell_lookup: dict[tuple[int, str], str] = {}
    port_side_lookup: dict[tuple[int, str], str] = {}
    sx0_actual = srv_x0 if servers_in_right_wing else (center_x - servers_total_w / 2.0)
    if servers:
        for i, d in enumerate(servers):
            cid = f"phys_dev_{d.id}"
            node_ids[d.id] = cid
            pcells, psides, bnotes, xge_b, p_cats, srv_has_ge_bond = _draw_server_chassis(
                root, d, cables_by_dev[d.id], dev_center_y,
                sx0_actual + i * (srv_w + srv_gap), y_srv, srv_w, srv_h,
                options, node_rects, obstacles,
                dev_center_x=dev_center_x if servers_in_right_wing else None,
            )
            for ifname, pcid in pcells.items():
                port_cell_lookup[(d.id, ifname)] = pcid
                port_side_lookup[(d.id, ifname)] = psides[ifname]
            used_ports.update(p_cats)
            if srv_has_ge_bond:
                any_ge_bond = True
            for bn in bnotes:
                if bn not in all_bond_notes:
                    all_bond_notes.append(bn)
            for _, kind, _ in xge_b:
                if kind == "storage":
                    any_xge_bond_storage = True
                else:
                    any_xge_bond_biz = True

    # 7. Lower Switches (Access L2) with outer LEFT/RIGHT labels
    sw_x_by_id: dict[int, float] = {}
    lower_sw_w = 70.0 if (not has_wings and len(lower_pos) == 2) else 68.0
    for d, px, py, ls in lower_pos:
        cid = f"phys_dev_{d.id}"
        node_ids[d.id] = cid
        sw_x_by_id[d.id] = px + lower_sw_w / 2.0
        _place_icon_obs(d, cid, px, py, lower_sw_w, lower_sw_w, label_side=ls, fs=DEVICE_FONT_SIZE if len(lower_pos) <= 2 else SECONDARY_FONT_SIZE)

    # 8. Downlink Region Box (ordered by parent access switch X, keeping wireless peers adjacent!)
    if downlink_devs:
        shown_down = order_by_barycenter(
            downlink_devs[:12],
            lambda d: d.id,
            lambda did: [sw_x_by_id[p] for p in adj_map.get(did, ()) if p in sw_x_by_id],
        )
        # Pull any terminal-only peer (e.g. 移动PDA平板 linked via WiFi to 无线AP) right beside its AP!
        down_id_set = {d.id for d in shown_down}
        anchored = [d for d in shown_down if any(p in sw_x_by_id for p in adj_map.get(d.id, ()))]
        floating = [d for d in shown_down if d not in anchored]
        if floating:
            new_order = list(anchored)
            for fd in floating:
                peer_idxs = [i for i, ad in enumerate(new_order) if ad.id in adj_map.get(fd.id, ()) and ad.id in down_id_set]
                if peer_idxs:
                    new_order.insert(peer_idxs[0] + 1, fd)
                else:
                    new_order.append(fd)
            shown_down = new_order
        dw = max(640.0, min(page_w - 100.0, len(shown_down) * 144.0 + 80.0))
        if servers_in_right_wing:
            dl_parent_xs = [
                sw_x_by_id[p]
                for td in shown_down
                for p in adj_map.get(td.id, ())
                if p in sw_x_by_id
            ]
            sw_mid = (min(dl_parent_xs) + max(dl_parent_xs)) / 2.0 if dl_parent_xs else center_x
            dx0 = max(40.0, min(page_w - 40.0 - dw, sw_mid - dw / 2.0))
        elif sw_x_by_id:
            sw_mid = (min(sw_x_by_id.values()) + max(sw_x_by_id.values())) / 2.0
            dx0 = max(40.0, min(page_w - 40.0 - dw, sw_mid - dw / 2.0))
        else:
            dx0 = (page_w - dw) / 2.0
        zone_borders.append(Rect(dx0, y_down, dw, 96.0))
        add_vertex(
            root, "phys_downlink_region", "",
            "rounded=0;whiteSpace=wrap;html=1;fillColor=#F7FBFF;strokeColor=#00AEEF;strokeWidth=1.5;dashed=1;dashPattern=6 4;",
            dx0, y_down, dw, 96.0,
        )
        dl_lbl = t("phys_downlink_label", lang)
        dl_tw, dl_th = measure_text_box(dl_lbl, SECONDARY_FONT_SIZE)
        dl_box_w = max(180.0, dl_tw + 16.0)
        dl_obs_w = max(130.0 if lang == "zh" else dl_tw, dl_tw)
        add_text(root, "phys_downlink_label", dl_lbl, dx0 + (dw - dl_box_w) / 2.0, y_down + 4.0, dl_box_w, 18, font_size=SECONDARY_FONT_SIZE, font_color="#0070C0", bold=True, align="center", font_family=ff)
        obstacles.append(Obstacle(Rect(dx0 + (dw - dl_obs_w) / 2.0, y_down + 4.0, dl_obs_w, max(18.0, dl_th)), "zone_title", "phys_downlink_label"))
        chip_w = min(104.0, (dw - 36.0) / max(len(shown_down), 1) - 10.0)
        chip_step = chip_w + 10.0
        cx0 = dx0 + (dw - (len(shown_down) * chip_step - 10.0)) / 2.0
        for i, d in enumerate(shown_down):
            cid = f"phys_down_{d.id}"
            node_ids[d.id] = cid
            crect = Rect(cx0 + i * chip_step, y_down + 50.0, chip_w, 24.0)
            add_vertex(
                root, cid, d.name,
                f"rounded=0;whiteSpace=wrap;html=1;fillColor=#EAF4FF;strokeColor=#00AEEF;strokeWidth=1;fontSize=9;fontColor=#005073;fontFamily={ff};",
                crect.x, crect.y, crect.w, crect.h,
            )
            node_rects[cid] = crect
            obstacles.append(Obstacle(crect, "node", cid))

    # 9. Build edge route specs & route cleanly through dedicated corridors
    edge_records: list[tuple[str, str, str, str, str]] = []
    route_specs: list[EdgeRouteSpec] = []
    anchor_map: dict[str, tuple[float, float, float, float]] = {}

    use_straight = (options.routing_mode or "straight").lower() != "orthogonal"
    # Register direct fw -> cloud edges
    for eid, src, dst, pl, ex, ey, nx, ny, lbl in direct_edges:
        edge_records.append((eid, src, dst, pl, lbl))
        anchor_map[eid] = (ex, ey, nx, ny)
        route_specs.append(EdgeRouteSpec(
            eid, src, dst, ex, ey, nx, ny,
            force_orthogonal=(not use_straight),
            allow_straight=use_straight,
        ))

    lane_left_mid = (left_box_x + left_box_w + lane_left_w / 2.0) if has_left_wing else 0.0
    lane_right_mid = (page_w - 30.0 - right_box_w - lane_right_w / 2.0) if has_right_wing else 0.0
    corridor_xs: list[float] = []
    if has_left_wing:
        corridor_xs.extend([lane_left_mid - 28.0, lane_left_mid - 14.0, lane_left_mid, lane_left_mid + 14.0, lane_left_mid + 28.0])
    if has_right_wing:
        corridor_xs.extend([lane_right_mid - 28.0, lane_right_mid - 14.0, lane_right_mid, lane_right_mid + 14.0, lane_right_mid + 28.0])
    corridor_ys: list[float] = [
        y_core + 92.0 + k * 16.0 for k in range(9)
    ]
    if border_fws:
        corridor_ys.append((y_cloud + 44.0 + y_fw) / 2.0)
        mid_fw_c = (y_fw + 54.0 + (y_router if has_router_row else y_core)) / 2.0
        corridor_ys.extend([mid_fw_c - 22.5, mid_fw_c - 7.5, mid_fw_c + 7.5, mid_fw_c + 22.5])
    if has_router_row:
        mid_r_c = (y_router + 68.0 + y_core) / 2.0
        corridor_ys.extend([mid_r_c - TRACK, mid_r_c, mid_r_c + TRACK])
    if servers_below_access:
        mid_ca = (y_core + 70.0 + y_lower) / 2.0
        corridor_ys.extend([mid_ca - TRACK, mid_ca, mid_ca + TRACK])
        mid_as = (y_lower + 70.0 + y_srv) / 2.0
        corridor_ys.extend([mid_as - TRACK, mid_as, mid_as + TRACK])
    elif servers:
        corridor_ys.extend([y_srv + srv_h + 50.0 + k * 16.0 for k in range(5)])
    if downlink_devs:
        mid_dl = (y_lower + 68.0 + y_down) / 2.0
        corridor_ys.extend([mid_dl - TRACK, mid_dl, mid_dl + TRACK])

    # Pre-count side slots per non-server device to spread anchors nicely
    slot_counter: dict[tuple[str, str], int] = defaultdict(int)
    prod_sw_id_set = {d.id for d in prod_sws}
    pending_cables: list[tuple[CableLink, DeviceNode, DeviceNode, str, str, str]] = []
    for cable in model.cables:
        da = dev_map.get(cable.a_device_id)
        db = dev_map.get(cable.b_device_id)
        if not da or not db:
            continue
        src = port_cell_lookup.get((cable.a_device_id, cable.a_interface)) or node_ids.get(cable.a_device_id)
        dst = port_cell_lookup.get((cable.b_device_id, cable.b_interface)) or node_ids.get(cable.b_device_id)
        if not src or not dst or src not in node_rects or dst not in node_rects:
            continue
        plane = infer_link_plane(cable, da, db)
        if (da.net_layer == "terminal" and db.net_layer == "terminal"):
            # Keep authentic wireless dashed link between AP and mobile/PDA!
            if plane != "wireless":
                plane = "wireless"
        elif da.net_layer == "terminal" or db.net_layer == "terminal":
            plane = "external_link"
            if da.net_layer == "terminal":
                src, dst = dst, src
                da, db = db, da
        used_planes.add(plane)
        pending_cables.append((cable, da, db, src, dst, plane))

    # Assign deterministic facing anchors
    side_edges: dict[tuple[str, str], list[tuple[float, str, bool]]] = defaultdict(list)
    forced_anc: dict[str, dict[str, float]] = {}
    other_sw_id_set_anc = {x.id for x in right_other_sws}
    srv_acc_outer_edges: dict[tuple[str, str], list[tuple[float, str, bool]]] = defaultdict(list)
    use_core_corners = bool(has_wings and len(core_list) == 2 and servers and ot_fws and not servers_below_access)
    core_left_id = core_list[0].id if use_core_corners else -1
    core_right_id = core_list[1].id if use_core_corners else -1
    # Pre-plan corner-port-zone anchors & corridor tracks for left/right core switches
    core_corner_routes: dict[str, tuple[float, float, float, float, list[tuple[float, float]]]] = {}
    if use_core_corners:
        c1_dev, c2_dev = core_list[0], core_list[1]
        c1_cid, c2_cid = node_ids[c1_dev.id], node_ids[c2_dev.id]
        c1_r, c2_r = node_rects[c1_cid], node_rects[c2_cid]
        sx0_plan = center_x - servers_total_w / 2.0
        # Classify downward/sideways cables for core1 and core2
        def _peer_info(cab: CableLink, my_id: int) -> tuple[DeviceNode, str, bool]:
            is_src_me = (cab.a_device_id == my_id)
            peer_d = dev_map[cab.b_device_id if is_src_me else cab.a_device_id]
            peer_cid = port_cell_lookup.get((peer_d.id, cab.b_interface if is_src_me else cab.a_interface)) or node_ids[peer_d.id]
            return peer_d, peer_cid, is_src_me

        c1_left_ot: list[tuple[float, str, DeviceNode, str, bool]] = []
        c1_left_bot: list[tuple[float, str, DeviceNode, str, bool]] = []
        c1_srv_ge: list[tuple[float, str, DeviceNode, str, bool]] = []
        c1_right_agg: list[tuple[float, str, DeviceNode, str, bool]] = []
        c2_left_cross: list[tuple[float, str, DeviceNode, str, bool]] = []
        c2_srv_ge: list[tuple[float, str, DeviceNode, str, bool]] = []
        c2_right_agg: list[tuple[float, str, DeviceNode, str, bool]] = []
        c2_right_srv_acc: list[tuple[float, str, DeviceNode, str, bool]] = []

        for cab, da, db, src, dst, pl in pending_cables:
            if pl == "stack":
                continue
            eid_c = f"phys_cable_{cab.id}"
            if core_left_id in (da.id, db.id):
                is_src_me = (da.id == core_left_id)
                peer_d = db if is_src_me else da
                peer_cid = dst if is_src_me else src
                if peer_d.net_layer in ("security_boundary", "core", "core_agg") and peer_d.icon_key != "ot_firewall":
                    continue
                pr_c = node_rects[peer_cid]
                if peer_d.icon_key == "ot_firewall":
                    c1_left_ot.append((pr_c.cx, eid_c, peer_d, peer_cid, is_src_me))
                elif peer_d.net_layer == "security_ops":
                    c1_left_bot.append((pr_c.cy, eid_c, peer_d, peer_cid, is_src_me))
                elif peer_d.id in prod_sw_id_set:
                    c1_left_bot.append((10000.0 + pr_c.cx, eid_c, peer_d, peer_cid, is_src_me))
                elif peer_d.id in srv_id_set:
                    c1_srv_ge.append((pr_c.cx, eid_c, peer_d, peer_cid, is_src_me))
                elif peer_d.net_layer == "aggregation":
                    c1_right_agg.append((pr_c.cy, eid_c, peer_d, peer_cid, is_src_me))
            elif core_right_id in (da.id, db.id):
                is_src_me = (da.id == core_right_id)
                peer_d = db if is_src_me else da
                peer_cid = dst if is_src_me else src
                if peer_d.net_layer in ("security_boundary", "core", "core_agg") and peer_d.icon_key != "ot_firewall":
                    continue
                pr_c = node_rects[peer_cid]
                if peer_d.icon_key == "ot_firewall" or peer_d.net_layer == "security_ops":
                    c2_left_cross.append((pr_c.cy, eid_c, peer_d, peer_cid, is_src_me))
                elif peer_d.id in srv_id_set:
                    c2_srv_ge.append((pr_c.cx, eid_c, peer_d, peer_cid, is_src_me))
                elif peer_d.net_layer == "aggregation":
                    c2_right_agg.append((pr_c.cy, eid_c, peer_d, peer_cid, is_src_me))
                elif peer_d.id in prod_sw_id_set:
                    c2_right_srv_acc.append((pr_c.cx, eid_c, peer_d, peer_cid, is_src_me))

        def _spread_vals(n: int, lo: float, hi: float) -> list[float]:
            if n <= 0:
                return []
            if n == 1:
                return [round((lo + hi) / 2.0, 4)]
            return [round(lo + i * (hi - lo) / (n - 1), 4) for i in range(n)]

        def _reg_corner(eid_c: str, is_src_me: bool, cx_f: float, cy_f: float, px_f: float, py_f: float, pts_from_core: list[tuple[float, float]]) -> None:
            if is_src_me:
                core_corner_routes[eid_c] = (cx_f, cy_f, px_f, py_f, pts_from_core)
            else:
                core_corner_routes[eid_c] = (px_f, py_f, cx_f, cy_f, list(reversed(pts_from_core)))

        if servers_in_right_wing:
            # 3-column layout: left wing exits pure left lower edge + bottom-left; right wing exits pure right lower edge + bottom-right;
            # core1->agg1 and core2->agg2 drop straight down into the centered horizontal agg pair.
            c1_left_ot.sort(key=lambda t: t[0])
            c1_side_left: list[tuple[float, str, DeviceNode, str, bool]] = []
            c1_bot_ops: list[tuple[float, str, DeviceNode, str, bool]] = []
            c1_right_srv_acc: list[tuple[float, str, DeviceNode, str, bool]] = []
            c1_left_bot_clean: list[tuple[float, str, DeviceNode, str, bool]] = []
            for tup in c1_left_bot:
                if tup[2].id in prod_sw_id_set:
                    c1_right_srv_acc.append(tup)
                else:
                    c1_left_bot_clean.append(tup)
            c1_left_bot_clean.sort(key=lambda t: t[0])
            if c1_left_ot:
                c1_side_left.append(c1_left_ot[0])
                for extra_ot in c1_left_ot[1:]:
                    c1_left_bot_clean.insert(0, extra_ot)
            if c1_left_bot_clean:
                c1_side_left.append(c1_left_bot_clean[0])
                c1_bot_ops = c1_left_bot_clean[1:]

            # Pure left vertical edge lower section (0.80, 0.95) -> >= 8.5px below 2-line centered IP label on 80x80 core
            ops_drop_idx = 0
            for idx_sl, (_k, eid_c, pd, pcid, is_src_me) in enumerate(c1_side_left):
                pr_c = node_rects[pcid]
                ey_sl = 0.80 if idx_sl == 0 else 0.95
                y_sl = c1_r.y + c1_r.h * ey_sl
                if pd.icon_key == "ot_firewall":
                    _reg_corner(eid_c, is_src_me, 0.0, ey_sl, 0.5, 0.0, [(pr_c.cx, y_sl)])
                else:
                    bx = left_box_x + left_box_w + 46.0 + ops_drop_idx * 18.0
                    ops_drop_idx += 1
                    _reg_corner(eid_c, is_src_me, 0.0, ey_sl, 1.0, 0.42, [(bx, y_sl), (bx, pr_c.y + pr_c.h * 0.42)])

            # Remaining left-wing secops exit bottom-left corner (0.06, 0.22)
            for idx_lb, ((_k, eid_c, pd, pcid, is_src_me), ex_f) in enumerate(zip(c1_bot_ops, _spread_vals(len(c1_bot_ops), 0.06, 0.22))):
                pr_c = node_rects[pcid]
                ax = c1_r.x + c1_r.w * ex_f
                bus_y = y_core + 112.0 + idx_lb * 16.0
                if pd.net_layer == "security_ops":
                    bx = left_box_x + left_box_w + 46.0 + ops_drop_idx * 18.0
                    ops_drop_idx += 1
                    _reg_corner(eid_c, is_src_me, ex_f, 1.0, 1.0, 0.42, [(ax, bus_y), (bx, bus_y), (bx, pr_c.y + pr_c.h * 0.42)])
                else:
                    _reg_corner(eid_c, is_src_me, ex_f, 1.0, 0.5, 0.0, [(ax, bus_y), (pr_c.cx, bus_y)])

            # Straight vertical drop: core1 (0.40, 1.0) -> agg1 (0.5, 0.0)
            c1_right_agg.sort(key=lambda t: t[0])
            for idx_a, (_k, eid_c, _pd, pcid, is_src_me) in enumerate(c1_right_agg):
                pr_c = node_rects[pcid]
                ex_f = 0.40 if len(c1_right_agg) == 1 else _spread_vals(len(c1_right_agg), 0.34, 0.46)[idx_a]
                ax = c1_r.x + c1_r.w * ex_f
                if abs(ax - pr_c.cx) < 2.0:
                    _reg_corner(eid_c, is_src_me, ex_f, 1.0, 0.5, 0.0, [])
                else:
                    by_a = y_core + 190.0 + idx_a * 14.0
                    _reg_corner(eid_c, is_src_me, ex_f, 1.0, 0.5, 0.0, [(ax, by_a), (pr_c.cx, by_a)])

            # Right-bound blue uplink core1 -> srv_acc1 [主]: drops in corridor left of leftmost server, enters srv_acc1 pure LEFT lower edge (0.0, 0.86)
            c1_right_srv_acc.sort(key=lambda t: t[0])
            for idx_s, (_k, eid_c, _pd, pcid, is_src_me) in enumerate(c1_right_srv_acc):
                pr_c = node_rects[pcid]
                ex_f = 0.56 if len(c1_right_srv_acc) == 1 else _spread_vals(len(c1_right_srv_acc), 0.52, 0.60)[idx_s]
                ax = c1_r.x + c1_r.w * ex_f
                bus_y = y_core + 176.0 + idx_s * 16.0
                bx = srv_x0 - 36.0 - idx_s * 14.0
                entry_y_f = 0.86
                _reg_corner(eid_c, is_src_me, ex_f, 1.0, 0.0, entry_y_f, [(ax, bus_y), (bx, bus_y), (bx, pr_c.y + pr_c.h * entry_y_f)])

            # Right-bound green GE lines from core1 (0.69..0.95) -> server GE1 ports (highest track goes furthest right -> 0 self-crossings!)
            c1_srv_ge.sort(key=lambda t: t[0])
            c1_ge_xs = _spread_vals(len(c1_srv_ge), 0.69, 0.95)
            n_c1_ge = len(c1_srv_ge)
            for idx_g, ((_k, eid_c, _pd, pcid, is_src_me), ex_f) in enumerate(zip(c1_srv_ge, c1_ge_xs)):
                pr_c = node_rects[pcid]
                ax = c1_r.x + c1_r.w * ex_f
                bus_y = y_core + 128.0 + (n_c1_ge - 1 - idx_g) * 16.0
                _reg_corner(eid_c, is_src_me, ex_f, 1.0, 0.5, 0.0, [(ax, bus_y), (pr_c.cx, bus_y)])

            # Cross-core backup link core2 -> OT FW2 [备]: bottom-left (0.10, 1.0), high track above right-bound core1 GE lines
            c2_left_cross.sort(key=lambda t: t[0])
            for idx_lc, (_k, eid_c, pd, pcid, is_src_me) in enumerate(c2_left_cross):
                pr_c = node_rects[pcid]
                ex_f = 0.10 if len(c2_left_cross) == 1 else _spread_vals(len(c2_left_cross), 0.08, 0.20)[idx_lc]
                ax = c2_r.x + c2_r.w * ex_f
                bus_y = y_core + 96.0 + idx_lc * 14.0
                if pd.icon_key == "ot_firewall":
                    _reg_corner(eid_c, is_src_me, ex_f, 1.0, 0.5, 0.0, [(ax, bus_y), (pr_c.cx, bus_y)])
                else:
                    bx = left_box_x + left_box_w + 46.0 + (ops_drop_idx + idx_lc) * 18.0
                    _reg_corner(eid_c, is_src_me, ex_f, 1.0, 1.0, 0.42, [(ax, bus_y), (bx, bus_y), (bx, pr_c.y + pr_c.h * 0.42)])

            # Straight vertical drop: core2 (0.60, 1.0) -> agg2 (0.5, 0.0)
            c2_right_agg.sort(key=lambda t: t[0])
            for idx_ra, (_k, eid_c, _pd, pcid, is_src_me) in enumerate(c2_right_agg):
                pr_c = node_rects[pcid]
                ex_f = 0.60 if len(c2_right_agg) == 1 else _spread_vals(len(c2_right_agg), 0.54, 0.66)[idx_ra]
                ax = c2_r.x + c2_r.w * ex_f
                if abs(ax - pr_c.cx) < 2.0:
                    _reg_corner(eid_c, is_src_me, ex_f, 1.0, 0.5, 0.0, [])
                else:
                    by_a = y_core + 190.0 + idx_ra * 14.0
                    _reg_corner(eid_c, is_src_me, ex_f, 1.0, 0.5, 0.0, [(ax, by_a), (pr_c.cx, by_a)])

            # Right-bound blue uplink core2 -> srv_acc2 [备]: pure right lower edge (1.0, 0.80), south outside rightmost server, enters srv_acc2 pure RIGHT lower edge (1.0, 0.86)
            c2_right_srv_acc.sort(key=lambda t: t[0])
            for idx_s, (_k, eid_c, _pd, pcid, is_src_me) in enumerate(c2_right_srv_acc):
                pr_c = node_rects[pcid]
                ey_s = 0.80 if len(c2_right_srv_acc) == 1 else _spread_vals(len(c2_right_srv_acc), 0.78, 0.86)[idx_s]
                y_s = c2_r.y + c2_r.h * ey_s
                bx = srv_x0 + servers_total_w + 32.0 + idx_s * 16.0
                entry_y_f = 0.86
                _reg_corner(eid_c, is_src_me, 1.0, ey_s, 1.0, entry_y_f, [(bx, y_s), (bx, pr_c.y + pr_c.h * entry_y_f)])

            # Right-bound green GE lines from core2: rightmost server exits pure right lower edge (1.0, 0.95); others exit bottom-right (0.76, 0.92)
            c2_srv_ge.sort(key=lambda t: t[0])
            n_c2_ge = len(c2_srv_ge)
            if n_c2_ge >= 1:
                _k, eid_c, _pd, pcid, is_src_me = c2_srv_ge[-1]
                pr_c = node_rects[pcid]
                y_g_top = c2_r.y + c2_r.h * 0.95
                _reg_corner(eid_c, is_src_me, 1.0, 0.95, 0.5, 0.0, [(pr_c.cx, y_g_top)])
            c2_bot_ge = c2_srv_ge[:-1]
            c2_bot_xs = _spread_vals(len(c2_bot_ge), 0.76, 0.92)
            n_c2_bot = len(c2_bot_ge)
            for idx_g, ((_k, eid_c, _pd, pcid, is_src_me), ex_f) in enumerate(zip(c2_bot_ge, c2_bot_xs)):
                pr_c = node_rects[pcid]
                ax = c2_r.x + c2_r.w * ex_f
                bus_y = y_core + 96.0 + (n_c2_bot - 1 - idx_g) * 16.0
                _reg_corner(eid_c, is_src_me, ex_f, 1.0, 0.5, 0.0, [(ax, bus_y), (pr_c.cx, bus_y)])
        else:
            # Left core: top-most OT FW link exits left vertical edge lower corner (0.0, 0.88) -> 11px below 2-line centered label!
            c1_left_ot.sort(key=lambda t: t[0])
            for idx_ot, (_k, eid_c, _pd, pcid, is_src_me) in enumerate(c1_left_ot):
                pr_c = node_rects[pcid]
                if idx_ot == 0:
                    ey_ot = 0.88
                    y_ot_line = c1_r.y + c1_r.h * ey_ot
                    _reg_corner(eid_c, is_src_me, 0.0, ey_ot, 0.5, 0.0, [(pr_c.cx, y_ot_line)])
                else:
                    c1_left_bot.insert(0, (pr_c.cy - 1000.0, eid_c, _pd, pcid, is_src_me))

            # Left core bottom-left nested L-bends (0.09..0.45): highest track uses leftmost exitX -> ZERO self-crossings!
            c1_left_bot.sort(key=lambda t: t[0])
            c1_bot_slots = _spread_vals(len(c1_left_bot), 0.09, 0.45)
            ops_drop_idx = 0
            for idx_lb, ((_k, eid_c, pd, pcid, is_src_me), ex_f) in enumerate(zip(c1_left_bot, c1_bot_slots)):
                pr_c = node_rects[pcid]
                ax = c1_r.x + c1_r.w * ex_f
                bus_y = y_core + 128.0 + idx_lb * 20.0
                if pd.net_layer == "security_ops":
                    bx = left_box_x + left_box_w + 46.0 + ops_drop_idx * 18.0
                    ops_drop_idx += 1
                    _reg_corner(eid_c, is_src_me, ex_f, 1.0, 1.0, 0.42, [(ax, bus_y), (bx, bus_y), (bx, pr_c.y + pr_c.h * 0.42)])
                elif pd.id in prod_sw_id_set:
                    # Route down outer LEFT corridor of servers (x <= sx0 - 28), then below XGE badges into prod_sw top!
                    bx = sx0_plan - 34.0
                    bot_bus_y = y_srv + srv_h + 66.0
                    entry_x_f = 0.08
                    px_in = pr_c.x + pr_c.w * entry_x_f
                    _reg_corner(eid_c, is_src_me, ex_f, 1.0, entry_x_f, 0.0, [(ax, bus_y), (bx, bus_y), (bx, bot_bus_y), (px_in, bot_bus_y)])
                else:
                    _reg_corner(eid_c, is_src_me, ex_f, 1.0, 0.5, 0.0, [(ax, bus_y), (pr_c.cx, bus_y)])

            # Left core green GE server lines: bottom-right half (0.56..0.80)
            c1_srv_ge.sort(key=lambda t: t[0])
            c1_ge_hi = 0.80 if c1_right_agg else 0.88
            for (_k, eid_c, _pd, _pcid, is_src_me), ex_f in zip(c1_srv_ge, _spread_vals(len(c1_srv_ge), 0.56, c1_ge_hi)):
                if is_src_me:
                    forced_anc.setdefault(eid_c, {}).update({"exitX": ex_f, "exitY": 1.0})
                else:
                    forced_anc.setdefault(eid_c, {}).update({"entryX": ex_f, "entryY": 1.0})

            # Left core -> agg1 [主]: innermost (0.90, 1.0), high horizontal track rightward to right wing!
            c1_right_agg.sort(key=lambda t: t[0])
            for idx_a, (_k, eid_c, _pd, pcid, is_src_me) in enumerate(c1_right_agg):
                pr_c = node_rects[pcid]
                ex_f = 0.90 if len(c1_right_agg) == 1 else _spread_vals(len(c1_right_agg), 0.85, 0.92)[idx_a]
                ax = c1_r.x + c1_r.w * ex_f
                bus_y = y_core + 92.0 + idx_a * 16.0
                bx = lane_right_mid + 20.0 + idx_a * 16.0
                agg_ny = round(max(0.16, min(0.42, 0.24 + idx_a * 0.08)), 4)
                _reg_corner(eid_c, is_src_me, ex_f, 1.0, 0.0, agg_ny, [(ax, bus_y), (bx, bus_y), (bx, pr_c.y + pr_c.h * agg_ny)])

            # Right core -> OT FW2 [备] (and any cross-core secops): innermost left (0.10, 1.0), high track leftward!
            c2_left_cross.sort(key=lambda t: t[0])
            for idx_lc, (_k, eid_c, pd, pcid, is_src_me) in enumerate(c2_left_cross):
                pr_c = node_rects[pcid]
                ex_f = 0.10 if len(c2_left_cross) == 1 else _spread_vals(len(c2_left_cross), 0.08, 0.20)[idx_lc]
                ax = c2_r.x + c2_r.w * ex_f
                bus_y = y_core + 109.0 + idx_lc * 16.0
                if pd.icon_key == "ot_firewall":
                    _reg_corner(eid_c, is_src_me, ex_f, 1.0, 0.5, 0.0, [(ax, bus_y), (pr_c.cx, bus_y)])
                else:
                    bx = left_box_x + left_box_w + 46.0 + (ops_drop_idx + idx_lc) * 18.0
                    _reg_corner(eid_c, is_src_me, ex_f, 1.0, 1.0, 0.42, [(ax, bus_y), (bx, bus_y), (bx, pr_c.y + pr_c.h * 0.42)])

            # Right core green GE server lines: bottom middle (0.24..0.68)
            c2_srv_ge.sort(key=lambda t: t[0])
            for (_k, eid_c, _pd, _pcid, is_src_me), ex_f in zip(c2_srv_ge, _spread_vals(len(c2_srv_ge), 0.24, 0.68)):
                if is_src_me:
                    forced_anc.setdefault(eid_c, {}).update({"exitX": ex_f, "exitY": 1.0})
                else:
                    forced_anc.setdefault(eid_c, {}).update({"entryX": ex_f, "entryY": 1.0})

            # Right core -> srv_acc2: bottom-right (0.86, 1.0), south along server RIGHT outer corridor (x >= sx0 + servers_total_w + 30)!
            c2_right_srv_acc.sort(key=lambda t: t[0])
            for idx_s, (_k, eid_c, _pd, pcid, is_src_me) in enumerate(c2_right_srv_acc):
                pr_c = node_rects[pcid]
                ex_f = 0.86 if len(c2_right_srv_acc) == 1 else _spread_vals(len(c2_right_srv_acc), 0.80, 0.90)[idx_s]
                ax = c2_r.x + c2_r.w * ex_f
                top_bus_y = y_core + 124.0 + idx_s * 16.0
                bx = sx0_plan + servers_total_w + 32.0 + idx_s * 16.0
                bot_bus_y = y_srv + srv_h + 84.0 + idx_s * 16.0
                entry_x_f = 0.92
                px_in = pr_c.x + pr_c.w * entry_x_f
                _reg_corner(eid_c, is_src_me, ex_f, 1.0, entry_x_f, 0.0, [(ax, top_bus_y), (bx, top_bus_y), (bx, bot_bus_y), (px_in, bot_bus_y)])

            # Right core -> agg2 [备]: right vertical edge lower corner (1.0, 0.88) straight horizontal right!
            c2_right_agg.sort(key=lambda t: t[0])
            for idx_ra, (_k, eid_c, _pd, pcid, is_src_me) in enumerate(c2_right_agg):
                pr_c = node_rects[pcid]
                ey_ra = 0.88
                y_ra_line = c2_r.y + c2_r.h * ey_ra
                bx = lane_right_mid + 38.0 + idx_ra * 16.0
                agg_ny = round(max(0.16, min(0.46, 0.28 + idx_ra * 0.10)), 4)
                _reg_corner(eid_c, is_src_me, 1.0, ey_ra, 0.0, agg_ny, [(bx, y_ra_line), (bx, pr_c.y + pr_c.h * agg_ny)])

    # In servers_in_right_wing mode, pre-assign clean top-edge anchors on Mgmt access switches
    # so agg downlinks and right-wing red BMC cables never cross each other.
    mgmt_bus_routes: dict[str, tuple[float, float, float, float, list[tuple[float, float]]]] = {}
    mgmt_agg_shift_sws: set[str] = set()
    if servers_in_right_wing:
        mgmt_cables: list[tuple[float, str, str, str, bool]] = []
        for cab, _da, _db, src, dst, pl in pending_cables:
            if pl != "bmc":
                continue
            srv_is_src = src.startswith("srv_")
            srv_cid = src if srv_is_src else dst
            sw_cid = dst if srv_is_src else src
            mgmt_cables.append((node_rects[srv_cid].cx, f"phys_cable_{cab.id}", srv_cid, sw_cid, srv_is_src))
            mgmt_agg_shift_sws.add(sw_cid)
        # Sort left-to-right by server X; highest track serves leftmost server -> zero self-crossings
        mgmt_cables.sort(key=lambda t: (t[0], t[1]))
        sw_bmc_groups: dict[str, list[tuple[float, str]]] = defaultdict(list)
        for sx_m, eid_m, _srv_cid, sw_cid, _srv_is_src in mgmt_cables:
            sw_bmc_groups[sw_cid].append((sx_m, eid_m))
        sw_bmc_entry_x: dict[str, float] = {}
        for _sw_cid, grp in sw_bmc_groups.items():
            grp.sort(key=lambda t: t[0])
            if len(grp) == 1:
                sw_bmc_entry_x[grp[0][1]] = 0.76
            else:
                for k, (_sx, eid_m) in enumerate(grp):
                    sw_bmc_entry_x[eid_m] = round(0.62 + k * (0.26 / (len(grp) - 1)), 4)
        for idx_m, (_sx, eid_m, srv_cid, sw_cid, srv_is_src) in enumerate(mgmt_cables):
            sr_r, sw_r = node_rects[srv_cid], node_rects[sw_cid]
            bus_y = y_srv + srv_h + 38.0 + idx_m * 16.0
            nx_m = sw_bmc_entry_x[eid_m]
            sw_in_x = sw_r.x + sw_r.w * nx_m
            pts_from_srv = [(sr_r.cx, bus_y), (sw_in_x, bus_y)]
            if srv_is_src:
                mgmt_bus_routes[eid_m] = (0.5, 1.0, nx_m, 0.0, pts_from_srv)
            else:
                mgmt_bus_routes[eid_m] = (nx_m, 0.0, 0.5, 1.0, list(reversed(pts_from_srv)))

    for cable, da, db, src, dst, plane in pending_cables:
        eid = f"phys_cable_{cable.id}"
        sr, dr = node_rects[src], node_rects[dst]
        if src.startswith("srv_"):
            side = port_side_lookup.get((cable.a_device_id, cable.a_interface), "top")
            forced_anc.setdefault(eid, {})["exitX"] = 0.5
            forced_anc[eid]["exitY"] = 0.0 if side == "top" else 1.0
        if dst.startswith("srv_"):
            side = port_side_lookup.get((cable.b_device_id, cable.b_interface), "top")
            forced_anc.setdefault(eid, {})["entryX"] = 0.5
            forced_anc[eid]["entryY"] = 0.0 if side == "top" else 1.0

        if eid in core_corner_routes:
            cex, cey, cnx, cny, _cpts = core_corner_routes[eid]
            forced_anc.setdefault(eid, {}).update({"exitX": cex, "exitY": cey, "entryX": cnx, "entryY": cny})
            continue
        if eid in mgmt_bus_routes:
            mex, mey, mnx, mny, _mpts = mgmt_bus_routes[eid]
            forced_anc.setdefault(eid, {}).update({"exitX": mex, "exitY": mey, "entryX": mnx, "entryY": mny})
            continue

        if not src.startswith("srv_"):
            if use_core_corners and da.id in (core_left_id, core_right_id) and db.id in srv_id_set:
                pass
            elif plane == "stack" and abs(sr.cy - dr.cy) < 40:
                mid_y = (sr.cy + dr.cy) / 2.0
                forced_anc.setdefault(eid, {}).update({"exitX": 1.0 if dr.cx >= sr.cx else 0.0, "exitY": max(0.1, min(0.9, (mid_y - sr.y) / sr.h))})
            elif plane == "stack" and abs(sr.cx - dr.cx) < 40:
                forced_anc.setdefault(eid, {}).update({"exitX": 0.5, "exitY": 1.0 if dr.cy >= sr.cy else 0.0})
            elif da.net_layer == "security_ops":
                forced_anc.setdefault(eid, {}).update({"exitX": 1.0, "exitY": 0.42})
            elif da.net_layer in ("core", "core_agg") and db.net_layer in ("security_ops", "aggregation"):
                side_edges[(src, "bottom")].append((dr.cx, eid, True))
            elif da.net_layer == "aggregation" and db.net_layer == "access":
                if servers_in_right_wing:
                    side_edges[(src, "bottom")].append((dr.cx, eid, True))
                else:
                    is_top_agg_src = (len(agg_sws) >= 2 and da.id == agg_sws[0].id)
                    if db.id in other_sw_id_set_anc and not (has_right_wing and is_top_agg_src):
                        side_edges[(src, "bottom")].append((dr.cx, eid, True))
                    else:
                        side_edges[(src, "left")].append((dr.cy, eid, True))
            elif da.net_layer == "aggregation" and db.net_layer in ("core", "core_agg"):
                side_edges[(src, "left")].append((dr.cy, eid, True))
            elif da.net_layer == "terminal" or db.net_layer == "terminal":
                side_edges[(src, "bottom")].append((dr.cx, eid, True))
            elif (not has_wings) and (not servers_below_access) and da.net_layer == "access" and dst.startswith("srv_"):
                es = "bottom" if dr.cy >= sr.cy else "top"
                srv_acc_outer_edges[(src, es)].append((dr.cx, eid, True))
            else:
                es = "bottom" if dr.cy >= sr.cy else "top"
                side_edges[(src, es)].append((dr.cx, eid, True))

        if not dst.startswith("srv_"):
            if use_core_corners and db.id in (core_left_id, core_right_id) and da.id in srv_id_set:
                pass
            elif plane == "stack" and abs(sr.cy - dr.cy) < 40:
                mid_y = (sr.cy + dr.cy) / 2.0
                forced_anc.setdefault(eid, {}).update({"entryX": 0.0 if dr.cx >= sr.cx else 1.0, "entryY": max(0.1, min(0.9, (mid_y - dr.y) / dr.h))})
            elif plane == "stack" and abs(sr.cx - dr.cx) < 40:
                forced_anc.setdefault(eid, {}).update({"entryX": 0.5, "entryY": 0.0 if dr.cy >= sr.cy else 1.0})
            elif db.net_layer == "security_ops":
                forced_anc.setdefault(eid, {}).update({"entryX": 1.0, "entryY": 0.42})
            elif db.net_layer == "aggregation" and da.net_layer == "access":
                if servers_in_right_wing:
                    side_edges[(dst, "bottom")].append((sr.cx, eid, False))
                else:
                    is_top_agg_dst = (len(agg_sws) >= 2 and db.id == agg_sws[0].id)
                    if da.id in other_sw_id_set_anc and not (has_right_wing and is_top_agg_dst):
                        side_edges[(dst, "bottom")].append((sr.cx, eid, False))
                    else:
                        side_edges[(dst, "left")].append((sr.cy, eid, False))
            elif db.net_layer == "aggregation" and da.net_layer in ("core", "core_agg"):
                side_edges[(dst, "left")].append((sr.cy, eid, False))
            elif db.net_layer == "terminal":
                forced_anc.setdefault(eid, {}).update({"entryX": 0.5, "entryY": 0.0})
            elif (not has_wings) and (not servers_below_access) and db.net_layer == "access" and src.startswith("srv_"):
                en = "top" if dr.cy >= sr.cy else "bottom"
                srv_acc_outer_edges[(dst, en)].append((sr.cx, eid, False))
            else:
                en = "top" if dr.cy >= sr.cy else "bottom"
                side_edges[(dst, en)].append((sr.cx, eid, False))

    def _slots(n: int) -> list[float]:
        if n <= 1:
            return [0.5]
        if n == 2:
            return [0.24, 0.76]
        step = 0.74 / (n - 1)
        return [round(0.13 + i * step, 4) for i in range(n)]

    for (_nid, side), items in side_edges.items():
        items_s = sorted(items, key=lambda t: (t[0], t[1]))
        for (_, eid, is_src), pos in zip(items_s, _slots(len(items_s))):
            d = forced_anc.setdefault(eid, {})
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

    # Keep server links on outer edge anchors when not has_wings so core<->access vertical trunks align straight!
    for (nid, side), items in srv_acc_outer_edges.items():
        nr = node_rects[nid]
        items_s = sorted(items, key=lambda t: (t[0], t[1]))
        left_items = [it for it in items_s if it[0] < nr.cx]
        right_items = [it for it in items_s if it[0] >= nr.cx]
        fy = 0.0 if side == "top" else 1.0
        for k, (_, eid, is_src) in enumerate(left_items):
            fx = round(0.05 + k * 0.08, 4) if len(left_items) > 1 else 0.05
            d = forced_anc.setdefault(eid, {})
            if is_src:
                d["exitX"], d["exitY"] = fx, fy
            else:
                d["entryX"], d["entryY"] = fx, fy
        for k, (_, eid, is_src) in enumerate(right_items):
            fx = round(0.95 - (len(right_items) - 1 - k) * 0.08, 4) if len(right_items) > 1 else 0.95
            d = forced_anc.setdefault(eid, {})
            if is_src:
                d["exitX"], d["exitY"] = fx, fy
            else:
                d["entryX"], d["entryY"] = fx, fy

    if mgmt_agg_shift_sws:
        for cab2, da2, db2, s2, d2, _p2 in pending_cables:
            eid2 = f"phys_cable_{cab2.id}"
            if da2.net_layer == "aggregation" and d2 in mgmt_agg_shift_sws:
                forced_anc.setdefault(eid2, {})["entryX"] = 0.32
            elif db2.net_layer == "aggregation" and s2 in mgmt_agg_shift_sws:
                forced_anc.setdefault(eid2, {})["exitX"] = 0.32

    for cable, da, db, src, dst, plane in pending_cables:
        eid = f"phys_cable_{cable.id}"
        d_anc = forced_anc.get(eid, {})
        ex = d_anc.get("exitX", 0.5)
        ey = d_anc.get("exitY", 1.0)
        nx = d_anc.get("entryX", 0.5)
        ny = d_anc.get("entryY", 0.0)
        anchor_map[eid] = (ex, ey, nx, ny)

        is_wing_link = (
            da.net_layer in ("security_ops", "aggregation")
            or db.net_layer in ("security_ops", "aggregation")
            or da.icon_key == "ot_firewall"
            or db.icon_key == "ot_firewall"
        )
        lbl = ""
        if plane != "stack":
            is_srv_edge = src.startswith("srv_") or dst.startswith("srv_")
            lbl = format_edge_label(
                cable, options,
                include_ports=options.show_ports,
                include_bandwidth=(options.show_bandwidth and not is_srv_edge),
            )
        # Ignore own server body for server port edges (already mapped by owner_id)
        ignore_owners: tuple[str, ...] = ()
        ig: list[str] = []
        if src.startswith("srv_"):
            ig.append(src.split("_top_" if "_top_" in src else "_bottom_")[0] + "_body")
        if dst.startswith("srv_"):
            ig.append(dst.split("_top_" if "_top_" in dst else "_bottom_")[0] + "_body")
        if ig:
            ignore_owners = tuple(ig)
        is_srv_edge = src.startswith("srv_") or dst.startswith("srv_")
        is_chip_wireless = (plane == "wireless" and da.net_layer == "terminal" and db.net_layer == "terminal")
        # In straight mode: server fan-out, fw<->core, core<->router, access<->downlink are direct;
        # cross-wing buses stay clean orthogonal corridors. In orthogonal mode: all non-srv edges are 90-deg.
        force_ortho = (not is_srv_edge) and (not use_straight)
        fixed_pts = None
        lock_fixed = False
        other_sw_id_set = {d.id for d in right_other_sws}
        ot_down_id_set = left_other_id_set if left_other_sws else prod_sw_id_set
        if eid in core_corner_routes:
            cex, cey, cnx, cny, fixed_pts = core_corner_routes[eid]
            anchor_map[eid] = (cex, cey, cnx, cny)
            force_ortho = True
            lock_fixed = True
        elif eid in mgmt_bus_routes:
            mex, mey, mnx, mny, fixed_pts = mgmt_bus_routes[eid]
            anchor_map[eid] = (mex, mey, mnx, mny)
            force_ortho = True
            lock_fixed = True
        elif servers_in_right_wing and (not use_straight) and border_fws and (
            (da.net_layer == "security_boundary" and da.icon_key != "ot_firewall" and db.id in (core_left_id, core_right_id))
            or (db.net_layer == "security_boundary" and db.icon_key != "ot_firewall" and da.id in (core_left_id, core_right_id))
        ):
            # Clean symmetric 3-track orthogonal bus between border FW1/2 and core1/2
            sr_fc, dr_fc = node_rects[src], node_rects[dst]
            sx_fc = sr_fc.x + sr_fc.w * ex
            dx_fc = dr_fc.x + dr_fc.w * nx
            is_outer_fc = (sr_fc.cx < center_x and dr_fc.cx < center_x) or (sr_fc.cx > center_x and dr_fc.cx > center_x)
            if is_outer_fc:
                bus_y = y_fw + 54.0 + 42.0
            elif sr_fc.cx < dr_fc.cx:
                bus_y = y_fw + 54.0 + 62.0
            else:
                bus_y = y_fw + 54.0 + 82.0
            fixed_pts = [(sx_fc, bus_y), (dx_fc, bus_y)]
            anchor_map[eid] = (ex, ey, nx, ny)
            force_ortho = True
            lock_fixed = True
        elif plane == "stack" and (abs(node_rects[src].cx - node_rects[dst].cx) < 40 or abs(node_rects[src].cy - node_rects[dst].cy) < 40):
            fixed_pts = []
            lock_fixed = True
        elif is_chip_wireless:
            sr_w, dr_w = node_rects[src], node_rects[dst]
            drop_y = max(sr_w.bottom, dr_w.bottom) + 16.0
            ex, ey, nx, ny = 0.5, 1.0, 0.5, 1.0
            anchor_map[eid] = (ex, ey, nx, ny)
            fixed_pts = [(sr_w.cx, drop_y), (dr_w.cx, drop_y)]
            force_ortho = True
            lock_fixed = True
        elif (not has_wings) and (
            (da.net_layer in ("core", "core_agg") and db.net_layer == "access")
            or (db.net_layer in ("core", "core_agg") and da.net_layer == "access")
        ):
            if not use_straight:
                sr_ca, dr_ca = node_rects[src], node_rects[dst]
                sx_a = sr_ca.x + sr_ca.w * ex
                dx_a = dr_ca.x + dr_ca.w * nx
                if abs(sx_a - dx_a) < 1.5:
                    fixed_pts = []
                else:
                    # Keep outer straight trunks dead-aligned at [0.24, 0.76], and offset inner cross-legs
                    # cleanly (0.60->0.20 and 0.40->0.80) so vertical drops never overlap collinearly!
                    if sr_ca.cx < dr_ca.cx:
                        ex, nx = 0.60, 0.20
                        mid_y = y_core + 100.0
                    else:
                        ex, nx = 0.40, 0.80
                        mid_y = y_core + 118.0
                    anchor_map[eid] = (ex, ey, nx, ny)
                    sx_a = sr_ca.x + sr_ca.w * ex
                    dx_a = dr_ca.x + dr_ca.w * nx
                    fixed_pts = [(sx_a, mid_y), (dx_a, mid_y)]
                force_ortho = True
                lock_fixed = True
        elif (da.net_layer in ("core", "core_agg") and db.net_layer == "aggregation") or (db.net_layer in ("core", "core_agg") and da.net_layer == "aggregation"):
            # Route core -> agg cleanly right-ward reusing the unified side_edges bottom anchor (zero overlap!)
            sr_c, dr_c = node_rects[src], node_rects[dst]
            agg_is_dst = (db.net_layer == "aggregation")
            core_r = sr_c if agg_is_dst else dr_c
            agg_r = dr_c if agg_is_dst else sr_c
            slot_j = slot_counter[("agg_bus", "y")]
            slot_counter[("agg_bus", "y")] += 1
            bus_y = y_core + 94.0 + slot_j * 16.0
            # Keep vertical drop >= 24px clear of phys_agg_box.left
            bus_x = lane_right_mid + 12.0 + slot_j * 16.0
            agg_ny = round(max(0.16, min(0.42, 0.24 + slot_j * 0.08)), 4)
            if agg_is_dst:
                nx, ny = 0.0, agg_ny
                start_x = core_r.x + core_r.w * ex
                fixed_pts = [(start_x, bus_y), (bus_x, bus_y), (bus_x, agg_r.y + agg_r.h * ny)]
            else:
                ex, ey = 0.0, agg_ny
                end_x = core_r.x + core_r.w * nx
                fixed_pts = [(bus_x, agg_r.y + agg_r.h * ey), (bus_x, bus_y), (end_x, bus_y)]
            anchor_map[eid] = (ex, ey, nx, ny)
            force_ortho = True
            lock_fixed = True
        elif has_left_wing and ot_fws and (
            (da.net_layer in ("core", "core_agg") and db.icon_key == "ot_firewall")
            or (db.net_layer in ("core", "core_agg") and da.icon_key == "ot_firewall")
        ):
            # Explicit clean left-wing horizontal bus from core -> industrial OT firewalls (never loops above cloud!)
            sr_c, dr_c = node_rects[src], node_rects[dst]
            ot_is_dst = (db.icon_key == "ot_firewall")
            core_r = sr_c if ot_is_dst else dr_c
            ot_r = dr_c if ot_is_dst else sr_c
            slot_ot = slot_counter[("ot_top_bus", "y")]
            slot_counter[("ot_top_bus", "y")] += 1
            bus_y = y_core + 126.0 + slot_ot * 16.0
            if ot_is_dst:
                start_x = core_r.x + core_r.w * ex
                end_x = ot_r.x + ot_r.w * nx
                fixed_pts = [(start_x, bus_y), (end_x, bus_y)]
            else:
                start_x = ot_r.x + ot_r.w * ex
                end_x = core_r.x + core_r.w * nx
                fixed_pts = [(start_x, bus_y), (end_x, bus_y)]
            anchor_map[eid] = (ex, ey, nx, ny)
            force_ortho = True
            lock_fixed = True
        elif (da.net_layer in ("core", "core_agg") and db.net_layer == "security_ops") or (db.net_layer in ("core", "core_agg") and da.net_layer == "security_ops"):
            # Clean left-corridor bus strictly ABOVE phys_otfw_box/phys_secops_box (never collides with ops entries!)
            sr_c, dr_c = node_rects[src], node_rects[dst]
            ops_is_dst = (db.net_layer == "security_ops")
            core_r = sr_c if ops_is_dst else dr_c
            ops_r = dr_c if ops_is_dst else sr_c
            slot_i = slot_counter[("ops_bus", "y")]
            slot_counter[("ops_bus", "y")] += 1
            base_ops_y = (y_core + 158.0) if ot_fws else (y_core + 128.0)
            bus_y = base_ops_y + slot_i * 15.0
            # Stay >= 24px clear of phys_secops_box.right AND >= 20px clear of servers
            bus_x = lane_left_mid + 26.0 - slot_i * 15.0
            if ops_is_dst:
                nx, ny = 1.0, 0.42
                start_x = core_r.x + core_r.w * ex
                fixed_pts = [(start_x, bus_y), (bus_x, bus_y), (bus_x, ops_r.y + ops_r.h * ny)]
            else:
                ex, ey = 1.0, 0.42
                end_x = core_r.x + core_r.w * nx
                fixed_pts = [(bus_x, ops_r.y + ops_r.h * ey), (bus_x, bus_y), (end_x, bus_y)]
            anchor_map[eid] = (ex, ey, nx, ny)
            force_ortho = True
            lock_fixed = True
        elif has_left_wing and ot_fws and (
            (da.icon_key == "ot_firewall" and db.id in ot_down_id_set)
            or (db.icon_key == "ot_firewall" and da.id in ot_down_id_set)
        ):
            # Keep vertical drops >= 24px outside phys_otfw_box & phys_secops_box, and horizontal bus >= 22px below box & above y_lower!
            sr_o, dr_o = node_rects[src], node_rects[dst]
            ot_is_src = (da.icon_key == "ot_firewall")
            ot_r = sr_o if ot_is_src else dr_o
            acc_r = dr_o if ot_is_src else sr_o
            is_left_ot = ot_r.cx < (left_box_x + left_box_w / 2.0)
            side_key = "left" if is_left_ot else "right"
            side_idx = slot_counter[("ot_prod_bus", side_key)]
            slot_counter[("ot_prod_bus", side_key)] += 1
            if is_left_ot:
                if servers_in_right_wing:
                    # Outer-left line enters prod_acc1 pure LEFT lower edge (below 2-line IP label!)
                    gutter_x = 28.0 - side_idx * 12.0
                    entry_y_f = 0.86
                    acc_in_y = acc_r.y + acc_r.h * entry_y_f
                    if ot_is_src:
                        ex, ey, nx, ny = 0.0, 0.5, 0.0, entry_y_f
                        fixed_pts = [(gutter_x, ot_r.cy), (gutter_x, acc_in_y)]
                    else:
                        ex, ey, nx, ny = 0.0, entry_y_f, 0.0, 0.5
                        fixed_pts = [(gutter_x, acc_in_y), (gutter_x, ot_r.cy)]
                else:
                    gutter_x = 34.0 - side_idx * 14.0
                    bus_y = y_lower - 42.0 - side_idx * 16.0
                    if ot_is_src:
                        ex, ey = 0.0, 0.5
                        fixed_pts = [(gutter_x, ot_r.cy), (gutter_x, bus_y), (acc_r.x + acc_r.w * nx, bus_y)]
                    else:
                        nx, ny = 0.0, 0.5
                        fixed_pts = [(acc_r.x + acc_r.w * ex, bus_y), (gutter_x, bus_y), (gutter_x, ot_r.cy)]
            else:
                gutter_x = left_box_x + left_box_w + 26.0 + side_idx * 14.0
                bus_y = (y_lower - 28.0 - side_idx * 16.0) if servers_in_right_wing else (y_lower - 24.0 - side_idx * 16.0)
                if ot_is_src:
                    ex, ey = 1.0, 0.5
                    fixed_pts = [(gutter_x, ot_r.cy), (gutter_x, bus_y), (acc_r.x + acc_r.w * nx, bus_y)]
                else:
                    nx, ny = 1.0, 0.5
                    fixed_pts = [(acc_r.x + acc_r.w * ex, bus_y), (gutter_x, bus_y), (gutter_x, ot_r.cy)]
            anchor_map[eid] = (ex, ey, nx, ny)
            force_ortho = True
            lock_fixed = True
        elif has_right_wing and servers and (
            (da.net_layer == "aggregation" and db.id in prod_sw_id_set)
            or (db.net_layer == "aggregation" and da.id in prod_sw_id_set)
        ):
            # Clean lower-corridor bus from right-wing agg switch to centered prod access switches
            sr_c, dr_c = node_rects[src], node_rects[dst]
            agg_is_src = (da.net_layer == "aggregation")
            agg_r = sr_c if agg_is_src else dr_c
            acc_r = dr_c if agg_is_src else sr_c
            slot_p = slot_counter[("agg_prod_bus", "y")]
            slot_counter[("agg_prod_bus", "y")] += 1
            bus_y = y_srv + srv_h + 54.0 + slot_p * 16.0
            bus_x = lane_right_mid - 42.0 + slot_p * 16.0
            agg_ey = round(min(0.86, 0.56 + slot_p * 0.24), 4)
            if agg_is_src:
                ex, ey = 0.0, agg_ey
                acc_x = acc_r.x + acc_r.w * nx
                fixed_pts = [(bus_x, agg_r.y + agg_r.h * ey), (bus_x, bus_y), (acc_x, bus_y)]
            else:
                nx, ny = 0.0, agg_ey
                acc_x = acc_r.x + acc_r.w * ex
                fixed_pts = [(acc_x, bus_y), (bus_x, bus_y), (bus_x, agg_r.y + agg_r.h * ny)]
            anchor_map[eid] = (ex, ey, nx, ny)
            force_ortho = True
            lock_fixed = True
        elif servers_in_right_wing and other_sws and (
            (da.net_layer == "aggregation" and db.id in other_sw_id_set)
            or (db.net_layer == "aggregation" and da.id in other_sw_id_set)
        ):
            # Centered horizontal agg pair directly above office/mgmt access switches:
            # straight mode uses clean symmetric diagonals; orthogonal mode uses 3 neat corridor tracks.
            if not use_straight:
                sr_c, dr_c = node_rects[src], node_rects[dst]
                agg_is_src = (da.net_layer == "aggregation")
                agg_r = sr_c if agg_is_src else dr_c
                acc_r = dr_c if agg_is_src else sr_c
                agg_x = agg_r.x + agg_r.w * (ex if agg_is_src else nx)
                acc_x = acc_r.x + acc_r.w * (nx if agg_is_src else ex)
                is_outer_leg = (agg_x < center_x and acc_x < agg_x) or (agg_x > center_x and acc_x > agg_x)
                if is_outer_leg:
                    bus_y = agg_box_bot_est + 28.0
                elif acc_x < center_x:
                    bus_y = agg_box_bot_est + 46.0
                else:
                    bus_y = agg_box_bot_est + 64.0
                fixed_pts = [(agg_x, bus_y), (acc_x, bus_y)] if agg_is_src else [(acc_x, bus_y), (agg_x, bus_y)]
                anchor_map[eid] = (ex, ey, nx, ny)
                force_ortho = True
                lock_fixed = True
        elif has_right_wing and other_sws and (
            (da.net_layer == "aggregation" and db.id in other_sw_id_set)
            or (db.net_layer == "aggregation" and da.id in other_sw_id_set)
        ):
            # Clean non-crossing side-wing downlink bus from agg_sws to office/mgmt access switches
            sr_c, dr_c = node_rects[src], node_rects[dst]
            agg_is_src = (da.net_layer == "aggregation")
            agg_dev = da if agg_is_src else db
            agg_r = sr_c if agg_is_src else dr_c
            acc_r = dr_c if agg_is_src else sr_c
            slot_o = slot_counter[("agg_other_bus", "y")]
            slot_counter[("agg_other_bus", "y")] += 1
            bus_y = agg_box_bot_est + 22.0 + slot_o * 16.0
            is_top_agg = (len(agg_sws) >= 2 and agg_dev.id == agg_sws[0].id)
            acc_x = acc_r.x + acc_r.w * (nx if agg_is_src else ex)
            if is_top_agg:
                # Route upper agg switch left into right corridor well clear of phys_agg_box.left AND agg_bus (lane_right_mid+12)
                bx = lane_right_mid - 6.0 - slot_o * 14.0
                agg_ey = round(min(0.88, 0.68 + slot_o * 0.14), 4)
                if agg_is_src:
                    ex, ey = 0.0, agg_ey
                    fixed_pts = [(bx, agg_r.y + agg_r.h * ey), (bx, bus_y), (acc_x, bus_y)]
                else:
                    nx, ny = 0.0, agg_ey
                    fixed_pts = [(acc_x, bus_y), (bx, bus_y), (bx, agg_r.y + agg_r.h * ny)]
            else:
                # Bottom agg switch drops straight out of bottom (perpendicular across phys_agg_box.bottom)
                if agg_is_src:
                    ax = agg_r.x + agg_r.w * ex
                    fixed_pts = [(ax, bus_y), (acc_x, bus_y)]
                else:
                    ax = agg_r.x + agg_r.w * nx
                    fixed_pts = [(acc_x, bus_y), (ax, bus_y)]
            anchor_map[eid] = (ex, ey, nx, ny)
            force_ortho = True
            lock_fixed = True

        edge_records.append((eid, src, dst, plane, lbl))
        route_specs.append(EdgeRouteSpec(
            eid, src, dst, ex, ey, nx, ny,
            force_orthogonal=force_ortho,
            fixed_points=fixed_pts,
            allow_straight=(not force_ortho),
            ignore_owners=ignore_owners,
            lock_fixed=lock_fixed,
        ))

    waypoints, polylines = route_edges(
        route_specs, node_rects, obstacles, track=TRACK,
        corridor_xs=corridor_xs, corridor_ys=corridor_ys,
        canvas_rect=Rect(0, 0, page_w, page_h),
        zone_borders=zone_borders,
    )
    label_rels = place_edge_labels(
        [(eid, polylines[eid], lbl, 9.0) for eid, _s, _d, _p, lbl in edge_records if lbl and eid in polylines],
        obstacles,
        polylines,
        zone_borders=zone_borders,
    )

    for eid, src, dst, plane, lbl in edge_records:
        ex, ey, nx, ny = anchor_map[eid]
        anc_s = f"exitX={fmt_anchor(ex)};exitY={fmt_anchor(ey)};entryX={fmt_anchor(nx)};entryY={fmt_anchor(ny)};"
        add_edge(
            root, eid, src, dst, _phys_edge_style(plane, anc_s, corner_style=options.corner_style, font_family=ff),
            value=lbl, points=waypoints.get(eid) or None,
            label_rel_x=label_rels.get(eid, 0.0), label_font_size=9, font_family=ff,
        )

    # 10. Dynamic Physical Legend & Bond Total Bandwidth Annotations
    lx = 36.0
    ly = y_legend
    has_10g_biz = any(
        infer_link_plane(c, dev_map.get(c.a_device_id), dev_map.get(c.b_device_id)) == "business"
        and ("10g" in (c.bandwidth or "").lower() or "10g" in f"{c.a_if_type} {c.b_if_type}".lower())
        for c in model.cables
    )
    biz_leg_lbl = t("phys_leg_biz_10g" if has_10g_biz else "phys_leg_biz_ge", lang)
    plane_legend_specs = [
        ("management", "#00B050", 2, t("phys_leg_mgmt", lang)),
        ("storage_front", "#000000", 2, t("phys_leg_storage", lang)),
        ("business", "#EAB308", 2, biz_leg_lbl),
        ("bmc", "#FF0000", 2, t("phys_leg_bmc", lang)),
        ("core_uplink", "#00AEEF", 2, t("phys_leg_core_uplink", lang)),
    ]
    norm_planes = set(used_planes)
    if "storage_back" in norm_planes:
        norm_planes.add("storage_front")
    row_i = 0
    for pkey, pcol, pw, plbl in plane_legend_specs:
        if pkey not in norm_planes:
            continue
        add_legend_line(root, f"pleg_line_{pkey}", lx, ly + 10 + row_i * 22, lx + 44, ly + 10 + row_i * 22, pcol, pw)
        add_text(root, f"pleg_txt_{pkey}", plbl, lx + 54, ly + row_i * 22, 200, 20, font_size=SECONDARY_FONT_SIZE, font_family=ff)
        row_i += 1

    c2x = 292.0
    c2_row = 0
    if "external_link" in used_planes:
        add_legend_line(root, "pleg_uplink", c2x, ly + 10 + c2_row * 24, c2x + 48, ly + 10 + c2_row * 24, "#00AEEF", 2, dashed=True, dash_pattern="6 4", arrow=True)
        add_text(root, "pleg_uplink_txt", t("phys_leg_uplink", lang), c2x + 58, ly + c2_row * 24, 185, 20, font_size=SECONDARY_FONT_SIZE, font_family=ff)
        c2_row += 1
    if "stack" in used_planes:
        add_legend_line(root, "pleg_stack", c2x, ly + 10 + c2_row * 24, c2x + 48, ly + 10 + c2_row * 24, "#000000", 5)
        add_text(root, "pleg_stack_txt", t("phys_leg_stack", lang), c2x + 58, ly + c2_row * 24, 130, 20, font_size=SECONDARY_FONT_SIZE, bold=True, font_family=ff)
        c2_row += 1
    if "wireless" in used_planes:
        add_legend_line(root, "pleg_wifi", c2x, ly + 10 + c2_row * 24, c2x + 48, ly + 10 + c2_row * 24, "#00B050", 2, dashed=True, dash_pattern="4 4")
        add_text(root, "pleg_wifi_txt", t("phys_leg_wifi", lang), c2x + 58, ly + c2_row * 24, 130, 20, font_size=SECONDARY_FONT_SIZE, font_family=ff)
        c2_row += 1
    if any_ge_bond:
        add_vertex(root, "pleg_bond", "", "ellipse;whiteSpace=wrap;html=1;dashed=1;dashPattern=3 3;strokeColor=#0070C0;strokeWidth=2;fillColor=none;", c2x, ly + c2_row * 24 + 2, 48, 16)
        add_text(root, "pleg_bond_txt", t("phys_leg_bond", lang), c2x + 58, ly + c2_row * 24, 175, 20, font_size=SECONDARY_FONT_SIZE, font_family=ff)

    c3x = 532.0
    c3_row = 0
    if any_xge_bond_storage:
        add_vertex(root, "pleg_b1", "1", f"rounded=0;whiteSpace=wrap;html=1;fillColor=#111827;strokeColor=none;fontColor=#FFFFFF;fontSize=10;fontStyle=1;fontFamily={ff};", c3x, ly + 2 + c3_row * 28, 18, 18)
        add_vertex(root, "pleg_b3", "3", f"rounded=0;whiteSpace=wrap;html=1;fillColor=#111827;strokeColor=none;fontColor=#FFFFFF;fontSize=10;fontStyle=1;fontFamily={ff};", c3x + 22, ly + 2 + c3_row * 28, 18, 18)
        add_text(root, "pleg_b13_txt", t("phys_leg_bond_storage", lang), c3x + 48, ly + 1 + c3_row * 28, 226, 20, font_size=SECONDARY_FONT_SIZE, font_family=ff)
        c3_row += 1
    if any_xge_bond_biz:
        add_vertex(root, "pleg_b2", "2", f"rounded=0;whiteSpace=wrap;html=1;fillColor=#FFD700;strokeColor=#B45309;fontColor=#111827;fontSize=10;fontStyle=1;fontFamily={ff};", c3x, ly + 2 + c3_row * 28, 18, 18)
        add_vertex(root, "pleg_b4", "4", f"rounded=0;whiteSpace=wrap;html=1;fillColor=#FFD700;strokeColor=#B45309;fontColor=#111827;fontSize=10;fontStyle=1;fontFamily={ff};", c3x + 22, ly + 2 + c3_row * 28, 18, 18)
        add_text(root, "pleg_b24_txt", t("phys_leg_bond_biz", lang), c3x + 48, ly + 1 + c3_row * 28, 226, 20, font_size=SECONDARY_FONT_SIZE, font_family=ff)
        c3_row += 1

    c4x = 815.0 if (any_xge_bond_storage or any_xge_bond_biz) else 560.0
    c4_row = 0
    port_specs = [
        ("ge", "#BFBFBF", "#111827", "1.2", t("phys_leg_port_ge", lang)),
        ("xge", "#D9EAF7", "#0070C0", "2", t("phys_leg_port_xge", lang)),
        ("mgmt", "#F2F2F2", "#FF0000", "2", t("phys_leg_port_mgmt", lang)),
    ]
    for pk, pf, ps, psw, plbl in port_specs:
        if pk not in used_ports:
            continue
        add_vertex(root, f"pleg_p_{pk}", "", f"rounded=0;whiteSpace=wrap;html=1;fillColor={pf};strokeColor={ps};strokeWidth={psw};", c4x, ly + 3 + c4_row * 25, 16, 16)
        add_text(root, f"pleg_pt_{pk}", plbl, c4x + 24, ly + 1 + c4_row * 25, 118, 20, font_size=SECONDARY_FONT_SIZE, font_family=ff)
        c4_row += 1

    sep = meta_sep(lang)
    colon = ": " if lang == "en" else "："
    v_lines = [f"<b>{phys_title_base}</b>", t("meta_version_line", lang, version=ver, mod_date=mdate)]
    if author or reviewer:
        v_lines.append(sep.join([p for p in [f"{t('meta_author', lang)}{colon}{author}" if author else "", f"{t('meta_reviewer', lang)}{colon}{reviewer}" if reviewer else ""] if p]))
    if all_bond_notes:
        v_lines.append(t("phys_agg_prefix", lang) + semicolon_sep(lang).join(all_bond_notes[:2]))
    add_text(root, "phys_version", "<br>".join(v_lines), page_w - 340, ly + 2, 305, 98, font_size=SECONDARY_FONT_SIZE, font_color="#4B5563", align="right", valign="top", font_family=ff)
