"""Automated layout audit, synthetic topology matrix, CLI/API, and PDF fill-ratio verification.

Run offline synthetic suite (no NetBox instance required):
    PYTHONPATH=. python3 tests/test_layout_and_export.py synthetic

Run full live NetBox + PDF verification:
    PYTHONPATH=. python3 tests/test_layout_and_export.py all
"""

from __future__ import annotations

import os
from pathlib import Path
import subprocess
import sys
import tempfile
import xml.etree.ElementTree as ET

from netbox_drawio.collector_api import NetBoxAPIClient, collect_from_api
from netbox_drawio.generator import generate_drawio
from netbox_drawio.models_data import (
    CableLink,
    DeviceNode,
    DiagramOptions,
    InterfaceInfo,
    PrefixInfo,
    RackInfo,
    SiteMeta,
    TopologyModel,
)
from netbox_drawio.renderers.layout_engine import audit_drawio_layout

OUTPUT_DIR = Path(os.environ.get("DRAWIO_OUTPUT_DIR", str(Path(__file__).resolve().parent.parent / "output")))
VERIFY_DIR = Path(os.environ.get("DRAWIO_VERIFY_DIR", str(Path(tempfile.gettempdir()) / "netbox_drawio_verify")))


def build_synthetic_flat_topology() -> TopologyModel:
    """Single-tier L2 flat topology with 1 border firewall, 1 router, 1 core/access switch, 2 servers, and 2 endpoints."""
    devs: list[DeviceNode] = []
    cables: list[CableLink] = []
    cid = 1

    def add_dev(did: int, name: str, layer: str, zone: str, icon: str, ip: str, pos: float | None = None, u_h: float = 1.0) -> DeviceNode:
        d = DeviceNode(
            id=did,
            name=name,
            net_layer=layer,
            security_zone=zone,
            icon_key=icon,
            primary_ip=f"{ip}/24",
            rack_id=1 if pos is not None else None,
            rack_name="R01" if pos is not None else "",
            position=pos,
            u_height=u_h,
        )
        devs.append(d)
        return d

    def add_c(a: DeviceNode, aif: str, b: DeviceNode, bif: str, plane: str, bw: str = "GE", proto: str = "") -> None:
        nonlocal cid
        cables.append(
            CableLink(
                id=cid,
                a_device_id=a.id,
                a_device_name=a.name,
                a_interface=aif,
                b_device_id=b.id,
                b_device_name=b.name,
                b_interface=bif,
                link_plane=plane,
                bandwidth=bw,
                protocol=proto,
            )
        )
        cid += 1

    fw = add_dev(1, "fw-edge-01", "security_boundary", "security_boundary", "firewall", "198.51.100.1", pos=38.0)
    rtr = add_dev(2, "rtr-core-01", "core", "core_network", "router", "198.51.100.2", pos=35.0)
    sw_core = add_dev(3, "sw-core-01", "core", "core_network", "l3_switch", "198.51.100.3", pos=32.0)
    sw_acc = add_dev(4, "sw-acc-01", "access", "office", "l2_switch", "198.51.100.4", pos=29.0)
    srv1 = add_dev(5, "srv-app-01", "resource_pool", "server_pool", "server", "198.51.100.11", pos=20.0, u_h=2.0)
    srv2 = add_dev(6, "srv-db-01", "resource_pool", "server_pool", "server", "198.51.100.12", pos=16.0, u_h=2.0)
    for idx, s in enumerate((srv1, srv2)):
        s.interfaces = [
            InterfaceInfo(id=10 + idx * 2, name="GE1", if_type="1000base-t", speed_kbps=1_000_000),
            InterfaceInfo(id=11 + idx * 2, name="Mgmt", if_type="1000base-t", speed_kbps=1_000_000, mgmt_only=True),
        ]
    ap = add_dev(7, "ap-office-01", "terminal", "office", "ap", "198.51.100.51")
    pc = add_dev(8, "pc-office-01", "terminal", "office", "pc", "198.51.100.52")

    add_c(fw, "GE1", rtr, "GE1", "core_uplink", "GE", "HTTPS")
    add_c(rtr, "GE2", sw_core, "GE1", "core_uplink", "10GE")
    add_c(sw_core, "XGE1", sw_acc, "XGE1", "core_uplink", "10GE")
    add_c(sw_acc, "GE1", srv1, "GE1", "business", "GE")
    add_c(sw_acc, "GE2", srv2, "GE1", "business", "GE")
    add_c(sw_acc, "GE3", srv1, "Mgmt", "bmc", "GE")
    add_c(sw_acc, "GE4", srv2, "Mgmt", "bmc", "GE")
    add_c(sw_acc, "GE5", ap, "GE1", "business", "GE")
    add_c(sw_acc, "GE6", pc, "GE1", "business", "GE")

    return TopologyModel(
        site=SiteMeta(id=998, name="扁平合成测试站点", slug="synthetic-flat", project_name="合成二层网络测试系统", doc_version="V1.0"),
        devices=devs,
        cables=cables,
        racks=[RackInfo(id=1, name="R01", u_height=42, devices=[d for d in devs if d.rack_id == 1])],
        prefixes=[PrefixInfo(prefix="198.51.100.0/24", status="Active", vlan_vid=100, vlan_name="Office")],
    )


