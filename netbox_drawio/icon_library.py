"""Loads built-in vector icon library directly from `network_icons.drawio`.

Preserves built-in Draw.io network stencil shapes, Rack shapes, and composite industrial/platform groups.
"""

from __future__ import annotations

import copy
import functools
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Optional
import xml.etree.ElementTree as ET

ASSETS_DIR = Path(__file__).resolve().parent / "assets"
DEFAULT_ICON_LIB_PATH = ASSETS_DIR / "network_icons.drawio"

DEVICE_LABEL_FONT_SIZE = 11

# Canonical icon key -> mxCell id in network_icons.drawio
ICON_CELL_MAP: dict[str, str] = {
    # Network topology
    "l2_switch": "id6",
    "l3_switch": "id7",
    "router": "id8",
    "firewall": "id9",
    "cloud": "id14",
    # Server & endpoints
    "server": "id18",
    "pc": "YFBNms2WWdXn2JwEueq--1",
    "mobile": "icon_mobile",
    "tablet": "icon_tablet",
    "ap": "icon_ap",
    "ac": "icon_ac",
    # Physical rack devices
    "rack_server_1u": "id25",
    "rack_switch": "id26",
    "rack_patch_24": "id27",
    "rack_patch_48": "id28",
    # Shop-floor built-in shapes
    "industrial_switch": "icon_shop_industrial_switch",
    "industrial_gateway": "icon_shop_gateway",
    "ot_firewall": "icon_shop_ot_firewall",
    "camera": "icon_shop_camera",
    "nvr": "icon_shop_nvr",
    "ups": "icon_shop_ups",
    # Shop-floor composite groups
    "plc": "icon_shop_plc",
    "remote_io": "icon_shop_remote_io",
    "hmi": "icon_shop_hmi",
    "ipc": "icon_shop_ipc",
    "edge": "icon_shop_edge",
    "serial_server": "icon_shop_serial",
    "rfid": "icon_shop_rfid",
    "barcode": "icon_shop_barcode",
    "sensor": "icon_shop_sensor",
    "robot": "icon_shop_robot",
    "agv": "icon_shop_agv",
    "cnc": "icon_shop_cnc",
    "cpe_5g": "icon_shop_5g_cpe",
    # Logical / platform composite groups
    "vm": "icon_logic_vm",
    "k8s": "icon_logic_k8s",
    "docker": "icon_logic_docker",
    "web": "icon_logic_web",
    "app": "icon_logic_app",
    "database": "icon_db_alt_office_db",
    "redis": "icon_logic_redis",
    "file_storage": "icon_logic_file_storage",
    "nms": "icon_logic_nms",
    "soc": "icon_soc_alt_server_soc",
    "bastion": "icon_logic_ops",
    "service_monitor": "icon_logic_service_monitor",
    "external_access": "icon_logic_external",
    "zone_icon": "icon_logic_zone",
}


@dataclass
class IconTemplate:
    key: str
    source_id: str
    is_group: bool
    width: float
    height: float
    default_label: str
    root_cell: ET.Element
    children: list[ET.Element] = field(default_factory=list)


def _parse_style(style: str) -> dict[str, str]:
    out: dict[str, str] = {}
    for part in (style or "").split(";"):
        if not part:
            continue
        if "=" in part:
            k, v = part.split("=", 1)
            out[k] = v
        else:
            out[part] = ""
    return out


def _format_style(d: dict[str, str]) -> str:
    parts = []
    for k, v in d.items():
        if v == "":
            parts.append(k)
        else:
            parts.append(f"{k}={v}")
    return ";".join(parts) + ";"


def _merge_style(base: str, overrides: Optional[dict[str, str]] = None) -> str:
    d = _parse_style(base)
    if "fontFamily" not in d:
        d["fontFamily"] = "Microsoft YaHei"
    if overrides:
        for k, v in overrides.items():
            if v is None:
                d.pop(k, None)
            else:
                d[k] = str(v)
    return _format_style(d)


def _fmt_num(val: float) -> str:
    if abs(val - round(val)) < 1e-3:
        return str(int(round(val)))
    return f"{val:.2f}".rstrip("0").rstrip(".")


def _has_token(text: str, token: str) -> bool:
    """Exact word-boundary match for ASCII tokens so 'ac' never matches 'sw-acc-01'."""
    tok = token.lower().strip()
    if not tok:
        return False
    if any(ord(ch) > 127 for ch in tok):
        return tok in text
    return bool(re.search(rf"(?<![a-z0-9]){re.escape(tok)}(?![a-z0-9])", text))


