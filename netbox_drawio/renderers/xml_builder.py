"""Low-level Draw.io XML helpers & diagram style utilities."""

from __future__ import annotations

from collections import Counter, defaultdict
from typing import Optional
import xml.etree.ElementTree as ET

from ..i18n import drawio_font_family, format_date_now, get_lang, meta_sep, t
from ..models_data import CableLink, DeviceNode, DiagramOptions, SiteMeta

FONT_FAMILY = "Microsoft YaHei"

# Global typography scale (>=9pt)
TITLE_FONT_SIZE = 20
ZONE_FONT_SIZE = 13
DEVICE_FONT_SIZE = 11
SECONDARY_FONT_SIZE = 10


def fmt_num(val: float) -> str:
    if abs(val - round(val)) < 1e-3:
        return str(int(round(val)))
    return f"{val:.2f}".rstrip("0").rstrip(".")


def fmt_anchor(val: float) -> str:
    """Format relative exitX/exitY/entryX/entryY anchor to 4 decimal places for exact 90-deg orthogonality."""
    if abs(val - round(val)) < 1e-4:
        return str(int(round(val)))
    return f"{val:.4f}".rstrip("0").rstrip(".")


def edge_corner_style(corner_style: str = "rounded") -> str:
    """Return explicit Draw.io corner style (`rounded=1;arcSize=8;` or `rounded=0;`)."""
    if (corner_style or "rounded").lower() == "sharp":
        return "rounded=0;"
    return "rounded=1;arcSize=8;"


def create_mxfile() -> ET.Element:
    return ET.Element(
        "mxfile",
        {
            "host": "app.diagrams.net",
            "agent": "netbox-drawio/1.1",
            "version": "26.0.0",
            "type": "device",
        },
    )


def add_diagram_page(
    mxfile: ET.Element,
    name: str,
    diagram_id: str,
    page_width: int = 1360,
    page_height: int = 1060,
) -> ET.Element:
    diagram = ET.SubElement(mxfile, "diagram", {"name": name, "id": diagram_id})
    mgm = ET.SubElement(
        diagram,
        "mxGraphModel",
        {
            "dx": str(page_width),
            "dy": str(page_height),
            "grid": "1",
            "gridSize": "10",
            "guides": "1",
            "tooltips": "1",
            "connect": "1",
            "arrows": "1",
            "fold": "1",
            "page": "1",
            "pageScale": "1",
            "pageWidth": str(page_width),
            "pageHeight": str(page_height),
            "background": "#ffffff",
            "math": "0",
            "shadow": "0",
        },
    )
    root = ET.SubElement(mgm, "root")
    ET.SubElement(root, "mxCell", {"id": "0"})
    ET.SubElement(root, "mxCell", {"id": "1", "parent": "0"})
    return root


def add_vertex(
    root: ET.Element,
    cell_id: str,
    value: str,
    style: str,
    x: float,
    y: float,
    width: float,
    height: float,
    parent: str = "1",
) -> ET.Element:
    cell = ET.SubElement(
        root,
        "mxCell",
        {
            "id": cell_id,
            "value": value,
            "style": style,
            "vertex": "1",
            "parent": parent,
        },
    )
    ET.SubElement(
        cell,
        "mxGeometry",
        {
            "x": fmt_num(x),
            "y": fmt_num(y),
            "width": fmt_num(width),
            "height": fmt_num(height),
            "as": "geometry",
        },
    )
    return cell


def add_text(
    root: ET.Element,
    cell_id: str,
    value: str,
    x: float,
    y: float,
    width: float,
    height: float,
    font_size: int = DEVICE_FONT_SIZE,
    font_color: str = "#111827",
    bold: bool = False,
    align: str = "left",
    valign: str = "middle",
    parent: str = "1",
    font_family: str = FONT_FAMILY,
) -> ET.Element:
    style = (
        f"text;html=1;strokeColor=none;fillColor=none;align={align};"
        f"verticalAlign={valign};whiteSpace=wrap;rounded=0;"
        f"fontSize={font_size};fontColor={font_color};fontFamily={font_family};"
    )
    if bold:
        style += "fontStyle=1;"
    return add_vertex(root, cell_id, value, style, x, y, width, height, parent=parent)