def build_synthetic_dense_topology() -> TopologyModel:
    """L3 multi-zone topology: HA border firewalls, core, agg, OT firewalls, 4 servers, 4 secops, 6 access switches, 18 terminals."""
    devs: list[DeviceNode] = []
    cables: list[CableLink] = []
    cid = 1

    def add_dev(did: int, name: str, layer: str, zone: str, icon: str, ip: str, cluster_name: str = "") -> DeviceNode:
        d = DeviceNode(
            id=did,
            name=name,
            net_layer=layer,
            security_zone=zone,
            icon_key=icon,
            primary_ip=f"{ip}/24",
            cluster_name=cluster_name,
        )
        devs.append(d)
        return d

    def add_c(a: DeviceNode, aif: str, b: DeviceNode, bif: str, plane: str, bw: str = "10GE", proto: str = "") -> None:
        nonlocal cid
        cables.append(
            CableLink(
                id=cid,
                a_device_id=a.id,
                a_device_name=a.name,
                a_interface=aif,
                b_device_id=b.id,
                b_device_name=b.name,
                b_interface=bif,
                link_plane=plane,
                bandwidth=bw,
                protocol=proto,
            )
        )
        cid += 1

    fw1 = add_dev(1, "边界防火墙1", "security_boundary", "security_boundary", "firewall", "10.99.0.1")
    fw2 = add_dev(2, "边界防火墙2", "security_boundary", "security_boundary", "firewall", "10.99.0.2")
    add_c(fw1, "ha0", fw2, "ha0", "stack", "GE")

    c1 = add_dev(11, "核心交换机1", "core", "core_network", "l3_switch", "10.99.1.1")
    c2 = add_dev(12, "核心交换机2", "core", "core_network", "l3_switch", "10.99.1.2")
    add_c(c1, "XGE1", c2, "XGE1", "stack", "40GE")
    add_c(fw1, "eth1", c1, "XGE2", "core_uplink", "10GE", "HTTP/HTTPS")
    add_c(fw2, "eth1", c2, "XGE2", "core_uplink", "10GE")

    agg1 = add_dev(21, "汇聚交换机1", "aggregation", "core_network", "l3_switch", "10.99.2.1")
    agg2 = add_dev(22, "汇聚交换机2", "aggregation", "core_network", "l3_switch", "10.99.2.2")
    add_c(agg1, "XGE1", agg2, "XGE1", "stack", "10GE")
    add_c(c1, "XGE3", agg1, "XGE2", "core_uplink", "10GE")
    add_c(c2, "XGE3", agg2, "XGE2", "core_uplink", "10GE")

    # 4 servers
    srvs = [
        add_dev(30 + i, f"SRV-{i + 1:02d}", "resource_pool", "server_pool", "server", f"10.99.10.{11 + i}", cluster_name="HCI-POOL-01")
        for i in range(4)
    ]
    for i, s in enumerate(srvs):
        s.interfaces = [
            InterfaceInfo(id=100 + i * 3, name="GE1", if_type="1000base-t", speed_kbps=1_000_000),
            InterfaceInfo(id=101 + i * 3, name="GE2", if_type="1000base-t", speed_kbps=1_000_000),
            InterfaceInfo(id=102 + i * 3, name="XGE1", if_type="10gbase-x-sfpp", speed_kbps=10_000_000),
        ]
        add_c(c1, f"GE{i + 1}", s, "GE1", "management", "GE")
        add_c(c2, f"GE{i + 1}", s, "GE2", "management", "GE")

    # 4 security_ops appliances
    ops_specs = [
        ("入侵检测IDS", "soc", "tap_mirror", "SPAN镜像"),
        ("审计堡垒机", "bastion", "audit_log", "SSH/RDP审计"),
        ("日志审计平台", "service_monitor", "audit_log", "Syslog/SNMP"),
        ("安全态势感知", "nms", "audit_log", "NetFlow"),
    ]
    for i, (nm, ik, pl, pr) in enumerate(ops_specs):
        d = add_dev(40 + i, nm, "security_ops", "security_ops", ik, f"10.99.50.{11 + i}")
        target_c = c1 if i == 0 else c2
        add_c(target_c, f"GE{10 + i}", d, "GE1", pl, "GE", pr)

    # 6 access switches (2 per zone) & 18 terminals (6 per zone)
    zones = [("production", "生产", "plc"), ("office", "办公", "pc"), ("management", "管理", "pc")]
    term_id = 100
    for zi, (zkey, zcn, t_icon) in enumerate(zones):
        a1 = add_dev(50 + zi * 2, f"{zcn}接入1", "access", zkey, "l2_switch", f"10.99.20.{1 + zi * 2}")
        a2 = add_dev(51 + zi * 2, f"{zcn}接入2", "access", zkey, "l2_switch", f"10.99.20.{2 + zi * 2}")
        add_c(a1, "XGE1", a2, "XGE1", "stack", "10GE")
        add_c(agg1 if zi == 0 else agg2, f"XGE{3 + zi}", a1, "XGE2", "business", "10GE")
        add_c(agg1 if zi == 0 else agg2, f"XGE{6 + zi}", a2, "XGE2", "business", "10GE")
        if zi == 0:
            for si, s in enumerate(srvs):
                add_c(s, "XGE1", a1 if si % 2 == 0 else a2, f"XGE{3 + si}", "storage_front", "10GE")
        for ti in range(6):
            td = add_dev(term_id, f"{zcn}终端{ti + 1}", "terminal", zkey, t_icon, f"10.99.{30 + zi}.{101 + ti}")
            term_id += 1
            parent_a = a1 if ti < 3 else a2
            add_c(parent_a, f"GE{1 + ti}", td, "GE1", "business" if zkey != "management" else "management", "GE")

    return TopologyModel(
        site=SiteMeta(id=999, name="高密度合成测试站点", slug="synthetic-dense", project_name="合成高密度测试系统", doc_version="V1.0"),
        devices=devs,
        cables=cables,
        prefixes=[PrefixInfo(prefix="10.99.0.0/16", status="active", vlan_vid=10, vlan_name="Core")],
    )