def _matches_any(text: str, keywords: tuple[str, ...]) -> bool:
    return any(_has_token(text, kw) for kw in keywords)


class IconLibrary:
    def __init__(self, path: Path = DEFAULT_ICON_LIB_PATH):
        self.path = path
        self.templates: dict[str, IconTemplate] = {}
        self._load()

    def _load(self) -> None:
        tree = ET.parse(self.path)
        mgm = tree.find(".//mxGraphModel")
        if mgm is None:
            raise ValueError(f"Invalid drawio icon library: {self.path}")
        cells = mgm.findall("./root/mxCell")
        by_id: dict[str, ET.Element] = {}
        by_parent: dict[str, list[ET.Element]] = {}
        for c in cells:
            cid = c.attrib.get("id", "")
            by_id[cid] = c
            by_parent.setdefault(c.attrib.get("parent", ""), []).append(c)

        for key, src_id in ICON_CELL_MAP.items():
            cell = by_id.get(src_id)
            if cell is None:
                continue
            geom = cell.find("mxGeometry")
            w = float(geom.attrib.get("width", "70")) if geom is not None else 70.0
            h = float(geom.attrib.get("height", "70")) if geom is not None else 70.0
            kids = by_parent.get(src_id, [])
            default_label = cell.attrib.get("value", "")
            if kids and not default_label:
                for k in kids:
                    if k.attrib.get("id", "").endswith("_label"):
                        default_label = k.attrib.get("value", "")
                        break
            self.templates[key] = IconTemplate(
                key=key,
                source_id=src_id,
                is_group=bool(kids),
                width=w,
                height=h,
                default_label=default_label,
                root_cell=copy.deepcopy(cell),
                children=[copy.deepcopy(k) for k in kids],
            )

    def get(self, key: str) -> IconTemplate:
        if key in self.templates:
            return self.templates[key]
        return self.templates["server"]

    def place_icon(
        self,
        root: ET.Element,
        icon_key: str,
        cell_id: str,
        x: float,
        y: float,
        label: Optional[str] = None,
        width: Optional[float] = None,
        height: Optional[float] = None,
        parent: str = "1",
        style_overrides: Optional[dict[str, str]] = None,
        label_font_size: Optional[int] = None,
        min_label_width: Optional[float] = None,
    ) -> tuple[float, float]:
        """Clone a built-in standard icon into `root` and return actual (w, h)."""
        tpl = self.get(icon_key)
        target_w = width if width is not None else tpl.width
        target_h = height if height is not None else tpl.height
        sx = target_w / tpl.width if tpl.width else 1.0
        sy = target_h / tpl.height if tpl.height else 1.0
        final_fs = max(9, label_font_size if label_font_size is not None else DEVICE_LABEL_FONT_SIZE)

        if not tpl.is_group:
            el = copy.deepcopy(tpl.root_cell)
            el.attrib["id"] = cell_id
            el.attrib["parent"] = parent
            if label is not None:
                el.attrib["value"] = label
            ov: dict[str, str] = {
                "fontSize": str(final_fs),
                "fontColor": "#111827",
                "fontFamily": "Microsoft YaHei",
            }
            if (label or "") != "":
                ov.setdefault("labelBackgroundColor", "#FFFFFF")
                if "labelPosition" not in (style_overrides or {}):
                    ov.setdefault("spacingTop", "3")
            if style_overrides:
                ov.update({k: str(v) for k, v in style_overrides.items() if v is not None})
            el.attrib["style"] = _merge_style(el.attrib.get("style", ""), ov)
            geom = el.find("mxGeometry")
            if geom is None:
                geom = ET.SubElement(el, "mxGeometry", {"as": "geometry"})
            geom.attrib["x"] = _fmt_num(x)
            geom.attrib["y"] = _fmt_num(y)
            geom.attrib["width"] = _fmt_num(target_w)
            geom.attrib["height"] = _fmt_num(target_h)
            root.append(el)
            return target_w, target_h

        orig_label_y: Optional[float] = None
        orig_body_bottom = 0.0
        for k in tpl.children:
            cid = k.attrib.get("id", "")
            kg = k.find("mxGeometry")
            if kg is None:
                continue
            cy = float(kg.attrib.get("y", "0")) if "y" in kg.attrib else 0.0
            ch = float(kg.attrib.get("height", "0")) if "height" in kg.attrib else 0.0
            if cid.endswith("_label"):
                orig_label_y = cy
            else:
                orig_body_bottom = max(orig_body_bottom, cy + ch)

        body_ref = orig_body_bottom if orig_body_bottom > 0 else (orig_label_y or tpl.height)
        grp_sy = sy
        if orig_label_y is not None and body_ref > 0:
            desired_body_h = max(24.0, target_h - 28.0)
            if orig_body_bottom * sy > desired_body_h:
                grp_sy = desired_body_h / body_ref

        grp = copy.deepcopy(tpl.root_cell)
        grp.attrib["id"] = cell_id
        grp.attrib["parent"] = parent
        grp.attrib["value"] = ""
        grp.attrib["style"] = _merge_style(grp.attrib.get("style", ""), style_overrides)
        g_geom = grp.find("mxGeometry")
        if g_geom is None:
            g_geom = ET.SubElement(grp, "mxGeometry", {"as": "geometry"})
        g_geom.attrib["x"] = _fmt_num(x)
        g_geom.attrib["y"] = _fmt_num(y)
        g_geom.attrib["width"] = _fmt_num(target_w)
        g_geom.attrib["height"] = _fmt_num(target_h)
        root.append(grp)

        id_map = {tpl.source_id: cell_id}
        for k in tpl.children:
            old_id = k.attrib.get("id", "")
            id_map[old_id] = f"{cell_id}__{old_id}"

        scaled_body_bottom = 0.0
        for k in tpl.children:
            if k.attrib.get("id", "").endswith("_label"):
                continue
            kg = k.find("mxGeometry")
            if kg is not None:
                cy = float(kg.attrib.get("y", "0")) if "y" in kg.attrib else 0.0
                ch = float(kg.attrib.get("height", "0")) if "height" in kg.attrib else 0.0
                scaled_body_bottom = max(scaled_body_bottom, (cy + ch) * grp_sy)
        if orig_label_y is not None and scaled_body_bottom < orig_label_y * grp_sy * 0.72:
            scaled_body_bottom = orig_label_y * grp_sy

        for k in tpl.children:
            child_cell = copy.deepcopy(k)
            old_id = child_cell.attrib.get("id", "")
            child_cell.attrib["id"] = id_map[old_id]
            child_cell.attrib["parent"] = cell_id
            if "source" in child_cell.attrib and child_cell.attrib["source"] in id_map:
                child_cell.attrib["source"] = id_map[child_cell.attrib["source"]]
            if "target" in child_cell.attrib and child_cell.attrib["target"] in id_map:
                child_cell.attrib["target"] = id_map[child_cell.attrib["target"]]

            is_label_child = old_id.endswith("_label")
            if is_label_child and label is not None:
                child_cell.attrib["value"] = label

            child_geom = child_cell.find("mxGeometry")
            if child_geom is not None:
                if is_label_child:
                    lbl_text = child_cell.attrib.get("value", "")
                    has_br = "<br>" in lbl_text or "\n" in lbl_text
                    lbl_h = 30.0 if has_br else 24.0
                    desired_w = max(target_w + 24.0, 96.0, float(min_label_width or 0.0))
                    child_geom.attrib["x"] = _fmt_num((target_w - desired_w) / 2.0)
                    child_geom.attrib["y"] = _fmt_num(scaled_body_bottom + 4.0)
                    child_geom.attrib["width"] = _fmt_num(desired_w)
                    child_geom.attrib["height"] = _fmt_num(lbl_h)
                    lbl_ov: dict[str, str] = {
                        "verticalAlign": "top",
                        "align": "center",
                        "fontSize": str(final_fs),
                        "fontColor": "#111827",
                        "fontFamily": str((style_overrides or {}).get("fontFamily") or "Microsoft YaHei"),
                        "spacingTop": "0",
                    }
                    child_cell.attrib["style"] = _merge_style(child_cell.attrib.get("style", ""), lbl_ov)
                else:
                    if "x" in child_geom.attrib:
                        child_geom.attrib["x"] = _fmt_num(float(child_geom.attrib["x"]) * sx)
                    if "y" in child_geom.attrib:
                        child_geom.attrib["y"] = _fmt_num(float(child_geom.attrib["y"]) * grp_sy)
                    if "width" in child_geom.attrib:
                        child_geom.attrib["width"] = _fmt_num(float(child_geom.attrib["width"]) * sx)
                    if "height" in child_geom.attrib:
                        child_geom.attrib["height"] = _fmt_num(float(child_geom.attrib["height"]) * grp_sy)
                    for pt in child_geom.findall(".//mxPoint"):
                        if "x" in pt.attrib:
                            pt.attrib["x"] = _fmt_num(float(pt.attrib["x"]) * sx)
                        if "y" in pt.attrib:
                            pt.attrib["y"] = _fmt_num(float(pt.attrib["y"]) * grp_sy)
                    st_d = _parse_style(child_cell.attrib.get("style", ""))
                    if "fontSize" in st_d:
                        try:
                            fs = max(9, int(round(float(st_d["fontSize"]) * min(sx, 1.0))))
                            st_d["fontSize"] = str(fs)
                            child_cell.attrib["style"] = _format_style(st_d)
                        except ValueError:
                            pass
            root.append(child_cell)

        return target_w, target_h