def add_zone_box(
    root: ET.Element,
    cell_id: str,
    label: str,
    x: float,
    y: float,
    width: float,
    height: float,
    fill: str,
    stroke: str,
    font_size: int = ZONE_FONT_SIZE,
    dashed: bool = True,
    align: str = "left",
    valign: str = "middle",
    spacing_left: int = 8,
    spacing_top: int = 0,
    font_color: str = "#111827",
    stroke_width: int = 2,
    arc_size: Optional[int] = None,
    font_family: str = FONT_FAMILY,
) -> ET.Element:
    dash_part = "dashed=1;dashPattern=8 4;" if dashed else "dashed=0;"
    arc_part = f"arcSize={arc_size};" if arc_size is not None else "arcSize=4;"
    style = (
        f"rounded=1;whiteSpace=wrap;html=1;{arc_part}"
        f"fillColor={fill};strokeColor={stroke};strokeWidth={stroke_width};"
        f"fontSize={font_size};fontColor={font_color};fontStyle=1;"
        f"align={align};verticalAlign={valign};"
        f"spacingLeft={spacing_left};spacingRight=0;spacingTop={spacing_top};spacingBottom=0;"
        f"{dash_part}fontFamily={font_family};"
    )
    return add_vertex(root, cell_id, label, style, x, y, width, height)


def add_edge(
    root: ET.Element,
    cell_id: str,
    source: Optional[str],
    target: Optional[str],
    style: str,
    value: str = "",
    points: Optional[list[tuple[float, float]]] = None,
    source_point: Optional[tuple[float, float]] = None,
    target_point: Optional[tuple[float, float]] = None,
    parent: str = "1",
    label_rel_x: float = 0.0,
    label_font_size: int = SECONDARY_FONT_SIZE,
    font_family: str = FONT_FAMILY,
) -> ET.Element:
    use_child_label = bool(value) and abs(label_rel_x) > 1e-3
    attrs = {
        "id": cell_id,
        "value": "" if use_child_label else value,
        "style": style,
        "edge": "1",
        "parent": parent,
    }
    if source:
        attrs["source"] = source
    if target:
        attrs["target"] = target
    cell = ET.SubElement(root, "mxCell", attrs)
    geom = ET.SubElement(cell, "mxGeometry", {"relative": "1", "as": "geometry"})
    if source_point is not None:
        ET.SubElement(
            geom,
            "mxPoint",
            {"x": fmt_num(source_point[0]), "y": fmt_num(source_point[1]), "as": "sourcePoint"},
        )
    if target_point is not None:
        ET.SubElement(
            geom,
            "mxPoint",
            {"x": fmt_num(target_point[0]), "y": fmt_num(target_point[1]), "as": "targetPoint"},
        )
    if points:
        arr = ET.SubElement(geom, "Array", {"as": "points"})
        for px, py in points:
            ET.SubElement(arr, "mxPoint", {"x": fmt_num(px), "y": fmt_num(py)})

    if use_child_label:
        lbl_style = (
            f"edgeLabel;html=1;align=center;verticalAlign=middle;resizable=0;points=[];"
            f"fontSize={label_font_size};fontColor=#111827;labelBackgroundColor=#FFFFFF;"
            f"fontFamily={font_family};"
        )
        lbl_cell = ET.SubElement(
            root,
            "mxCell",
            {
                "id": f"{cell_id}_lbl",
                "value": value,
                "style": lbl_style,
                "vertex": "1",
                "connectable": "0",
                "parent": cell_id,
            },
        )
        lbl_geom = ET.SubElement(
            lbl_cell,
            "mxGeometry",
            {"x": fmt_anchor(label_rel_x), "relative": "1", "as": "geometry"},
        )
        ET.SubElement(lbl_geom, "mxPoint", {"as": "offset"})
    return cell


def add_legend_line(
    root: ET.Element,
    cell_id: str,
    x1: float,
    y1: float,
    x2: float,
    y2: float,
    color: str,
    width: float = 2,
    dashed: bool = False,
    dash_pattern: str = "4 4",
    arrow: bool = False,
) -> ET.Element:
    end_arrow = "classic;endFill=1;endSize=7" if arrow else "none"
    dash_s = f"dashed=1;dashPattern={dash_pattern};" if dashed else ""
    style = (
        f"rounded=0;html=1;endArrow={end_arrow};strokeColor={color};"
        f"strokeWidth={fmt_num(width)};{dash_s}fontFamily={FONT_FAMILY};"
    )
    return add_edge(
        root,
        cell_id,
        source=None,
        target=None,
        style=style,
        source_point=(x1, y1),
        target_point=(x2, y2),
    )