def compute_pdf_page_fill_ratios(pdf_path: Path, out_prefix: Path) -> list[tuple[int, float, float, float, Path]]:
    """Rasterize every PDF page via pdftoppm (PPM) and compute non-white ink bounding-box fill ratio."""
    VERIFY_DIR.mkdir(parents=True, exist_ok=True)
    png_glob_prefix = out_prefix
    for old in png_glob_prefix.parent.glob(f"{png_glob_prefix.name}-*.png"):
        old.unlink()
    subprocess.run(
        ["pdftoppm", "-png", "-r", "150", str(pdf_path), str(png_glob_prefix)],
        check=True,
    )
    pngs = sorted(png_glob_prefix.parent.glob(f"{png_glob_prefix.name}-*.png"))

    ratios: list[tuple[int, float, float, float, Path]] = []
    with tempfile.TemporaryDirectory() as td:
        ppm_prefix = Path(td) / "p"
        subprocess.run(
            ["pdftoppm", "-r", "96", str(pdf_path), str(ppm_prefix)],
            check=True,
        )
        ppms = sorted(Path(td).glob("p-*.ppm"))
        for idx, (ppm, png) in enumerate(zip(ppms, pngs), 1):
            data = ppm.read_bytes()
            p = 0
            tokens: list[bytes] = []
            while len(tokens) < 4:
                if data[p:p + 1] == b"#":
                    while data[p:p + 1] != b"\n":
                        p += 1
                    p += 1
                    continue
                if data[p:p + 1] in b" \t\r\n":
                    p += 1
                    continue
                start = p
                while p < len(data) and data[p:p + 1] not in b" \t\r\n":
                    p += 1
                tokens.append(data[start:p])
            while data[p:p + 1] in b" \t\r\n":
                p += 1
            assert tokens[0] == b"P6", f"Unexpected PPM magic: {tokens[0]!r}"
            w, h = int(tokens[1]), int(tokens[2])
            rgb = data[p:]
            min_x, min_y = w, h
            max_x, max_y = -1, -1
            row_stride = w * 3
            for y in range(h):
                row = rgb[y * row_stride:(y + 1) * row_stride]
                if min(row) >= 245:
                    continue
                if y < min_y:
                    min_y = y
                if y > max_y:
                    max_y = y
                for x in range(w):
                    i = x * 3
                    if row[i] < 245 or row[i + 1] < 245 or row[i + 2] < 245:
                        if x < min_x:
                            min_x = x
                        if x > max_x:
                            max_x = x
            if max_x < min_x or max_y < min_y:
                ratios.append((idx, 0.0, 0.0, 0.0, png))
            else:
                fw = (max_x - min_x + 1) / w
                fh = (max_y - min_y + 1) / h
                ratios.append((idx, fw, fh, max(fw, fh), png))
    return ratios