@functools.lru_cache(maxsize=4)
def get_icon_library(path: Optional[str] = None) -> IconLibrary:
    return IconLibrary(Path(path) if path else DEFAULT_ICON_LIB_PATH)


ROLE_TO_ICON: dict[str, str] = {
    "firewall": "firewall",
    "security-firewall": "firewall",
    "border-firewall": "firewall",
    "industrial-firewall": "ot_firewall",
    "ot-firewall": "ot_firewall",
    "gap": "ot_firewall",
    "core-router": "router",
    "router": "router",
    "core-switch": "l3_switch",
    "aggregation-switch": "l3_switch",
    "distribution-switch": "l3_switch",
    "l3-switch": "l3_switch",
    "ge-switch": "l3_switch",
    "access-switch": "l2_switch",
    "l2-switch": "l2_switch",
    "10ge-switch": "l2_switch",
    "storage-switch": "l2_switch",
    "industrial-switch": "industrial_switch",
    "industrial-gateway": "industrial_gateway",
    "server": "server",
    "hypervisor": "server",
    "storage": "file_storage",
    "file-storage": "file_storage",
    "cloud": "cloud",
    "external": "cloud",
    "wireless-ap": "ap",
    "ap": "ap",
    "wireless-ac": "ac",
    "ac": "ac",
    "pc": "pc",
    "workstation": "pc",
    "terminal": "pc",
    "mobile": "mobile",
    "tablet": "tablet",
    "plc": "plc",
    "hmi": "hmi",
    "ipc": "ipc",
    "edge": "edge",
    "remote-io": "remote_io",
    "serial-server": "serial_server",
    "rfid": "rfid",
    "barcode": "barcode",
    "sensor": "sensor",
    "robot": "robot",
    "agv": "agv",
    "cnc": "cnc",
    "5g-cpe": "cpe_5g",
    "camera": "camera",
    "nvr": "nvr",
    "ups": "ups",
    "vm": "vm",
    "k8s": "k8s",
    "docker": "docker",
    "web": "web",
    "app": "app",
    "database": "database",
    "redis": "redis",
    "cache": "redis",
    "nms": "nms",
    "soc": "soc",
    "ids": "soc",
    "ips": "soc",
    "bastion": "bastion",
    "audit": "bastion",
    "service-monitor": "service_monitor",
    "log-audit": "service_monitor",
}