def resolve_version_meta(site: SiteMeta, options: DiagramOptions) -> tuple[str, str, str, str, str]:
    lang = get_lang(options)
    version = options.version or site.doc_version or "V1.0"
    mod_date = options.modified_date or format_date_now(lang)
    author = options.author or site.author or ""
    reviewer = options.reviewer or site.reviewer or ""
    rev_note = options.revision_note or site.revision_note or ""
    return version, mod_date, author, reviewer, rev_note


def add_version_footer(
    root: ET.Element,
    cell_id: str,
    x: float,
    y: float,
    width: float,
    height: float,
    title_line: str,
    site: SiteMeta,
    options: DiagramOptions,
    description: str,
    align: str = "left",
) -> ET.Element:
    lang = get_lang(options)
    ff = drawio_font_family(lang)
    sep = meta_sep(lang)
    colon = ": " if lang == "en" else "："
    version, mod_date, author, reviewer, rev_note = resolve_version_meta(site, options)
    lines = [
        f"<b>{title_line}</b>",
        t("meta_version_line", lang, version=version, mod_date=mod_date),
    ]
    if author or reviewer:
        sign = sep.join([
            p for p in [
                f"{t('meta_author', lang)}{colon}{author}" if author else "",
                f"{t('meta_reviewer', lang)}{colon}{reviewer}" if reviewer else "",
            ] if p
        ])
        lines.append(sign)
    if rev_note:
        first_note = rev_note.strip().splitlines()[0][:60]
        lines.append(f"{t('meta_revision', lang)}{colon}{first_note}")
    if description:
        lines.append(f"{t('meta_notes', lang)}{colon}{description}")
    return add_text(
        root,
        cell_id,
        "<br>".join(lines),
        x=x,
        y=y,
        width=width,
        height=height,
        font_size=SECONDARY_FONT_SIZE,
        font_color="#4B5563",
        align=align,
        valign="top",
        font_family=ff,
    )


def _slot_positions(n: int) -> list[float]:
    """Distribute `n` anchor slots symmetrically within [0.22, 0.78]."""
    if n <= 1:
        return [0.5]
    if n == 2:
        return [0.32, 0.68]
    if n == 3:
        return [0.25, 0.5, 0.75]
    step = 0.56 / (n - 1)
    return [round(0.22 + i * step, 3) for i in range(n)]


def compute_distributed_anchors(
    edges: list[tuple[str, str, str]],
    node_centers: dict[str, tuple[float, float]],
) -> dict[str, str]:
    """Compute clean symmetric exitX/exitY/entryX/entryY strings for each edge."""
    side_buckets: dict[tuple[str, str], list[tuple[float, str, bool]]] = defaultdict(list)
    horiz_hints: dict[str, dict[str, float]] = defaultdict(dict)

    for ekey, src, dst in edges:
        sc = node_centers.get(src)
        dc = node_centers.get(dst)
        if not sc or not dc:
            continue
        sx, sy = sc
        dx, dy = dc
        if abs(sy - dy) < 34:
            if sx <= dx:
                horiz_hints[ekey] = {"exitX": 1.0, "exitY": 0.5, "entryX": 0.0, "entryY": 0.5}
            else:
                horiz_hints[ekey] = {"exitX": 0.0, "exitY": 0.5, "entryX": 1.0, "entryY": 0.5}
        elif sy < dy:
            side_buckets[(src, "bottom")].append((dx, ekey, True))
            side_buckets[(dst, "top")].append((sx, ekey, False))
        else:
            side_buckets[(src, "top")].append((dx, ekey, True))
            side_buckets[(dst, "bottom")].append((sx, ekey, False))

    assigned: dict[str, dict[str, float]] = dict(horiz_hints)
    for (nid, side), items in side_buckets.items():
        items_sorted = sorted(items, key=lambda t: (t[0], t[1]))
        slots = _slot_positions(len(items_sorted))
        y_val = 0.0 if side == "top" else 1.0
        for (_, ekey, is_src), x_val in zip(items_sorted, slots):
            d = assigned.setdefault(ekey, {})
            if is_src:
                d["exitX"] = x_val
                d["exitY"] = y_val
            else:
                d["entryX"] = x_val
                d["entryY"] = y_val

    out: dict[str, str] = {}
    for ekey, d in assigned.items():
        parts = []
        for k in ("exitX", "exitY", "entryX", "entryY"):
            if k in d:
                parts.append(f"{k}={fmt_num(d[k])}")
        out[ekey] = (";".join(parts) + ";") if parts else ""
    return out