def _rendered_logical_planes(drawio_xml: str) -> set[str]:
    root = ET.fromstring(drawio_xml)
    diag = root.find("./diagram[@id='logical-network']")
    assert diag is not None, "Missing logical-network diagram"
    planes: set[str] = set()
    for cell in diag.findall(".//mxCell[@edge='1']"):
        if cell.attrib.get("parent") != "1":
            continue
        if "source" not in cell.attrib or "target" not in cell.attrib:
            continue
        style = cell.attrib.get("style", "")
        is_dashed = "dashed=1" in style
        if "strokeColor=#000000" in style and "strokeWidth=5" in style:
            planes.add("stack")
        elif "strokeColor=#00B050" in style and is_dashed:
            planes.add("wireless")
        elif "strokeColor=#FF0000" in style:
            planes.add("management")
        elif "strokeColor=#7C3AED" in style:
            planes.add("tap_mirror")
        elif "strokeColor=#00AEEF" in style and is_dashed:
            planes.add("external_link")
        elif "strokeColor=#00AEEF" in style:
            planes.add("core_uplink")
        elif "strokeColor=#00B050" in style:
            planes.add("business")
    return planes


def _legend_logical_planes(drawio_xml: str) -> set[str]:
    root = ET.fromstring(drawio_xml)
    diag = root.find("./diagram[@id='logical-network']")
    assert diag is not None, "Missing logical-network diagram"
    leg: set[str] = set()
    for cell in diag.findall(".//mxCell"):
        cid = cell.attrib.get("id", "")
        if cid.startswith("leg_line_") and not cid.startswith("leg_line_lbl_"):
            leg.add(cid[len("leg_line_"):])
    return leg


def _parse_style(s: str) -> dict[str, str]:
    out: dict[str, str] = {}
    for p in (s or "").split(";"):
        if "=" in p:
            k, v = p.split("=", 1)
            out[k.strip()] = v.strip()
    return out


