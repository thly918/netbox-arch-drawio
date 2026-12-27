"""Pure-Python domain models and network architecture diagram constants."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Optional

# ---------------------------------------------------------------------------
# Standard Vocabularies & Color Specs
# ---------------------------------------------------------------------------

NET_LAYER_CHOICES = [
    ("external", "外部网络"),
    ("security_boundary", "安全边界"),
    ("core", "核心层"),
    ("core_agg", "核心/汇聚（二层扁平）"),
    ("aggregation", "汇聚层"),
    ("access", "接入层"),
    ("resource_pool", "超融合/服务器资源池"),
    ("security_ops", "集中安全运维管理区"),
    ("terminal", "终端/现场设备"),
]

SECURITY_ZONE_CHOICES = [
    ("external", "外部网络"),
    ("security_boundary", "安全边界"),
    ("dmz", "DMZ隔离区"),
    ("core_network", "核心交换与边界区"),
    ("server_pool", "服务器与业务资源区"),
    ("security_ops", "集中安全运维管理区"),
    ("production", "生产区"),
    ("office", "办公区"),
    ("management", "管理区"),
    ("wms_zone_a", "WMS业务作业域A"),
    ("wms_zone_b", "WMS业务作业域B"),
    ("wcs_zone_a", "WCS控制与设备终端区A"),
    ("wcs_zone_b", "WCS控制与设备终端区B"),
]

ZONE_STYLE_MAP: dict[str, dict[str, str]] = {
    "security_boundary": {"label": "安全边界", "vlabel": "安<br>全<br>边<br>界", "fill": "#FFF1F2", "stroke": "#DC2626"},
    "dmz": {"label": "DMZ隔离区", "vlabel": "D<br>M<br>Z<br>区", "fill": "#FFF7ED", "stroke": "#EA580C"},
    "core_network": {"label": "核心层", "vlabel": "核<br>心<br>层", "fill": "#EAF4FF", "stroke": "#1D70B8"},
    "server_pool": {"label": "服务器资源池", "vlabel": "资<br>源<br>池", "fill": "#F8FAFC", "stroke": "#64748B"},
    "security_ops": {"label": "集中安全运维管理区", "vlabel": "安<br>全<br>运<br>维", "fill": "#FFFBEB", "stroke": "#D97706"},
    "production": {"label": "生产区", "vlabel": "生<br>产<br>区", "fill": "#EFFAF1", "stroke": "#2E7D32"},
    "office": {"label": "办公区", "vlabel": "办<br>公<br>区", "fill": "#ECFEFF", "stroke": "#00838F"},
    "management": {"label": "管理区", "vlabel": "管<br>理<br>区", "fill": "#FFF8E1", "stroke": "#F57C00"},
    "wms_zone_a": {"label": "WMS业务作业域A", "vlabel": "作<br>业<br>域<br>A", "fill": "#EFF6FF", "stroke": "#1D70B8"},
    "wms_zone_b": {"label": "WMS业务作业域B", "vlabel": "作<br>业<br>域<br>B", "fill": "#EFF6FF", "stroke": "#1D70B8"},
    "wcs_zone_a": {"label": "WCS控制与设备终端区A", "vlabel": "终<br>端<br>区<br>A", "fill": "#F8FAFC", "stroke": "#334155"},
    "wcs_zone_b": {"label": "WCS控制与设备终端区B", "vlabel": "终<br>端<br>区<br>B", "fill": "#F8FAFC", "stroke": "#334155"},
}

LINK_PLANE_CHOICES = [
    ("core_uplink", "核心/上联链路（蓝实线）"),
    ("business", "业务/接入平面（逻辑绿 / 物理10GE黄）"),
    ("storage_front", "存储前端平面（物理10GE黑细实线）"),
    ("storage_back", "存储后端平面（物理10GE黑细实线）"),
    ("management", "管理平面（物理GE绿 / 逻辑红）"),
    ("bmc", "带外管理BMC平面（红实线）"),
    ("stack", "堆叠/HA链路（黑粗实线）"),
    ("external_link", "上联/下联外部网络（蓝虚线箭头）"),
    ("wireless", "无线链路（绿虚线）"),
    ("tap_mirror", "TAP/镜像审计链路（紫实线）"),
    ("audit_log", "管理/日志审计链路（棕橙实线）"),
]

HA_ROLE_CHOICES = [
    ("active", "主"),
    ("standby", "备"),
    ("ha_sync", "HA/状态同步"),
]

ROUTING_MODE_CHOICES = [
    ("straight", "简洁直连（层间直连 / 跨区正交，推荐）"),
    ("orthogonal", "正交折线（全图 90° 横平竖直总线）"),
]

CORNER_STYLE_CHOICES = [
    ("rounded", "轻圆角（rounded=1, arcSize=8，推荐）"),
    ("sharp", "90° 直角（rounded=0）"),
]

LAYER_BADGE_CHOICES = [
    ("L3", "L3"),
    ("L2", "L2"),
    ("core_agg", "核心/汇聚"),
    ("security", "安全边界"),
    ("none", "不显示"),
]

ICON_CHOICES = [
    ("l2_switch", "二层交换机 (L2)"),
    ("l3_switch", "三层交换机 (L3)"),
    ("router", "路由器"),
    ("firewall", "防火墙"),
    ("cloud", "外部网络/云"),
    ("server", "服务器"),
    ("pc", "PC/终端"),
    ("mobile", "手机/移动终端"),
    ("tablet", "平板/移动终端"),
    ("ap", "无线AP"),
    ("ac", "无线AC"),
    ("industrial_switch", "工业交换机"),
    ("industrial_gateway", "工业网关"),
    ("ot_firewall", "安全网闸/工业防火墙"),
    ("camera", "摄像头"),
    ("nvr", "视频存储"),
    ("ups", "UPS电源"),
    ("plc", "PLC控制器"),
    ("remote_io", "远程IO"),
    ("hmi", "HMI触摸屏"),
    ("ipc", "IPC工控机"),
    ("edge", "边缘计算"),
    ("serial_server", "串口服务器"),
    ("rfid", "RFID读写器"),
    ("barcode", "扫码器"),
    ("sensor", "传感器"),
    ("robot", "机器人"),
    ("agv", "AGV小车"),
    ("cnc", "CNC设备"),
    ("cpe_5g", "5G CPE"),
    ("vm", "虚拟机 VM"),
    ("k8s", "K8s集群"),
    ("docker", "Docker容器"),
    ("web", "Web服务"),
    ("app", "应用服务"),
    ("database", "数据库"),
    ("redis", "缓存"),
    ("file_storage", "文件存储"),
    ("nms", "网管平台"),
    ("soc", "安全监控 SOC"),
    ("bastion", "堡垒机"),
    ("service_monitor", "服务监控"),
    ("external_access", "外部访问"),
]


# ---------------------------------------------------------------------------
# Domain Data Classes
# ---------------------------------------------------------------------------

@dataclass
class InterfaceInfo:
    id: int
    name: str
    if_type: str = ""
    speed_kbps: Optional[int] = None
    mgmt_only: bool = False
    lag_name: str = ""
    vlan_vid: Optional[int] = None
    vlan_name: str = ""
    ip_addresses: list[str] = field(default_factory=list)
    description: str = ""

    @property
    def port_category(self) -> str:
        """Classify interface into physical port box category: mgmt / xge / ge."""
        low = (self.name or "").lower()
        t = (self.if_type or "").lower()
        if self.mgmt_only or any(k in low for k in ("mgmt", "bmc", "ilo", "idrac", "ipmi", "ibmc")):
            return "mgmt"
        if (self.speed_kbps and self.speed_kbps >= 10_000_000) or any(
            k in t for k in ("10g", "25g", "40g", "100g", "sfp+", "sfpp", "qsfp", "xfp")
        ) or any(k in low for k in ("xge", "10ge", "te", "sfp", "eth10g", "xg")):
            return "xge"
        return "ge"


@dataclass
class DeviceNode:
    id: int
    name: str
    role_slug: str = ""
    role_name: str = ""
    device_type: str = ""
    manufacturer: str = ""
    site_id: Optional[int] = None
    site_name: str = ""
    rack_id: Optional[int] = None
    rack_name: str = ""
    position: Optional[float] = None
    u_height: float = 1.0
    face: str = "front"
    primary_ip: str = ""
    status: str = "active"
    net_layer: str = ""
    security_zone: str = ""
    icon_key: str = ""
    layer_badge: str = ""
    app_desc: str = ""
    is_vm: bool = False
    cluster_name: str = ""
    services: list[str] = field(default_factory=list)
    interfaces: list[InterfaceInfo] = field(default_factory=list)
    netbox_url: str = ""

    @property
    def short_ip(self) -> str:
        if not self.primary_ip:
            return ""
        return self.primary_ip.split("/")[0]


@dataclass
class CableLink:
    id: int
    a_device_id: int
    a_device_name: str
    a_interface: str
    b_device_id: int
    b_device_name: str
    b_interface: str
    a_if_type: str = ""
    b_if_type: str = ""
    a_speed_kbps: Optional[int] = None
    b_speed_kbps: Optional[int] = None
    a_mgmt_only: bool = False
    b_mgmt_only: bool = False
    a_lag_name: str = ""
    b_lag_name: str = ""
    cable_type: str = ""
    status: str = "connected"
    color: str = ""
    label: str = ""
    link_plane: str = ""
    bandwidth: str = ""
    ha_role: str = ""
    bond_group: str = ""
    is_vpn: bool = False
    protocol: str = ""


@dataclass
class RackInfo:
    id: int
    name: str
    site_name: str = ""
    u_height: int = 42
    description: str = ""
    devices: list[DeviceNode] = field(default_factory=list)


@dataclass
class PrefixInfo:
    prefix: str
    status: str = "active"
    vlan_vid: Optional[int] = None
    vlan_name: str = ""
    vrf: str = ""
    site_name: str = ""
    description: str = ""


@dataclass
class VlanInfo:
    vid: int
    name: str
    status: str = "active"
    site_name: str = ""
    role: str = ""
    description: str = ""


@dataclass
class SiteMeta:
    id: Optional[int] = None
    name: str = "全部站点"
    slug: str = "all"
    project_name: str = ""
    doc_version: str = "V1.0"
    author: str = ""
    reviewer: str = ""
    revision_note: str = ""
    description: str = ""


@dataclass
class TopologyModel:
    site: SiteMeta
    devices: list[DeviceNode] = field(default_factory=list)
    cables: list[CableLink] = field(default_factory=list)
    racks: list[RackInfo] = field(default_factory=list)
    prefixes: list[PrefixInfo] = field(default_factory=list)
    vlans: list[VlanInfo] = field(default_factory=list)
    netbox_base_url: str = ""

    def device_by_id(self, dev_id: int) -> Optional[DeviceNode]:
        for d in self.devices:
            if d.id == dev_id and not d.is_vm:
                return d
        return None


@dataclass
class DiagramOptions:
    diagrams: list[str] = field(default_factory=lambda: ["logical", "physical", "security", "rack"])
    force_logical_tier: str = "auto"  # 'auto' | 'l2' | 'l3'
    routing_mode: str = "straight"  # 'straight' | 'orthogonal'
    corner_style: str = "rounded"  # 'rounded' | 'sharp'
    project_title: str = ""
    version: str = ""
    modified_date: str = ""
    author: str = ""
    reviewer: str = ""
    revision_note: str = ""
    show_ip: bool = False
    show_bandwidth: bool = False
    show_ports: bool = False
    show_protocol: bool = True
    language: str = "zh"  # 'zh' | 'en'


@dataclass
class ComplianceIssue:
    severity: str  # 'pass' | 'warning' | 'error'
    category: str
    rule_ref: str
    message: str
    details: list[str] = field(default_factory=list)