def compute_label_offsets(
    edges: list[tuple[str, str, str]],
    node_centers: dict[str, tuple[float, float]],
) -> dict[str, float]:
    """Assign staggered relative label positions so crossing diagonal links never collide at midpoint."""
    def _segments_cross(p1, p2, p3, p4) -> bool:
        def _ccw(a, b, c):
            return (c[1] - a[1]) * (b[0] - a[0]) > (b[1] - a[1]) * (c[0] - a[0])
        return _ccw(p1, p3, p4) != _ccw(p2, p3, p4) and _ccw(p1, p2, p3) != _ccw(p1, p2, p4)

    segs: list[tuple[str, str, str, tuple[float, float], tuple[float, float]]] = []
    for ekey, src, dst in edges:
        sc = node_centers.get(src)
        dc = node_centers.get(dst)
        if sc and dc:
            segs.append((ekey, src, dst, sc, dc))

    offsets: dict[str, float] = {}
    for i in range(len(segs)):
        k1, s1, d1, p1, p2 = segs[i]
        for j in range(i + 1, len(segs)):
            k2, s2, d2, p3, p4 = segs[j]
            if len({s1, d1, s2, d2}) < 4:
                continue
            if _segments_cross(p1, p2, p3, p4):
                if k1 not in offsets and k2 not in offsets:
                    offsets[k1] = -0.45
                    offsets[k2] = 0.45
                elif k1 not in offsets:
                    offsets[k1] = -0.45 if offsets[k2] > 0 else 0.45
                elif k2 not in offsets:
                    offsets[k2] = -0.45 if offsets[k1] > 0 else 0.45
    return offsets


def data_flow_arrow_style(protocol_text: str, enabled: bool = True) -> str:
    """Optional flow arrows superimposed without changing line color/dash."""
    if not enabled or not protocol_text:
        return ""
    if "<->" in protocol_text or "↔" in protocol_text or "双向" in protocol_text:
        return "startArrow=classic;startFill=1;startSize=7;endArrow=classic;endFill=1;endSize=7;"
    if any(tok in protocol_text for tok in ("->", "→", "①", "②", "③", "④", "⑤")):
        return "endArrow=classic;endFill=1;endSize=7;"
    return ""


def infer_bandwidth_text(cable: CableLink) -> str:
    if cable.bandwidth:
        return cable.bandwidth
    spd = cable.a_speed_kbps or cable.b_speed_kbps
    if spd:
        if spd >= 100_000_000:
            return "100GE"
        if spd >= 40_000_000:
            return "40GE"
        if spd >= 25_000_000:
            return "25GE"
        if spd >= 10_000_000:
            return "10GE"
        if spd >= 1_000_000:
            return "GE"
        if spd >= 100_000:
            return "100 Mbit/s"
    types = f"{cable.a_if_type} {cable.b_if_type}".lower()
    if any(k in types for k in ("10g", "sfpp", "sfp+", "xfp")):
        return "10GE"
    if any(k in types for k in ("1000base", "1g", "sfp")):
        return "GE"
    if any(k in types for k in ("100base",)):
        return "100 Mbit/s"
    if cable.cable_type in ("dac-active", "dac-passive", "smf", "mmf"):
        return "10GE"
    if cable.cable_type in ("cat5e", "cat6", "cat6a"):
        return "GE"
    return ""


def aggregate_parallel_bandwidth(cables: list[CableLink]) -> str:
    """Aggregate parallel physical links between the same pair (e.g., 2 × 10GE -> '2×10GE')."""
    bws = [infer_bandwidth_text(c) for c in cables if infer_bandwidth_text(c)]
    if not bws:
        return ""
    if len(bws) == 1:
        return bws[0]
    counts = Counter(bws)
    parts = []
    for bw, cnt in counts.items():
        parts.append(f"{cnt}×{bw}" if cnt > 1 else bw)
    return "+".join(parts)