def _find_diagonal_edges(drawio_xml: str, diagram_id: str, skip_server_edges: bool = False) -> list[str]:
    root = ET.fromstring(drawio_xml)
    diag = root.find(f"./diagram[@id='{diagram_id}']")
    assert diag is not None, f"Missing diagram {diagram_id}"
    cells = diag.findall("./mxGraphModel/root/mxCell")
    by_id = {c.attrib["id"]: c for c in cells}

    def _rect(cid: str) -> tuple[float, float, float, float] | None:
        c = by_id.get(cid)
        if c is None:
            return None
        g = c.find("mxGeometry")
        if g is None:
            return None
        ox = oy = 0.0
        cur = c
        while cur.attrib.get("parent", "1") not in ("0", "1"):
            cur = by_id.get(cur.attrib["parent"])
            if cur is None:
                break
            pg = cur.find("mxGeometry")
            if pg is not None and pg.attrib.get("relative") != "1":
                ox += float(pg.attrib.get("x", 0))
                oy += float(pg.attrib.get("y", 0))
        return (
            ox + float(g.attrib.get("x", 0)),
            oy + float(g.attrib.get("y", 0)),
            float(g.attrib.get("width", 0)),
            float(g.attrib.get("height", 0)),
        )

    bad: list[str] = []
    for c in cells:
        if c.attrib.get("edge") != "1" or c.attrib.get("parent", "1") != "1":
            continue
        eid = c.attrib.get("id", "")
        if eid.startswith(("leg_", "pleg_", "sleg_", "rleg_")):
            continue
        src, dst = c.attrib.get("source", ""), c.attrib.get("target", "")
        if skip_server_edges and (src.startswith("srv_") or dst.startswith("srv_")):
            continue
        sr, dr = _rect(src), _rect(dst)
        if not sr or not dr:
            continue
        st = _parse_style(c.attrib.get("style", ""))
        p0 = (sr[0] + sr[2] * float(st.get("exitX", 0.5)), sr[1] + sr[3] * float(st.get("exitY", 0.5)))
        p1 = (dr[0] + dr[2] * float(st.get("entryX", 0.5)), dr[1] + dr[3] * float(st.get("entryY", 0.5)))
        g = c.find("mxGeometry")
        wpts: list[tuple[float, float]] = []
        arr = g.find("Array[@as='points']") if g is not None else None
        if arr is not None:
            wpts = [(float(pt.attrib["x"]), float(pt.attrib["y"])) for pt in arr.findall("mxPoint")]
        poly = [p0, *wpts, p1]
        for a, b in zip(poly, poly[1:]):
            if abs(a[0] - b[0]) >= 0.5 and abs(a[1] - b[1]) >= 0.5:
                bad.append(f"{eid}({src}->{dst}): ({a[0]:.1f},{a[1]:.1f})->({b[0]:.1f},{b[1]:.1f})")
                break
    return bad


def _assert_firewall_outer_box_collapse(drawio_xml: str, model: TopologyModel, label: str) -> None:
    """Verify border firewalls collapse cross-box links onto `security_boundary` in logical diagram."""
    border_fws = [
        d for d in model.devices
        if not d.is_vm and d.net_layer == "security_boundary" and d.icon_key != "ot_firewall"
    ]
    if not border_fws:
        return
    root = ET.fromstring(drawio_xml)
    diag = root.find("./diagram[@id='logical-network']")
    assert diag is not None, "Missing logical-network diagram"
    edges = [
        c for c in diag.findall(".//mxCell[@edge='1']")
        if c.attrib.get("parent") == "1" and c.attrib.get("source") and c.attrib.get("target")
    ]
    cloud_edges = [c for c in edges if "external_cloud_virtual" in (c.attrib.get("source"), c.attrib.get("target"))]
    assert len(cloud_edges) == 1, f"{label}: expected 1 cloud edge, got {len(cloud_edges)}"
    assert cloud_edges[0].attrib.get("target") == "security_boundary", (
        f"{label}: expected cloud edge target='security_boundary', got {cloud_edges[0].attrib.get('target')}"
    )

    fw_cell_ids = {f"dev_{d.id}" for d in border_fws}
    cross_fw_edges = [
        f"{c.attrib.get('id')}:{c.attrib.get('source')}->{c.attrib.get('target')}"
        for c in edges
        if (c.attrib.get("source") in fw_cell_ids) ^ (c.attrib.get("target") in fw_cell_ids)
    ]
    assert not cross_fw_edges, f"{label}: cross-box edges directly touch border firewalls: {cross_fw_edges}"
    sec_down = [c for c in edges if c.attrib.get("source") == "security_boundary"]
    assert len(sec_down) >= 1, f"{label}: expected >=1 downstream trunk from security_boundary"
    print(f"[CHECK] {label} firewall outer-box collapse ({len(border_fws)} fw, {len(sec_down)} core trunks, 0 cross-box touches): PASS")