def infer_icon_key(
    role_slug: str = "",
    role_name: str = "",
    device_name: str = "",
    is_vm: bool = False,
    custom_icon: str = "",
) -> str:
    if custom_icon and custom_icon in ICON_CELL_MAP:
        return custom_icon
    slug = (role_slug or "").strip().lower()
    if slug in ROLE_TO_ICON:
        return ROLE_TO_ICON[slug]

    combined = f"{slug} {role_name} {device_name}".lower()
    keyword_rules: list[tuple[tuple[str, ...], str]] = [
        (("网闸", "工业防火墙", "ot-fw", "ot_fw", "ind-fw", "otfw"), "ot_firewall"),
        (("firewall", "防火墙", "fw"), "firewall"),
        (("router", "路由器", "路由", "rtr"), "router"),
        (("工业交换", "ind-sw", "industrial-switch", "industrial"), "industrial_switch"),
        (("工业网关", "gateway"), "industrial_gateway"),
        (("核心交换", "汇聚交换", "三层", "core-sw", "agg-sw", "dist-sw", "sw-core", "sw-agg", "l3"), "l3_switch"),
        (("接入交换", "二层", "acc-sw", "sw-acc", "l2", "10ge交换", "switch", "交换机"), "l2_switch"),
        (("无线ac", "ac控制器", "wireless-ac", "wlan-ac", "ac"), "ac"),
        (("无线ap", "wireless-ap", "wifi", "ap"), "ap"),
        (("plc",), "plc"),
        (("hmi", "触摸屏"), "hmi"),
        (("ipc", "工控机"), "ipc"),
        (("agv", "小车", "堆垛机"), "agv"),
        (("robot", "机器人"), "robot"),
        (("rfid",), "rfid"),
        (("扫码", "barcode"), "barcode"),
        (("sensor", "传感器"), "sensor"),
        (("cnc",), "cnc"),
        (("串口", "serial", "rs485"), "serial_server"),
        (("边缘", "edge"), "edge"),
        (("5g", "cpe"), "cpe_5g"),
        (("摄像头", "camera"), "camera"),
        (("nvr", "视频存储"), "nvr"),
        (("ups",), "ups"),
        (("堡垒机", "bastion", "审计系统"), "bastion"),
        (("soc", "ids", "ips", "入侵", "安全监控", "主机防护"), "soc"),
        (("网管", "nms", "监管平台"), "nms"),
        (("监控", "日志", "漏扫", "monitor"), "service_monitor"),
        (("k8s", "kubernetes"), "k8s"),
        (("docker", "容器"), "docker"),
        (("redis", "缓存", "cache"), "redis"),
        (("数据库", "mysql", "postgres", "postgresql", "oracle", "db", "srv-db"), "database"),
        (("web", "nginx", "wcs", "接口"), "web"),
        (("文件存储", "nas", "san", "nfs", "storage"), "file_storage"),
        (("app", "wms", "mes", "应用", "srv-app"), "app"),
        (("平板", "tablet", "pda", "移动"), "tablet"),
        (("手机", "mobile", "phone"), "mobile"),
        (("pc", "终端", "工作站", "工程师站"), "pc"),
        (("外网", "外部", "internet", "云", "cloud"), "cloud"),
    ]
    for kws, icon in keyword_rules:
        if _matches_any(combined, kws):
            return icon
    return "vm" if is_vm else "server"