def infer_link_plane(
    cable: CableLink,
    dev_a: Optional[DeviceNode],
    dev_b: Optional[DeviceNode],
) -> str:
    if cable.link_plane:
        return cable.link_plane
    types = f"{cable.a_if_type} {cable.b_if_type}".lower()
    if "802.11" in types or "wireless" in types:
        return "wireless"
    if cable.a_mgmt_only or cable.b_mgmt_only or any(
        k in f"{cable.a_interface} {cable.b_interface}".lower()
        for k in ("bmc", "ilo", "idrac", "ipmi", "ibmc")
    ):
        return "bmc"
    if cable.ha_role == "ha_sync":
        return "stack"
    if dev_a and dev_b:
        if dev_a.icon_key == "ap" and dev_b.icon_key in ("tablet", "mobile"):
            return "wireless"
        if dev_b.icon_key == "ap" and dev_a.icon_key in ("tablet", "mobile"):
            return "wireless"
        peer_layers = {"security_boundary", "core", "core_agg", "aggregation", "access"}
        if (
            dev_a.net_layer == dev_b.net_layer
            and dev_a.net_layer in peer_layers
            and dev_a.icon_key == dev_b.icon_key
        ):
            if dev_a.net_layer != "access" or dev_a.security_zone == dev_b.security_zone:
                return "stack"
        if dev_a.net_layer == "external" or dev_b.net_layer == "external":
            return "external_link"
        if dev_a.net_layer == "security_ops" or dev_b.net_layer == "security_ops":
            low = f"{cable.label} {cable.a_interface} {cable.b_interface}".lower()
            if "tap" in low or "mirror" in low or "镜像" in low:
                return "tap_mirror"
            return "audit_log"
        if dev_a.net_layer in ("security_boundary", "core", "core_agg") and dev_b.net_layer in (
            "security_boundary", "core", "core_agg", "aggregation", "resource_pool"
        ):
            return "core_uplink"
        if dev_a.security_zone == "management" or dev_b.security_zone == "management":
            return "management"
        if dev_a.net_layer in ("core", "core_agg") and dev_b.net_layer == "access":
            return "core_uplink"
        if dev_b.net_layer in ("core", "core_agg") and dev_a.net_layer == "access":
            return "core_uplink"
    return "business"


def format_edge_label(
    cable: CableLink,
    options: DiagramOptions,
    include_ports: bool = False,
    include_bandwidth: bool = True,
    bandwidth_override: Optional[str] = None,
) -> str:
    lang = get_lang(options)
    parts: list[str] = []
    if cable.is_vpn:
        parts.append("🔒VPN")
    if cable.ha_role == "active":
        parts.append(t("ha_active", lang))
    elif cable.ha_role == "standby":
        parts.append(t("ha_standby", lang))
    elif cable.ha_role == "ha_sync":
        parts.append(t("ha_sync", lang))
    if include_bandwidth and options.show_bandwidth:
        bw = bandwidth_override if bandwidth_override is not None else infer_bandwidth_text(cable)
        if bw:
            parts.append(bw)
    if options.show_protocol and cable.protocol:
        parts.append(cable.protocol)
    if include_ports and options.show_ports and (cable.a_interface or cable.b_interface):
        parts.append(f"{cable.a_interface}↔{cable.b_interface}")
    return " ".join(parts)


def side_label_style(
    side: str,
    font_size: int = DEVICE_FONT_SIZE,
    spacing: int = 6,
) -> dict[str, str]:
    """Return explicit Draw.io style overrides placing an icon's label cleanly on a given side."""
    s = (side or "bottom").lower()
    sp = str(spacing)
    base = {
        "fontSize": str(max(9, font_size)),
        "labelBackgroundColor": "#FFFFFF",
        "spacingLeft": "0",
        "spacingRight": "0",
        "spacingTop": "0",
        "spacingBottom": "0",
    }
    if s == "left":
        base.update({
            "labelPosition": "left",
            "align": "right",
            "verticalLabelPosition": "middle",
            "verticalAlign": "middle",
            "spacingRight": sp,
        })
    elif s == "left_top":
        base.update({
            "labelPosition": "left",
            "align": "right",
            "verticalLabelPosition": "top",
            "verticalAlign": "bottom",
            "spacingRight": sp,
            "spacingBottom": "2",
        })
    elif s == "right":
        base.update({
            "labelPosition": "right",
            "align": "left",
            "verticalLabelPosition": "middle",
            "verticalAlign": "middle",
            "spacingLeft": sp,
        })
    elif s == "right_top":
        base.update({
            "labelPosition": "right",
            "align": "left",
            "verticalLabelPosition": "top",
            "verticalAlign": "bottom",
            "spacingLeft": sp,
            "spacingBottom": "2",
        })
    elif s == "top":
        base.update({
            "labelPosition": "center",
            "align": "center",
            "verticalLabelPosition": "top",
            "verticalAlign": "bottom",
            "spacingBottom": "4",
        })
    else:
        base.update({
            "labelPosition": "center",
            "align": "center",
            "verticalLabelPosition": "bottom",
            "verticalAlign": "top",
            "spacingTop": "3",
        })
    return base


def to_xml_string(mxfile: ET.Element) -> str:
    ET.indent(mxfile, space="  ")
    return '<?xml version="1.0" encoding="UTF-8"?>\n' + ET.tostring(mxfile, encoding="unicode") + "\n"