def _check_corner_styles(drawio_xml: str, expected_corner: str, label: str, failures: list[str]) -> None:
    root = ET.fromstring(drawio_xml)
    bad: list[str] = []
    for diag in root.findall("./diagram"):
        did = diag.attrib.get("id", "")
        if did == "rack-elevation":
            continue
        for cell in diag.findall("./mxGraphModel/root/mxCell[@edge='1']"):
            if cell.attrib.get("parent", "1") != "1":
                continue
            eid = cell.attrib.get("id", "")
            if eid.startswith(("leg_", "pleg_", "sleg_", "rleg_")):
                continue
            st = _parse_style(cell.attrib.get("style", ""))
            rnd = st.get("rounded", "")
            arc = st.get("arcSize", "")
            g = cell.find("mxGeometry")
            arr = g.find("Array[@as='points']") if g is not None else None
            has_bends = arr is not None and len(arr.findall("mxPoint")) > 0
            if expected_corner == "rounded":
                if rnd == "1" and arc != "8":
                    bad.append(f"{did}/{eid}: rounded=1 missing arcSize=8 (got {arc!r})")
                elif has_bends and not (rnd == "1" and arc == "8"):
                    bad.append(f"{did}/{eid}: bent edge expected rounded=1;arcSize=8 (got rounded={rnd!r}, arcSize={arc!r})")
            else:
                if rnd != "0":
                    bad.append(f"{did}/{eid}: expected rounded=0 (got rounded={rnd!r})")
    if bad:
        failures.append(f"{label} corner_style={expected_corner}: {len(bad)} bad edges: {bad[:5]}")
        print(f"[FAIL] {label} corner_style={expected_corner}: {bad[:5]}")
    else:
        print(f"[CHECK] {label} corner_style={expected_corner}: PASS")


def test_synthetic_matrix() -> None:
    failures: list[str] = []
    for name, syn_model, is_dense in [
        ("synthetic-flat", build_synthetic_flat_topology(), False),
        ("synthetic-dense", build_synthetic_dense_topology(), True),
    ]:
        for lang in ("zh", "en"):
            for rm in ("straight", "orthogonal"):
                for cs in ("rounded", "sharp"):
                    for dense_lbl in (False, True):
                        tag = f"{lang}+{rm}+{cs}+{'dense' if dense_lbl else 'default'}"
                        syn_opts = DiagramOptions(
                            diagrams=["logical", "physical", "security", "rack"] if syn_model.racks else ["logical", "physical", "security"],
                            routing_mode=rm,
                            corner_style=cs,
                            show_ip=dense_lbl,
                            show_bandwidth=dense_lbl,
                            show_protocol=True,
                            language=lang,
                        )
                        syn_res = generate_drawio(syn_model, syn_opts)
                        assert syn_res.appendix_markdown.strip(), f"{name} [{tag}]: empty appendix_markdown"
                        if lang == "en":
                            assert "Network_Architecture" in syn_res.filename, f"Expected EN filename, got {syn_res.filename}"
                        else:
                            assert "网络架构图" in syn_res.filename, f"Expected ZH filename, got {syn_res.filename}"
                        syn_probs = audit_drawio_layout(syn_res.drawio_xml)
                        print(f"[AUDIT] {name} [{tag}]: {len(syn_probs)} problems")
                        for p in syn_probs[:12]:
                            print(f"   [{p.page}] {p.kind}: {p.message}")
                        _check_corner_styles(syn_res.drawio_xml, cs, f"{name} [{tag}]", failures)
                        rendered_planes = _rendered_logical_planes(syn_res.drawio_xml)
                        legend_planes = _legend_logical_planes(syn_res.drawio_xml)
                        assert not (rendered_planes - legend_planes), (
                            f"{name} [{tag}] missing legend planes: {rendered_planes - legend_planes}"
                        )
                        if not dense_lbl and cs == "rounded":
                            _assert_firewall_outer_box_collapse(syn_res.drawio_xml, syn_model, f"{name}[{tag}]")
                        if is_dense:
                            sroot = ET.fromstring(syn_res.drawio_xml)
                            log_diag = sroot.find("./diagram[@id='logical-network']")
                            assert log_diag is not None, "Missing logical diagram in synthetic test"
                            term_edges = [
                                c for c in log_diag.findall(".//mxCell[@edge='1']")
                                if c.attrib.get("parent") == "1" and any(
                                    (c.attrib.get("source") == f"dev_{tid}" or c.attrib.get("target") == f"dev_{tid}")
                                    for tid in range(100, 118)
                                )
                            ]
                            assert len(term_edges) == 0, (
                                f"Expected outer-box collapse on dense terminal zones, got {len(term_edges)} terminal edges!"
                            )
                        if rm == "orthogonal":
                            for did, skip_srv in [("logical-network", False), ("security-architecture", False), ("physical-network", True)]:
                                diags = _find_diagonal_edges(syn_res.drawio_xml, did, skip_server_edges=skip_srv)
                                if diags:
                                    failures.append(f"{name} [{tag}] {did}: {len(diags)} diagonal edges: {diags[:5]}")
                                    print(f"[FAIL] {name} [{tag}] {did}: {len(diags)} diagonal edges: {diags[:8]}")
                                else:
                                    print(f"[CHECK] {name} [{tag}] {did}: 0 diagonal edges PASS")
                        if syn_probs:
                            failures.append(f"{name} [{tag}]: {len(syn_probs)} problems")

    if failures:
        raise AssertionError("Synthetic layout audit failed:\n  " + "\n  ".join(failures))