def infer_net_layer(
    role_slug: str = "",
    role_name: str = "",
    device_name: str = "",
    icon_key: str = "",
    is_vm: bool = False,
    custom_layer: str = "",
) -> str:
    if custom_layer:
        return custom_layer
    if is_vm:
        return "resource_pool"
    slug = (role_slug or "").lower()
    combined = f"{slug} {role_name} {device_name}".lower()
    if icon_key == "cloud" or _matches_any(combined, ("external", "外网", "外部", "internet")):
        return "external"
    if icon_key in ("firewall", "ot_firewall") or _matches_any(combined, ("firewall", "防火墙", "网闸", "fw", "ot-fw", "ot_fw")):
        return "security_boundary"
    if icon_key in ("soc", "bastion", "nms", "service_monitor") or _matches_any(
        combined, ("soc", "ids", "ips", "堡垒", "审计", "漏扫", "网管")
    ):
        return "security_ops"
    if _matches_any(combined, ("agg", "aggregation", "dist", "distribution", "汇聚")):
        return "aggregation"
    if icon_key == "router" or _matches_any(combined, ("core", "核心", "rtr", "router", "ge-sw")):
        return "core"
    if icon_key in ("l2_switch", "industrial_switch") or _matches_any(
        combined, ("access", "接入", "10ge", "storage-sw", "sw-acc", "acc-sw")
    ):
        return "access"
    if icon_key in (
        "plc", "hmi", "ipc", "pc", "mobile", "tablet", "ap", "ac", "agv", "robot",
        "rfid", "barcode", "sensor", "cnc", "remote_io", "serial_server", "camera", "cpe_5g"
    ):
        return "terminal"
    return "resource_pool"


def infer_security_zone(
    device_name: str = "",
    tenant_name: str = "",
    net_layer: str = "",
    icon_key: str = "",
    custom_zone: str = "",
) -> str:
    if custom_zone:
        return custom_zone
    combined = f"{tenant_name} {device_name}".lower()
    if net_layer == "external":
        return "external"
    if net_layer == "security_boundary":
        return "security_boundary"
    if net_layer == "security_ops":
        return "security_ops"
    if _matches_any(combined, ("dmz", "隔离")):
        return "dmz"
    if _matches_any(combined, ("生产", "prod", "production", "plc", "hmi", "ipc", "车间", "agv", "robot", "wcs", "wms")):
        return "production"
    if _matches_any(combined, ("办公", "office", "oa", "wifi", "无线ap", "ap")):
        return "office"
    if _matches_any(combined, ("管理", "mgmt", "management", "运维", "ops", "无线ac", "ac控制器", "ac")):
        return "management"
    if net_layer in ("core", "core_agg"):
        return "core_network"
    if net_layer == "resource_pool":
        return "server_pool"
    if icon_key in ("plc", "hmi", "ipc", "agv", "robot", "rfid", "barcode", "sensor", "cnc"):
        return "production"
    if icon_key in ("ap", "tablet", "mobile"):
        return "office"
    if icon_key == "ac":
        return "management"
    return "production"
