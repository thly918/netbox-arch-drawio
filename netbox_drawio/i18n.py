"""Lightweight bilingual (Simplified Chinese / English) localization helpers.

Pure Python standard library — zero external dependencies.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Any, Optional

SUPPORTED_LANGS = ("zh", "en")
DEFAULT_LANG = "zh"

LANGUAGE_CHOICES = [
    ("zh", "中文 (Chinese)"),
    ("en", "English"),
]

FONT_STACK_ZH = (
    '"Microsoft YaHei", "PingFang SC", "Hiragino Sans GB", "Noto Sans CJK SC", '
    '"WenQuanYi Micro Hei", "Segoe UI", Arial, sans-serif'
)
FONT_STACK_EN = '"Segoe UI", "Helvetica Neue", Arial, "Noto Sans", sans-serif'


def normalize_lang(lang: Optional[str] = None, accept_language: Optional[str] = None) -> str:
    """Resolve requested language or HTTP Accept-Language header into 'zh' or 'en'."""
    if lang:
        low = str(lang).strip().lower().replace("_", "-")
        if low.startswith("en"):
            return "en"
        if low.startswith("zh"):
            return "zh"
    if accept_language:
        candidates: list[tuple[float, int, str]] = []
        for idx, part in enumerate(str(accept_language).split(",")):
            token = part.strip()
            if not token:
                continue
            tag, _, params = token.partition(";")
            tag_low = tag.strip().lower().replace("_", "-")
            q = 1.0
            for p in params.split(";"):
                p = p.strip().lower()
                if p.startswith("q="):
                    try:
                        q = float(p[2:])
                    except ValueError:
                        q = 0.0
            candidates.append((q, -idx, tag_low))
        candidates.sort(reverse=True)
        for q, _neg_idx, tag_low in candidates:
            if q <= 0:
                continue
            if tag_low.startswith("zh"):
                return "zh"
            if tag_low.startswith("en"):
                return "en"
    return DEFAULT_LANG


def get_lang(options_or_lang: Any) -> str:
    """Extract normalized language code from a DiagramOptions instance or string."""
    if options_or_lang is None:
        return DEFAULT_LANG
    if isinstance(options_or_lang, str):
        return normalize_lang(options_or_lang)
    return normalize_lang(getattr(options_or_lang, "language", None))


def css_font_stack(lang: str = "zh") -> str:
    return FONT_STACK_EN if normalize_lang(lang) == "en" else FONT_STACK_ZH


def drawio_font_family(lang: str = "zh") -> str:
    return "Segoe UI, Helvetica Neue, Arial, sans-serif" if normalize_lang(lang) == "en" else "Microsoft YaHei"


def html_lang_attr(lang: str = "zh") -> str:
    return "en" if normalize_lang(lang) == "en" else "zh-CN"


def format_date_now(lang: str = "zh") -> str:
    now = datetime.now(timezone(timedelta(hours=8)))
    if normalize_lang(lang) == "en":
        return now.strftime("%Y-%m-%d")
    return now.strftime("%Y年%m月%d日")


def site_display_name(site: Any, lang: str = "zh") -> str:
    norm = normalize_lang(lang)
    if getattr(site, "slug", "") == "all" and getattr(site, "name", "") in ("全部站点", "All Sites", ""):
        return "All Sites" if norm == "en" else "全部站点"
    return getattr(site, "name", "") or ("All Sites" if norm == "en" else "全部站点")


def join_sep(lang: str = "zh") -> str:
    return ", " if normalize_lang(lang) == "en" else "、"


def semicolon_sep(lang: str = "zh") -> str:
    return "; " if normalize_lang(lang) == "en" else "；"


def meta_sep(lang: str = "zh") -> str:
    return "  |  " if normalize_lang(lang) == "en" else "　"


def export_filename(base_name: str, kind: str, version: str, lang: str = "zh") -> str:
    """Return localized download/output filename for diagrams, SVGs, PDFs, and appendix."""
    norm = normalize_lang(lang)
    if norm == "en":
        mapping = {
            "merged": f"{base_name}_Network_Architecture_{version}.drawio",
            "logical": f"{base_name}_Logical_Network_{version}.drawio",
            "physical": f"{base_name}_Physical_Network_{version}.drawio",
            "security": f"{base_name}_Security_Architecture_{version}.drawio",
            "rack_svg": f"{base_name}_Rack_Elevation_{version}.svg",
            "pdf": f"{base_name}_Network_Architecture_{version}.pdf",
            "appendix_ext": ".appendix.md",
        }
    else:
        mapping = {
            "merged": f"{base_name}_网络架构图_{version}.drawio",
            "logical": f"{base_name}_逻辑网络图_{version}.drawio",
            "physical": f"{base_name}_物理网络图_{version}.drawio",
            "security": f"{base_name}_安全架构图_{version}.drawio",
            "rack_svg": f"{base_name}_机柜立面_{version}.svg",
            "pdf": f"{base_name}_网络架构图_{version}.pdf",
            "appendix_ext": ".附表.md",
        }
    return mapping[kind]


def single_rack_svg_filename(rack_name: str, u_height: int, lang: str = "zh") -> str:
    if normalize_lang(lang) == "en":
        return f"{rack_name}_Rack_Elevation_{u_height}U.svg"
    return f"{rack_name}_机柜立面_{u_height}U.svg"


# ---------------------------------------------------------------------------
# Zone Labels (Short vertical-safe tags for logical band boxes & full titles)
# ---------------------------------------------------------------------------

_ZONE_LABELS: dict[str, dict[str, tuple[str, str]]] = {
    "zh": {
        "security_boundary": ("安全边界", "安<br>全<br>边<br>界"),
        "ot_security_boundary": ("工业边界", "工<br>业<br>边<br>界"),
        "dmz": ("DMZ隔离区", "D<br>M<br>Z<br>区"),
        "core_network": ("核心层", "核<br>心<br>层"),
        "core_agg": ("核心/汇聚", "核<br>心<br>/<br>汇<br>聚"),
        "aggregation": ("汇聚层", "汇<br>聚<br>层"),
        "access": ("接入层", "接<br>入<br>层"),
        "server_pool": ("服务器资源池", "资<br>源<br>池"),
        "servers_short": ("服务器", "服<br>务<br>器"),
        "security_ops": ("集中安全运维管理区", "安<br>全<br>运<br>维"),
        "production": ("生产区", "生<br>产<br>区"),
        "office": ("办公区", "办<br>公<br>区"),
        "management": ("管理区", "管<br>理<br>区"),
        "wms_zone_a": ("WMS业务作业域A", "作<br>业<br>域<br>A"),
        "wms_zone_b": ("WMS业务作业域B", "作<br>业<br>域<br>B"),
        "wcs_zone_a": ("WCS控制与设备终端区A", "终<br>端<br>区<br>A"),
        "wcs_zone_b": ("WCS控制与设备终端区B", "终<br>端<br>区<br>B"),
    },
    "en": {
        "security_boundary": ("Security Boundary", "Sec<br>Bnd"),
        "ot_security_boundary": ("OT Boundary", "OT<br>Bnd"),
        "dmz": ("DMZ", "DMZ"),
        "core_network": ("Core Layer", "Core"),
        "core_agg": ("Core / Agg", "Core<br>Agg"),
        "aggregation": ("Aggregation", "Agg"),
        "access": ("Access Layer", "Acc"),
        "server_pool": ("Server Pool", "Pool"),
        "servers_short": ("Servers", "Srv"),
        "security_ops": ("Centralized Security Ops", "Sec<br>Ops"),
        "production": ("Production Zone", "Prod"),
        "office": ("Office Zone", "Office"),
        "management": ("Management Zone", "Mgmt"),
        "wms_zone_a": ("WMS Zone A", "WMS<br>A"),
        "wms_zone_b": ("WMS Zone B", "WMS<br>B"),
        "wcs_zone_a": ("WCS Control Zone A", "WCS<br>A"),
        "wcs_zone_b": ("WCS Control Zone B", "WCS<br>B"),
    },
}


def zone_label(zone: str, lang: str = "zh") -> str:
    norm = normalize_lang(lang)
    entry = _ZONE_LABELS[norm].get(zone)
    if entry is not None:
        return entry[0]
    return zone.replace("_", " ").title() if norm == "en" else zone


def zone_vlabel(zone: str, lang: str = "zh") -> str:
    norm = normalize_lang(lang)
    entry = _ZONE_LABELS[norm].get(zone)
    if entry is not None:
        return entry[1]
    return zone.replace("_", " ").title() if norm == "en" else zone


# ---------------------------------------------------------------------------
# Translation Dictionary
# ---------------------------------------------------------------------------

TRANSLATIONS: dict[str, dict[str, str]] = {
    "zh": {
        # Common metadata & version block
        "meta_version": "版本",
        "meta_modified": "修改日期",
        "meta_author": "编制",
        "meta_reviewer": "审核",
        "meta_revision": "修改记录",
        "meta_notes": "说明",
        "meta_version_top": "版本：{version}  修改日期：{mod_date}",
        "meta_version_line": "版本：{version}　修改日期：{mod_date}",
        "ha_active": "[主]",
        "ha_standby": "[备]",
        "ha_sync": "HA/状态同步",
        "ha_active_plain": "主",
        "ha_standby_plain": "备",
        "ha_sync_plain": "HA同步",
        "default_diagram_title": "网络架构图",
        "pdf_title": "{base_name} 网络架构图 ({version})",
        "all_sites": "全部站点",
        "etc_suffix": " 等",
        # Logical diagram
        "log_tier_l3": "三层网络逻辑架构图",
        "log_tier_l2": "二层网络逻辑架构图",
        "log_tab_l3": "三层网络逻辑架构",
        "log_tab_l2": "二层网络逻辑架构",
        "log_external_net": "外部网络",
        "log_cluster_default": "虚拟化集群",
        "log_cluster_title": "集群：{name}",
        "log_cluster_hosts": "宿主机：{hosts}",
        "log_phys_servers": "物理服务器",
        "log_secops_box": "安全运维区",
        "log_legend_title": "图例",
        "log_leg_area": "区域",
        "log_leg_device": "设备",
        "log_leg_link": "链路",
        "log_leg_core_uplink": "核心/上联",
        "log_leg_external_link": "外部接入",
        "log_leg_business": "业务/接入",
        "log_leg_management": "管理/安全",
        "log_leg_tap_mirror": "镜像/TAP",
        "log_leg_stack": "堆叠/HA",
        "log_leg_wireless": "无线链路",
        "log_leg_dev_l3": "L3核心/汇聚",
        "log_leg_dev_l3_fallback": "L3核心",
        "log_leg_dev_router": "路由器",
        "log_leg_dev_l2": "L2接入",
        "log_leg_dev_fw": "防火墙",
        "log_leg_dev_server": "服务器",
        "log_leg_area_core": "核心层",
        "log_leg_area_agg": "汇聚层",
        "log_leg_area_sec_bnd": "安全边界",
        "log_leg_area_sec_ops": "安全运维区",
        "log_leg_area_prod": "生产区",
        "log_leg_area_office": "办公区",
        "log_leg_area_mgmt": "管理区",
        "log_leg_area_dmz": "DMZ隔离区",
        "log_leg_area_srv": "服务器",
        "log_desc_sec_bnd": "安全边界",
        "log_desc_core": "核心层",
        "log_desc_agg": "汇聚层",
        "log_desc_access": "接入区域",
        "log_desc_cluster": "集群 {name}",
        "log_desc_phys_srv": "物理服务器",
        "log_desc_template": "适用于{site}{tier}逻辑网络，表达{parts}的逻辑关系。",
        "log_tier_word_l3": "三层",
        "log_tier_word_l2": "二层",
        # Physical diagram
        "phys_title": "物理网络架构图",
        "phys_tab": "物理网络架构图",
        "phys_ext_cloud": "外部网络/云",
        "phys_fw_label": "防火墙/出口网关",
        "phys_otfw_box": "工业防火墙",
        "phys_secops_box": "安全监测/审计设备",
        "phys_agg_box": "汇聚层交换机",
        "phys_downlink_label": "下联设备 / 终端区域",
        "phys_lacp_ge": "LACP({lag_key})，{cnt}×1 Gbit/s，总带宽≥{cnt} Gbit/s",
        "phys_lacp_xge": "LACP({plane})，{cnt}×10 Gbit/s，总带宽≥{bw} Gbit/s",
        "phys_plane_storage": "存储平面",
        "phys_plane_biz": "业务平面",
        "phys_leg_biz_10g": "10GE（业务平面）",
        "phys_leg_biz_ge": "GE（业务平面）",
        "phys_leg_mgmt": "GE（管理平面）",
        "phys_leg_storage": "10GE（存储前/后端平面）",
        "phys_leg_bmc": "服务器Mgmt（BMC平面）",
        "phys_leg_core_uplink": "核心/上联链路",
        "phys_leg_uplink": "上联/下联：外部网络/设备",
        "phys_leg_stack": "堆叠/HA链路",
        "phys_leg_wifi": "无线链路",
        "phys_leg_bond": "LACP 聚合（≥2 Gbit/s）",
        "phys_leg_bond_storage": "存储聚合 2×10 Gbit/s（≥20 Gbit/s）",
        "phys_leg_bond_biz": "业务聚合 2×10 Gbit/s（≥20 Gbit/s）",
        "phys_leg_port_ge": "GE网口",
        "phys_leg_port_xge": "XGE光口",
        "phys_leg_port_mgmt": "Mgmt管理口",
        "phys_agg_prefix": "聚合：",
        # Security diagram
        "sec_title": "安全架构图",
        "sec_tab": "安全架构图",
        "sec_center_outer": "A. 中心网络与服务器区",
        "sec_srv_zone": "服务器与业务资源区",
        "sec_dmz_zone": "DMZ 隔离区 / 业务资源",
        "sec_core_zone": "核心交换与边界区",
        "sec_ops_zone": "B. 集中安全运维管理区",
        "sec_dom_c": "C{idx}. {label}（业务接入域）",
        "sec_dom_d": "D{idx}. {label}控制与设备终端区",
        "sec_isolation_policy": "不同业务与设备终端安全域不直接互联；跨域访问须经过防火墙访问控制策略",
        "sec_leg_business": "业务/控制通信",
        "sec_leg_prod_fiber": "生产光纤",
        "sec_leg_audit_log": "管理/日志",
        "sec_leg_tap_mirror": "TAP/镜像监测",
        "sec_leg_stack": "HA/堆叠互联",
        "sec_leg_wireless": "无线链路",
        "sec_leg_dmz": "DMZ隔离区",
        "sec_footer_line": "安全架构图 | 版本：{version} | 修改日期：{mod_date}",
        # Rack diagram & native SVG
        "rack_title": "机柜上架图",
        "rack_tab": "机柜上架图",
        "rack_empty": "当前站点尚未在 NetBox 中录入机柜（Rack）数据。",
        "rack_stat": "已用 {used}U / {total}U ({pct:.0f}%)，设备 {count} 台",
        "rack_stat_unmounted": "（另有 {count} 台未分配U位）",
        "rack_leg_switch": "交换机/路由",
        "rack_leg_fw": "防火墙/安全",
        "rack_leg_server": "服务器",
        "rack_leg_storage": "存储设备",
        "rack_footer_desc": "共 {count} 台机柜，按 NetBox 实际 U 位自动绘制。",
        "rack_svg_title": "{proj} 机柜立面图（NetBox 原生）",
        "rack_svg_empty": "当前站点暂无已录入的机柜数据。",
        "rack_svg_footer": "由 NetBox 4.7 原生机柜立面引擎生成（共 {count} 台机柜，按实际 U 位渲染）",
        "rack_svg_meta": "版本：{version}",
        "rack_svg_meta_date": "  修改日期：{mod_date}",
        # Compliance & Appendix
        "cmp_cat_boundary": "安全边界",
        "cmp_ref_boundary": "安全边界设计",
        "cmp_boundary_missing": "缺少显式安全边界设备（防火墙/安全网闸）",
        "cmp_boundary_missing_det": "建议在 NetBox 中录入出口/边界防火墙，并将网络层级设为「安全边界」。",
        "cmp_cat_ha": "高可用冗余",
        "cmp_ref_ha": "高可用冗余",
        "cmp_boundary_single": "安全边界仅部署 1 台防火墙（{name}），存在单点风险",
        "cmp_boundary_single_det": "如为高可用项目，建议配置双防火墙 HA 并录入堆叠/HA 连线。",
        "cmp_boundary_ok": "安全边界清晰，已配置 {count} 台边界安全设备（{names}）",
        "cmp_cat_core": "核心层架构",
        "cmp_ref_core": "核心层架构",
        "cmp_core_missing": "未识别到核心层设备（核心交换机/核心路由器）",
        "cmp_cat_core_ha": "核心层冗余",
        "cmp_core_single": "核心层仅 1 台设备（{name}），未配置双设备冗余（堆叠/VSS/MLAG）",
        "cmp_core_ok": "核心层已部署 {count} 台设备，具备冗余结构",
        "cmp_cat_conn": "拓扑连通性",
        "cmp_ref_conn": "拓扑连通性",
        "cmp_conn_isolated": "发现 {count} 台物理设备未录入任何连线（Cable）",
        "cmp_conn_ok": "全部核心/接入/服务器物理设备均已关联线缆，无孤立节点",
        "cmp_cat_single_link": "关键设备单链路",
        "cmp_ref_link_ha": "链路冗余设计",
        "cmp_ha_note": "（已配HA/堆叠）",
        "cmp_single_link_det": "{name}({cnt}条跨层链路{note})",
        "cmp_single_link_warn": "发现 {count} 台关键设备仅有 <=1 条跨层非堆叠链路（存在单点链路风险）",
        "cmp_single_link_ok": "全部核心/汇聚/边界防火墙均具备 >=2 条跨层非堆叠链路冗余",
        "cmp_cat_bw": "带宽标注",
        "cmp_ref_bw": "链路带宽规范",
        "cmp_bw_warn": "{count} 条链路缺少带宽/接口速率信息",
        "cmp_bw_ok": "全部 {count} 条链路均已识别带宽/速率标注",
        "cmp_cat_plane": "链路平面分类",
        "cmp_ref_plane": "链路平面分类",
        "cmp_plane_warn": "{count} 条链路未显式指定「链路平面」，当前已按接口和角色自动推断",
        "cmp_plane_ok": "所有链路均已显式指定链路平面类型",
        "cmp_cat_titleblock": "图签与版本",
        "cmp_ref_titleblock": "图签与版本管理",
        "cmp_tb_warn": "版本号（{ver}）与日期（{mdate}）已生成，但未填写编制人/审核人，发布前请补充签署信息",
        "cmp_tb_ok": "图签完整：版本 {ver}，日期 {mdate}，编制：{author}",
        "cmp_tb_reviewer": "，审核：{reviewer}",
        "cmp_cat_rack": "机柜上架信息",
        "cmp_ref_rack": "机柜上架规范",
        "cmp_rack_warn": "{count} 台核心/服务器设备未分配机柜或 U 位",
        "cmp_rack_ok": "已关联 {count} 台机柜，核心/服务器设备上架信息完整",
        "cmp_cat_spacing": "机柜U位间距",
        "cmp_ref_spacing": "机柜散热间距",
        "cmp_spacing_det": "{rack}: {prev}(U{p0}–{p1}) 与 {curr}(U{c0}) 间隔 {gap}U",
        "cmp_spacing_warn": "发现 {count} 处机柜设备间隔 < 1U（紧贴安装不利于理线与散热）",
        "cmp_spacing_ok": "已检查 {count} 台机柜，全部相邻上架设备间隔均 >= 1U",
        "cmp_cat_legend": "图例与自闭环",
        "cmp_ref_legend": "图例自闭环",
        "cmp_legend_ok": "已动态复用内置标准图标库，并按各页实际使用元素自动生成自闭环图例",
        "app_title": "# {title} 网络架构图配套附表",
        "app_site": "- **站点**：{site}",
        "app_meta": "- **版本**：{ver}　|　**日期**：{mdate}",
        "app_author": "　|　**编制**：{author}",
        "app_reviewer": "　|　**审核**：{reviewer}",
        "app_rev_note": "- **修改记录**：{note}",
        "app_sec1": "## 1. 设备清单与部署位置",
        "app_sec1_hdr": "| 设备名称 | 角色 | 型号 | 层级 | 安全域 | 机柜/U位 | 管理IP | 应用/功能说明 |",
        "app_vm": "虚拟化",
        "app_sec2": "## 2. IP 网段与 VLAN 规划表",
        "app_sec2_hdr": "| 网段 (Prefix) | 状态 | VLAN ID | VLAN 名称 | 说明 |",
        "app_sec2_empty": "| （暂无网段数据） | - | - | - | - |",
        "app_sec3": "## 3. 物理端口连接与链路平面清单",
        "app_sec3_hdr": "| 序号 | A端设备 | A端端口 | B端设备 | B端端口 | 链路平面 | 带宽 | 主备/聚合/协议 |",
        "app_sec3_empty": "| - | （暂无连线数据） | - | - | - | - | - | - |",
        # CLI messages
        "cli_desc": "基于 NetBox 拓扑数据自动生成 Draw.io 网络架构图、原生机柜 SVG、PDF 归档与拓扑审查报告",
        "cli_err_token": "错误：请通过 --token 或环境变量 NETBOX_TOKEN 提供 NetBox API Token。",
        "cli_report_hdr": "=== 网络架构拓扑审查报告（站点: {site}）===",
        "cli_details": "明细",
        "cli_layout_audit": "布局审查：{count} 个几何/连线问题",
        "cli_stats": "统计：设备={devs}台, VM/组件={vms}个, 连线={cables}条, 机柜={racks}台",
        "cli_gen_drawio": "已生成 Draw.io 文件: {path} ({size} bytes)",
        "cli_gen_split": "已生成单图 Draw.io: {path} ({size} bytes)",
        "cli_gen_svg": "已生成原生机柜立面 SVG: {path} ({size} bytes)",
        "cli_gen_pdf": "已生成 PDF 归档版: {path} ({size} bytes)",
        "cli_gen_appendix": "已生成规范附表: {path}",
        # Web UI / Forms / Views
        "ui_page_title": "网络架构图自动生成",
        "ui_card_config": "网络架构图导出配置",
        "ui_lang_label": "界面与图纸语言",
        "ui_site_defaults": "当前站点默认值：项目",
        "ui_site_ver": "版本",
        "ui_site_author": "编制",
        "ui_site_reviewer": "审核",
        "ui_diag_logical": "1. 逻辑网络架构图（自动识别二层扁平 / 三层架构）",
        "ui_diag_physical": "2. 物理网络架构图（多平面分色 / 动态端口 / Bond聚合）",
        "ui_diag_security": "3. 安全架构图（纯数据驱动安全域 / 真实链路 / 审计）",
        "ui_diag_rack": "4. 原生机柜立面图（合并 .drawio 附机柜页 / PDF 归档附原生 SVG 页）",
        "ui_field_site": "目标站点",
        "ui_field_site_all": "全部站点（合并导出）",
        "ui_field_diagrams": "生成图纸页签",
        "ui_field_tier": "逻辑图架构层级",
        "ui_tier_auto": "自动判别（有汇聚设备画三层，否则画二层扁平）",
        "ui_tier_l2": "强制二层扁平架构",
        "ui_tier_l3": "强制三层架构",
        "ui_field_routing": "连线走线风格",
        "ui_routing_straight": "简洁直连（层间直连 / 跨区正交，推荐）",
        "ui_routing_ortho": "正交折线（全图 90° 横平竖直总线）",
        "ui_field_corner": "折线拐角样式",
        "ui_corner_rounded": "轻圆角（rounded=1, arcSize=8，推荐）",
        "ui_corner_sharp": "90° 直角（rounded=0）",
        "ui_field_title": "项目/系统名称（留空读取站点属性）",
        "ui_field_title_ph": "留空则读取站点默认项目名称",
        "ui_field_version": "图纸版本号（留空读取站点属性，默认 V1.0）",
        "ui_field_author": "编制人",
        "ui_field_reviewer": "审核/批准人",
        "ui_field_revnote": "本次修改说明（写入图签与附表）",
        "ui_field_revnote_ph": "例：V1.0 初版发布",
        "ui_field_show_ip": "节点显示管理 IP（10pt 第二行）",
        "ui_field_show_bw": "链路显示带宽/速率标注",
        "ui_field_show_proto": "链路显示协议/数据流标注",
        "ui_field_show_ports": "物理连线显示两端接口名",
        "ui_sec_titleblock": "图签与版本信息",
        "ui_sec_display": "显示选项",
        "ui_sec_quick": "快捷单图独立下载（无需切换 Draw.io 页签）",
        "ui_btn_logical": "逻辑网络图 (.drawio)",
        "ui_btn_physical": "物理网络图 (.drawio)",
        "ui_btn_security": "安全架构图 (.drawio)",
        "ui_btn_rack_svg": "原生机柜立面 (.svg)",
        "ui_btn_netbox_rack": "在 NetBox 中查看机柜立面",
        "ui_single_rack_svg": "单柜原生 SVG：",
        "ui_sec_combined": "组合归档导出",
        "ui_btn_export_drawio": "合并导出所选页签 (.drawio)",
        "ui_btn_export_pdf": "导出 PDF 归档版 (.pdf)",
        "ui_btn_export_md": "下载配套附表 (.md)",
        "ui_btn_refresh": "刷新合规审查",
        "ui_report_title": "网络架构拓扑自动审查报告",
        "ui_badge_phys": "物理设备",
        "ui_badge_vm": "VM/平台",
        "ui_badge_cables": "连线",
        "ui_badge_racks": "机柜",
        "ui_col_status": "状态",
        "ui_col_category": "审查项",
        "ui_col_message": "审查结论",
        "ui_col_rule": "检查维度",
        "ui_sev_pass": "通过",
        "ui_sev_warning": "警告",
        "ui_sev_error": "不合规",
        "ui_details_prefix": "明细：",
        "ui_footer_filename": "导出文件名：",
        "ui_footer_pdf_note": "（PDF 归档版采用 A3 横向矢量排版，所选机柜页自动使用 NetBox 原生立面 SVG）",
        "ui_appendix_title": "配套附表预览（设备 / IP / VLAN / 物理端口矩阵）",
        "ui_pdf_invalid": "PDF 渲染服务返回了无效内容",
        "ui_pdf_failed": "PDF 渲染服务调用失败：{err}",
    },
    "en": {
        # Common metadata & version block
        "meta_version": "Version",
        "meta_modified": "Modified",
        "meta_author": "Author",
        "meta_reviewer": "Reviewer",
        "meta_revision": "Revision",
        "meta_notes": "Notes",
        "meta_version_top": "Version: {version}  Modified: {mod_date}",
        "meta_version_line": "Version: {version}  |  Modified: {mod_date}",
        "ha_active": "[Active]",
        "ha_standby": "[Standby]",
        "ha_sync": "HA Sync",
        "ha_active_plain": "Active",
        "ha_standby_plain": "Standby",
        "ha_sync_plain": "HA Sync",
        "default_diagram_title": "Network Architecture",
        "pdf_title": "{base_name} Network Architecture ({version})",
        "all_sites": "All Sites",
        "etc_suffix": " ...",
        # Logical diagram
        "log_tier_l3": "3-Tier Logical Network Architecture",
        "log_tier_l2": "2-Tier Logical Network Architecture",
        "log_tab_l3": "Logical Network (3-Tier)",
        "log_tab_l2": "Logical Network (2-Tier)",
        "log_external_net": "External Net",
        "log_cluster_default": "VM Cluster",
        "log_cluster_title": "Cluster: {name}",
        "log_cluster_hosts": "Hosts: {hosts}",
        "log_phys_servers": "Physical Servers",
        "log_secops_box": "Security Ops",
        "log_legend_title": "Legend",
        "log_leg_area": "Zones",
        "log_leg_device": "Devices",
        "log_leg_link": "Links",
        "log_leg_core_uplink": "Core / Uplink",
        "log_leg_external_link": "External", 
        "log_leg_business": "Business",
        "log_leg_management": "Mgmt / Sec",
        "log_leg_tap_mirror": "TAP / Mirror",
        "log_leg_stack": "Stack / HA",
        "log_leg_wireless": "Wireless",
        "log_leg_dev_l3": "L3 Core/Agg",
        "log_leg_dev_l3_fallback": "L3 Core",
        "log_leg_dev_router": "Router",
        "log_leg_dev_l2": "L2 Access",
        "log_leg_dev_fw": "Firewall",
        "log_leg_dev_server": "Server",
        "log_leg_area_core": "Core", 
        "log_leg_area_agg": "Agg",
        "log_leg_area_sec_bnd": "Sec Bnd",
        "log_leg_area_sec_ops": "Sec Ops",
        "log_leg_area_prod": "Production",
        "log_leg_area_office": "Office",
        "log_leg_area_mgmt": "Mgmt",
        "log_leg_area_dmz": "DMZ",
        "log_leg_area_srv": "Servers",
        "log_desc_sec_bnd": "security boundary",
        "log_desc_core": "core layer",
        "log_desc_agg": "aggregation layer",
        "log_desc_access": "access zones",
        "log_desc_cluster": "cluster {name}",
        "log_desc_phys_srv": "physical servers",
        "log_desc_template": "{tier} logical topology for {site}, covering {parts}.",
        "log_tier_word_l3": "3-tier",
        "log_tier_word_l2": "2-tier",
        # Physical diagram
        "phys_title": "Physical Network Architecture",
        "phys_tab": "Physical Network",
        "phys_ext_cloud": "External / WAN",
        "phys_fw_label": "Firewall / Gateway",
        "phys_otfw_box": "OT Firewalls",
        "phys_secops_box": "Security Monitoring / Audit",
        "phys_agg_box": "Aggregation Switches",
        "phys_downlink_label": "Endpoints",
        "phys_lacp_ge": "LACP({lag_key}), {cnt}x1G (total >={cnt}G)",
        "phys_lacp_xge": "LACP({plane}), {cnt}x10G (total >={bw}G)",
        "phys_plane_storage": "Storage",
        "phys_plane_biz": "Business",
        "phys_leg_biz_10g": "10GE (Business Plane)",
        "phys_leg_biz_ge": "GE (Business Plane)",
        "phys_leg_mgmt": "GE (Management Plane)",
        "phys_leg_storage": "10GE (Storage Front/Back)",
        "phys_leg_bmc": "Server Mgmt (BMC Plane)",
        "phys_leg_core_uplink": "Core / Uplink",
        "phys_leg_uplink": "External / Endpoint Link",
        "phys_leg_stack": "Stack / HA Link",
        "phys_leg_wifi": "Wireless Link",
        "phys_leg_bond": "LACP Bond (>=2 Gbit/s)",
        "phys_leg_bond_storage": "Storage Bond 2x10G (>=20G)",
        "phys_leg_bond_biz": "Business Bond 2x10G (>=20G)",
        "phys_leg_port_ge": "GE Port",
        "phys_leg_port_xge": "XGE SFP+ Port",
        "phys_leg_port_mgmt": "Mgmt / BMC Port",
        "phys_agg_prefix": "LAG: ",
        # Security diagram
        "sec_title": "Security Architecture",
        "sec_tab": "Security Architecture",
        "sec_center_outer": "A. Core Network & Server Zone",
        "sec_srv_zone": "Servers & Business Resources",
        "sec_dmz_zone": "DMZ / Business Resources",
        "sec_core_zone": "Core & Boundary Network",
        "sec_ops_zone": "B. Centralized Security Ops",
        "sec_dom_c": "C{idx}. {label} (Access)",
        "sec_dom_d": "D{idx}. {label} Endpoints",
        "sec_isolation_policy": "Distinct business and endpoint security domains are isolated; cross-domain traffic must traverse firewall policies.",
        "sec_leg_business": "Business/Control",
        "sec_leg_prod_fiber": "Prod Fiber",
        "sec_leg_audit_log": "Mgmt / Logs",
        "sec_leg_tap_mirror": "TAP / Mirror",
        "sec_leg_stack": "HA / Stack",
        "sec_leg_wireless": "Wireless",
        "sec_leg_dmz": "DMZ Zone",
        "sec_footer_line": "Security Architecture | Version: {version} | Modified: {mod_date}",
        # Rack diagram & native SVG
        "rack_title": "Rack Elevation",
        "rack_tab": "Rack Elevation",
        "rack_empty": "No racks recorded for this site in NetBox yet.",
        "rack_stat": "Used {used}U / {total}U ({pct:.0f}%), {count} device(s)",
        "rack_stat_unmounted": " ({count} unmounted)",
        "rack_leg_switch": "Switch / Router",
        "rack_leg_fw": "Firewall / Sec",
        "rack_leg_server": "Server",
        "rack_leg_storage": "Storage",
        "rack_footer_desc": "{count} rack(s), generated from actual NetBox U positions.",
        "rack_svg_title": "{proj} Rack Elevation (NetBox Native)",
        "rack_svg_empty": "No racks recorded for this site.",
        "rack_svg_footer": "Generated by NetBox 4.7 native rack elevation engine ({count} rack(s), actual U scale)",
        "rack_svg_meta": "Version: {version}",
        "rack_svg_meta_date": "  Modified: {mod_date}",
        # Compliance & Appendix
        "cmp_cat_boundary": "Security Boundary",
        "cmp_ref_boundary": "Boundary Design",
        "cmp_boundary_missing": "Missing explicit security boundary device (firewall / gap)",
        "cmp_boundary_missing_det": "Add a border firewall in NetBox and set its network layer to 'Security Boundary'.",
        "cmp_cat_ha": "HA Redundancy",
        "cmp_ref_ha": "High Availability",
        "cmp_boundary_single": "Only 1 boundary firewall deployed ({name}); single point of failure risk",
        "cmp_boundary_single_det": "For HA deployments, add a redundant firewall pair with a stack/HA sync link.",
        "cmp_boundary_ok": "Clear security boundary with {count} device(s) ({names})",
        "cmp_cat_core": "Core Architecture",
        "cmp_ref_core": "Core Layer",
        "cmp_core_missing": "No core-layer device detected (core switch / router)",
        "cmp_cat_core_ha": "Core Redundancy",
        "cmp_core_single": "Only 1 core device ({name}); no stack/VSS/MLAG redundancy",
        "cmp_core_ok": "{count} core devices deployed with redundancy",
        "cmp_cat_conn": "Connectivity",
        "cmp_ref_conn": "Connectivity",
        "cmp_conn_isolated": "Found {count} physical device(s) with no cables connected",
        "cmp_conn_ok": "All core/access/server devices have cable connections (no isolated nodes)",
        "cmp_cat_single_link": "Single-Link Risk",
        "cmp_ref_link_ha": "Link Redundancy",
        "cmp_ha_note": " (HA/Stack paired)",
        "cmp_single_link_det": "{name} ({cnt} cross-layer link(s){note})",
        "cmp_single_link_warn": "{count} critical device(s) have <=1 non-stack cross-layer link",
        "cmp_single_link_ok": "All core/agg/border firewalls have >=2 non-stack cross-layer links",
        "cmp_cat_bw": "Bandwidth Labels",
        "cmp_ref_bw": "Bandwidth Spec",
        "cmp_bw_warn": "{count} link(s) missing bandwidth or interface speed metadata",
        "cmp_bw_ok": "All {count} link(s) have identified bandwidth/speed labels",
        "cmp_cat_plane": "Link Planes",
        "cmp_ref_plane": "Link Classification",
        "cmp_plane_warn": "{count} link(s) lack explicit link plane; auto-inferred from interfaces and roles",
        "cmp_plane_ok": "All links have explicit link plane classifications",
        "cmp_cat_titleblock": "Title Block",
        "cmp_ref_titleblock": "Document Control",
        "cmp_tb_warn": "Version ({ver}) and date ({mdate}) set, but author/reviewer missing; fill in before release",
        "cmp_tb_ok": "Title block complete: {ver}, {mdate}, author: {author}",
        "cmp_tb_reviewer": ", reviewer: {reviewer}",
        "cmp_cat_rack": "Rack Mounting",
        "cmp_ref_rack": "Rack Placement",
        "cmp_rack_warn": "{count} core/server device(s) missing rack or U position",
        "cmp_rack_ok": "{count} rack(s) linked; core/server mounting info complete",
        "cmp_cat_spacing": "Rack U Spacing",
        "cmp_ref_spacing": "Thermal Spacing",
        "cmp_spacing_det": "{rack}: {prev} (U{p0}-U{p1}) and {curr} (U{c0}) gap {gap}U",
        "cmp_spacing_warn": "Found {count} rack spacing gap(s) < 1U (tight mounting affects airflow/cabling)",
        "cmp_spacing_ok": "Checked {count} rack(s); all adjacent devices maintain >= 1U spacing",
        "cmp_cat_legend": "Dynamic Legend",
        "cmp_ref_legend": "Legend Integrity",
        "cmp_legend_ok": "Reuses built-in vector icon library and auto-builds per-page dynamic legends",
        "app_title": "# {title} Network Architecture Appendix",
        "app_site": "- **Site**: {site}",
        "app_meta": "- **Version**: {ver}  |  **Date**: {mdate}",
        "app_author": "  |  **Author**: {author}",
        "app_reviewer": "  |  **Reviewer**: {reviewer}",
        "app_rev_note": "- **Revision Notes**: {note}",
        "app_sec1": "## 1. Device Inventory & Placement",
        "app_sec1_hdr": "| Device | Role | Model | Layer | Zone | Rack / U | Mgmt IP | Description |",
        "app_vm": "Virtual",
        "app_sec2": "## 2. IP Prefixes & VLANs",
        "app_sec2_hdr": "| Prefix | Status | VLAN ID | VLAN Name | Description |",
        "app_sec2_empty": "| (No prefix data) | - | - | - | - |",
        "app_sec3": "## 3. Physical Connections & Link Planes",
        "app_sec3_hdr": "| # | A Device | A Interface | B Device | B Interface | Link Plane | Bandwidth | HA / Bond / Protocol |",
        "app_sec3_empty": "| - | (No cable data) | - | - | - | - | - | - |",
        # CLI messages
        "cli_desc": "Generate Draw.io network architecture diagrams, native rack SVGs, A3 vector PDFs, and compliance reports from NetBox topology data",
        "cli_err_token": "Error: provide a NetBox API token via --token or the NETBOX_TOKEN environment variable.",
        "cli_report_hdr": "=== Network Architecture Compliance Report (Site: {site}) ===",
        "cli_details": "Details",
        "cli_layout_audit": "Layout audit: {count} geometry/routing issue(s)",
        "cli_stats": "Stats: devices={devs}, vms={vms}, cables={cables}, racks={racks}",
        "cli_gen_drawio": "Generated Draw.io file: {path} ({size} bytes)",
        "cli_gen_split": "Generated split Draw.io: {path} ({size} bytes)",
        "cli_gen_svg": "Generated native rack SVG: {path} ({size} bytes)",
        "cli_gen_pdf": "Generated vector PDF: {path} ({size} bytes)",
        "cli_gen_appendix": "Generated appendix Markdown: {path}",
        # Web UI / Forms / Views
        "ui_page_title": "Network Architecture Generator",
        "ui_card_config": "Export Configuration",
        "ui_lang_label": "Language",
        "ui_site_defaults": "Site defaults: Project",
        "ui_site_ver": "Version",
        "ui_site_author": "Author",
        "ui_site_reviewer": "Reviewer",
        "ui_diag_logical": "1. Logical Network Architecture (auto 2-tier / 3-tier)",
        "ui_diag_physical": "2. Physical Network Architecture (multi-plane / dynamic ports / LAG)",
        "ui_diag_security": "3. Security Architecture (data-driven domains / real links / audit)",
        "ui_diag_rack": "4. Rack Elevation (Draw.io page / native SVG page in PDF)",
        "ui_field_site": "Target Site",
        "ui_field_site_all": "All Sites (combined)",
        "ui_field_diagrams": "Diagram Pages",
        "ui_field_tier": "Logical Tier Mode",
        "ui_tier_auto": "Auto (3-tier if aggregation exists, else 2-tier flat)",
        "ui_tier_l2": "Force 2-tier flat",
        "ui_tier_l3": "Force 3-tier",
        "ui_field_routing": "Link Routing Style",
        "ui_routing_straight": "Straight (direct inter-layer / ortho cross-zone, recommended)",
        "ui_routing_ortho": "Orthogonal (90° bus tracks everywhere)",
        "ui_field_corner": "Corner Style",
        "ui_corner_rounded": "Rounded (rounded=1, arcSize=8, recommended)",
        "ui_corner_sharp": "Sharp 90° (rounded=0)",
        "ui_field_title": "Project / System Title (blank uses site default)",
        "ui_field_title_ph": "Leave blank to use site default title",
        "ui_field_version": "Version (blank uses site default, else V1.0)",
        "ui_field_author": "Author",
        "ui_field_reviewer": "Reviewer / Approver",
        "ui_field_revnote": "Revision Note (written to title block & appendix)",
        "ui_field_revnote_ph": "e.g. V1.0 initial release",
        "ui_field_show_ip": "Show management IP (10pt second line)",
        "ui_field_show_bw": "Show bandwidth / speed labels",
        "ui_field_show_proto": "Show protocol / data-flow labels",
        "ui_field_show_ports": "Show physical interface names",
        "ui_sec_titleblock": "Title Block & Revision",
        "ui_sec_display": "Display Options",
        "ui_sec_quick": "Single-Diagram Quick Downloads",
        "ui_btn_logical": "Logical (.drawio)",
        "ui_btn_physical": "Physical (.drawio)",
        "ui_btn_security": "Security (.drawio)",
        "ui_btn_rack_svg": "Native Rack (.svg)",
        "ui_btn_netbox_rack": "View Rack Elevations in NetBox",
        "ui_single_rack_svg": "Per-rack SVG: ",
        "ui_sec_combined": "Combined Archive Exports",
        "ui_btn_export_drawio": "Export Selected (.drawio)",
        "ui_btn_export_pdf": "Export Vector PDF (.pdf)",
        "ui_btn_export_md": "Download Appendix (.md)",
        "ui_btn_refresh": "Refresh Compliance",
        "ui_report_title": "Automated Topology Compliance Report",
        "ui_badge_phys": "Devices",
        "ui_badge_vm": "VMs/Apps",
        "ui_badge_cables": "Cables",
        "ui_badge_racks": "Racks",
        "ui_col_status": "Status",
        "ui_col_category": "Check",
        "ui_col_message": "Finding",
        "ui_col_rule": "Dimension",
        "ui_sev_pass": "Pass",
        "ui_sev_warning": "Warn",
        "ui_sev_error": "Fail",
        "ui_details_prefix": "Details: ",
        "ui_footer_filename": "Output filename: ",
        "ui_footer_pdf_note": " (PDF uses A3 landscape vector layout with native NetBox rack SVGs)",
        "ui_appendix_title": "Appendix Preview (Devices / IP / VLAN / Port Matrix)",
        "ui_pdf_invalid": "PDF render service returned invalid content",
        "ui_pdf_failed": "PDF render service failed: {err}",
    },
}


def t(msg_key: str, lang: str = "zh", **kwargs: Any) -> str:
    norm = normalize_lang(lang)
    text = TRANSLATIONS.get(norm, {}).get(msg_key) or TRANSLATIONS["zh"].get(msg_key) or msg_key
    return text.format(**kwargs) if kwargs else text


def get_ui_strings(lang: str = "zh") -> dict[str, str]:
    norm = normalize_lang(lang)
    merged = dict(TRANSLATIONS["zh"])
    merged.update(TRANSLATIONS.get(norm, {}))
    return merged