def test_live_layout_audits() -> None:
    url = os.environ.get("NETBOX_URL", "http://127.0.0.1:8000")
    token = os.environ.get("NETBOX_TOKEN", "")
    failures: list[str] = []

    mode_matrix = [
        (lang, rm, cs, dense)
        for lang in ("zh", "en")
        for rm in ("straight", "orthogonal")
        for cs in ("rounded", "sharp")
        for dense in (False, True)
    ]

    env_sites = [s.strip() for s in os.environ.get("NETBOX_TEST_SITES", "").split(",") if s.strip()]
    if env_sites:
        site_slugs = env_sites
    else:
        api = NetBoxAPIClient(url, token)
        site_slugs = [s["slug"] for s in api.list_all("dcim/sites/", {"ordering": "id"}) if s.get("slug")]

    prefixes_by_site: dict[str, set[str]] = {}
    multi_u_count = 0

    for slug in site_slugs:
        model = collect_from_api(url, token, site_slug=slug)

        for d in model.devices:
            if not d.is_vm and d.u_height >= 2.0:
                multi_u_count += 1
                print(f"[CHECK] {slug} CLI u_height {d.name}={d.u_height}U: PASS")

        pfxs = [p.prefix for p in model.prefixes]
        assert pfxs, f"Expected non-empty prefixes for {slug}"
        prefixes_by_site[slug] = set(pfxs)
        print(f"[CHECK] {slug} CLI prefixes ({len(pfxs)}): {pfxs} PASS")

        for lang, rm, cs, dense in mode_matrix:
            mode = f"{lang}+{rm}+{cs}+{'dense' if dense else 'default'}"
            opts = DiagramOptions(
                routing_mode=rm,
                corner_style=cs,
                show_ip=dense,
                show_bandwidth=dense,
                show_protocol=True,
                language=lang,
            )
            res = generate_drawio(model, opts)
            probs = audit_drawio_layout(res.drawio_xml)
            print(f"[AUDIT] {slug} merged [{mode}]: {len(probs)} problems")
            for p in probs[:12]:
                print(f"   [{p.page}] {p.kind}: {p.message}")
            if probs:
                failures.append(f"{slug} merged [{mode}]: {len(probs)} problems")

            _check_corner_styles(res.drawio_xml, cs, f"{slug} merged [{mode}]", failures)

            rendered_planes = _rendered_logical_planes(res.drawio_xml)
            legend_planes = _legend_logical_planes(res.drawio_xml)
            missing = rendered_planes - legend_planes
            assert not missing, (
                f"{slug} [{mode}] logical legend missing planes: {sorted(missing)} "
                f"(rendered={sorted(rendered_planes)}, legend={sorted(legend_planes)})"
            )
            if any(c.link_plane == "wireless" for c in model.cables):
                assert "wireless" in legend_planes, f"{slug} legend must include wireless, got {sorted(legend_planes)}"
            if not dense and cs == "rounded":
                print(f"[CHECK] {slug} logical legend completeness ({len(rendered_planes)}/{len(legend_planes)}): {sorted(legend_planes)} PASS")
                _assert_firewall_outer_box_collapse(res.drawio_xml, model, slug)

            if rm == "orthogonal":
                for did, skip_srv in [("logical-network", False), ("security-architecture", False), ("physical-network", True)]:
                    diags = _find_diagonal_edges(res.drawio_xml, did, skip_server_edges=skip_srv)
                    if diags:
                        failures.append(f"{slug} [{mode}] {did}: {len(diags)} diagonal edges: {diags[:5]}")
                        print(f"[FAIL] {slug} [{mode}] {did}: {len(diags)} diagonal edges: {diags[:8]}")
                    else:
                        print(f"[CHECK] {slug} [{mode}] {did}: 0 diagonal edges PASS")

            if cs == "rounded":
                for kind in ("logical", "physical", "security"):
                    s_opts = DiagramOptions(**{**opts.__dict__, "diagrams": [kind]})
                    s_res = generate_drawio(model, s_opts)
                    sp = audit_drawio_layout(s_res.drawio_xml)
                    print(f"[AUDIT] {slug} split:{kind} [{mode}]: {len(sp)} problems")
                    if sp:
                        for p in sp[:8]:
                            print(f"   [{p.page}] {p.kind}: {p.message}")
                        failures.append(f"{slug} split:{kind} [{mode}]: {len(sp)} problems")

    if len(prefixes_by_site) >= 2:
        slug_list = list(prefixes_by_site.keys())
        for i in range(len(slug_list)):
            for j in range(i + 1, len(slug_list)):
                s1, s2 = slug_list[i], slug_list[j]
                overlap = prefixes_by_site[s1] & prefixes_by_site[s2]
                assert not overlap, f"Cross-site prefix leakage between {s1} and {s2}: {overlap}"
        print(f"[CHECK] Cross-site prefix isolation across {slug_list}: PASS")
    if site_slugs:
        assert multi_u_count >= 1, "Expected at least one >=2U device from device-type u_height preload"

    if failures:
        raise AssertionError("Live layout audit failed:\n  " + "\n  ".join(failures))


def test_pdf_fill_ratios() -> None:
    VERIFY_DIR.mkdir(parents=True, exist_ok=True)
    pdfs: list[tuple[str, Path]] = []
    for idx, p in enumerate(sorted(list(OUTPUT_DIR.glob("*_网络架构图_V1.0.pdf")) + list(OUTPUT_DIR.glob("*_Network_Architecture_V1.0.pdf"))), 1):
        pdfs.append((f"cli_site{idx}", p))
    for pat in ("web_*.pdf", "dense_*.pdf", "ortho_*.pdf", "ortho_dense_*.pdf"):
        for p in sorted(VERIFY_DIR.glob(pat)):
            if (p.stem, p) not in pdfs:
                pdfs.append((p.stem, p))

    failures: list[str] = []
    for tag, pdf_path in pdfs:
        ratios = compute_pdf_page_fill_ratios(pdf_path, VERIFY_DIR / tag)
        print(f"[PDF] {tag} ({pdf_path.name}): {len(ratios)} pages")
        for pno, fw, fh, fmax, png in ratios:
            status = "PASS" if fmax >= 0.68 else "FAIL"
            print(f"   page {pno}: fill_w={fw:.3f} fill_h={fh:.3f} max={fmax:.3f} [{status}] -> {png}")
            if fmax < 0.68:
                failures.append(f"{tag} page {pno}: max fill {fmax:.3f} < 0.68")
    if failures:
        raise AssertionError("PDF fill ratio check failed:\n  " + "\n  ".join(failures))


def main() -> int:
    for stream in (sys.stdout, sys.stderr):
        reconf = getattr(stream, "reconfigure", None)
        if callable(reconf):
            try:
                reconf(encoding="utf-8", errors="replace")
            except Exception:
                pass
    default_mode = "all" if os.environ.get("NETBOX_TOKEN") else "synthetic"
    mode = sys.argv[1] if len(sys.argv) > 1 else default_mode
    if mode in ("synthetic", "all", "layout"):
        test_synthetic_matrix()
    if mode in ("all", "layout"):
        test_live_layout_audits()
    if mode in ("all", "pdf"):
        test_pdf_fill_ratios()
    print("ALL TESTS PASSED")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
