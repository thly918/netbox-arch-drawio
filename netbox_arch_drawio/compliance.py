"""Automated network architecture topology compliance checker & appendix tables."""

from __future__ import annotations

from collections import defaultdict
from .models_data import ComplianceIssue, DiagramOptions, TopologyModel
from .renderers.layout_engine import LayoutProblem, audit_drawio_layout
from .renderers.xml_builder import infer_bandwidth_text, infer_link_plane, resolve_version_meta


def run_layout_audit(drawio_xml: str) -> list[LayoutProblem]:
    """Run automated geometry & XML integrity audit on generated .drawio XML."""
    return audit_drawio_layout(drawio_xml)


def run_compliance_check(model: TopologyModel, options: DiagramOptions) -> list[ComplianceIssue]:
    """Check topology against general network architecture design review items."""
    issues: list[ComplianceIssue] = []
    phys_devs = [d for d in model.devices if not d.is_vm]
    dev_map = {d.id: d for d in phys_devs}

    fws = [d for d in phys_devs if d.net_layer == "security_boundary"]
    if not fws:
        issues.append(ComplianceIssue(
            severity="error",
            category="安全边界",
            rule_ref="安全边界设计",
            message="缺少显式安全边界设备（防火墙/安全网闸）",
            details=["建议在 NetBox 中录入出口/边界防火墙，并将网络层级设为「安全边界」。"],
        ))
    elif len(fws) == 1:
        issues.append(ComplianceIssue(
            severity="warning",
            category="高可用冗余",
            rule_ref="高可用冗余",
            message=f"安全边界仅部署 1 台防火墙（{fws[0].name}），存在单点风险",
            details=["如为高可用项目，建议配置双防火墙 HA 并录入堆叠/HA 连线。"],
        ))
    else:
        issues.append(ComplianceIssue(
            severity="pass",
            category="安全边界",
            rule_ref="安全边界设计",
            message=f"安全边界清晰，已配置 {len(fws)} 台边界安全设备（{', '.join(d.name for d in fws[:4])}）",
        ))

    cores = [d for d in phys_devs if d.net_layer in ("core", "core_agg")]
    if not cores:
        issues.append(ComplianceIssue(
            severity="error",
            category="核心层架构",
            rule_ref="核心层架构",
            message="未识别到核心层设备（核心交换机/核心路由器）",
        ))
    elif len(cores) == 1:
        issues.append(ComplianceIssue(
            severity="warning",
            category="核心层冗余",
            rule_ref="高可用冗余",
            message=f"核心层仅 1 台设备（{cores[0].name}），未配置双设备冗余（堆叠/VSS/MLAG）",
        ))
    else:
        issues.append(ComplianceIssue(
            severity="pass",
            category="核心层冗余",
            rule_ref="核心层架构",
            message=f"核心层已部署 {len(cores)} 台设备，具备冗余结构",
        ))

    degree: dict[int, int] = defaultdict(int)
    non_stack_links: dict[int, int] = defaultdict(int)
    ha_paired: set[int] = set()
    for c in model.cables:
        degree[c.a_device_id] += 1
        degree[c.b_device_id] += 1
        da = dev_map.get(c.a_device_id)
        db = dev_map.get(c.b_device_id)
        plane = infer_link_plane(c, da, db)
        if plane == "stack" or c.ha_role == "ha_sync":
            ha_paired.add(c.a_device_id)
            ha_paired.add(c.b_device_id)
        else:
            non_stack_links[c.a_device_id] += 1
            non_stack_links[c.b_device_id] += 1

    isolated = [d.name for d in phys_devs if degree[d.id] == 0 and d.net_layer not in ("external", "security_ops")]
    if isolated:
        issues.append(ComplianceIssue(
            severity="warning",
            category="拓扑连通性",
            rule_ref="拓扑连通性",
            message=f"发现 {len(isolated)} 台物理设备未录入任何连线（Cable）",
            details=isolated[:12],
        ))
    else:
        issues.append(ComplianceIssue(
            severity="pass",
            category="拓扑连通性",
            rule_ref="拓扑连通性",
            message="全部核心/接入/服务器物理设备均已关联线缆，无孤立节点",
        ))

    critical_devs = [d for d in phys_devs if d.net_layer in ("security_boundary", "core", "core_agg", "aggregation")]
    single_link_details: list[str] = []
    for d in critical_devs:
        cnt = non_stack_links[d.id]
        if cnt <= 1:
            note = "（已配HA/堆叠）" if d.id in ha_paired else ""
            single_link_details.append(f"{d.name}({cnt}条跨层链路{note})")
    if single_link_details:
        issues.append(ComplianceIssue(
            severity="warning",
            category="关键设备单链路",
            rule_ref="链路冗余设计",
            message=f"发现 {len(single_link_details)} 台关键设备仅有 <=1 条跨层非堆叠链路（存在单点链路风险）",
            details=single_link_details[:12],
        ))
    elif critical_devs:
        issues.append(ComplianceIssue(
            severity="pass",
            category="关键设备单链路",
            rule_ref="链路冗余设计",
            message="全部核心/汇聚/边界防火墙均具备 >=2 条跨层非堆叠链路冗余",
        ))

    no_bw = []
    no_plane_explicit = []
    for c in model.cables:
        bw = infer_bandwidth_text(c)
        if not bw:
            no_bw.append(f"{c.a_device_name}:{c.a_interface} ↔ {c.b_device_name}:{c.b_interface}")
        if not c.link_plane:
            no_plane_explicit.append(f"{c.a_device_name} ↔ {c.b_device_name}")
    if no_bw:
        issues.append(ComplianceIssue(
            severity="warning",
            category="带宽标注",
            rule_ref="链路带宽规范",
            message=f"{len(no_bw)} 条链路缺少带宽/接口速率信息",
            details=no_bw[:10],
        ))
    else:
        issues.append(ComplianceIssue(
            severity="pass",
            category="带宽标注",
            rule_ref="链路带宽规范",
            message=f"全部 {len(model.cables)} 条链路均已识别带宽/速率标注",
        ))

    if no_plane_explicit:
        issues.append(ComplianceIssue(
            severity="warning",
            category="链路平面分类",
            rule_ref="链路平面分类",
            message=f"{len(no_plane_explicit)} 条链路未显式指定「链路平面」，当前已按接口和角色自动推断",
            details=no_plane_explicit[:8],
        ))
    else:
        issues.append(ComplianceIssue(
            severity="pass",
            category="链路平面分类",
            rule_ref="链路平面分类",
            message="所有链路均已显式指定链路平面类型",
        ))

    ver, mdate, author, reviewer, _ = resolve_version_meta(model.site, options)
    if not author:
        issues.append(ComplianceIssue(
            severity="warning",
            category="图签与版本",
            rule_ref="图签与版本管理",
            message=f"版本号（{ver}）与日期（{mdate}）已生成，但未填写编制人/审核人，发布前请补充签署信息",
        ))
    else:
        issues.append(ComplianceIssue(
            severity="pass",
            category="图签与版本",
            rule_ref="图签与版本管理",
            message=f"图签完整：版本 {ver}，日期 {mdate}，编制：{author}" + (f"，审核：{reviewer}" if reviewer else ""),
        ))

    unracked = [d.name for d in phys_devs if d.rack_id is None and d.net_layer in ("security_boundary", "core", "core_agg", "aggregation", "resource_pool")]
    if unracked:
        issues.append(ComplianceIssue(
            severity="warning",
            category="机柜上架信息",
            rule_ref="机柜上架规范",
            message=f"{len(unracked)} 台核心/服务器设备未分配机柜或 U 位",
            details=unracked[:10],
        ))
    elif model.racks:
        issues.append(ComplianceIssue(
            severity="pass",
            category="机柜上架信息",
            rule_ref="机柜上架规范",
            message=f"已关联 {len(model.racks)} 台机柜，核心/服务器设备上架信息完整",
        ))

    spacing_violations: list[str] = []
    checked_racks = 0
    for rack in model.racks:
        mounted = sorted(
            [d for d in rack.devices if d.position is not None],
            key=lambda d: float(d.position or 0.0),
        )
        if len(mounted) < 2:
            continue
        checked_racks += 1
        for prev_d, curr_d in zip(mounted, mounted[1:]):
            prev_pos = float(prev_d.position or 0.0)
            prev_h = max(1.0, float(prev_d.u_height or 1.0))
            curr_pos = float(curr_d.position or 0.0)
            gap = curr_pos - (prev_pos + prev_h)
            if gap < 1.0 - 1e-6:
                gap_txt = f"{gap:.1f}".rstrip("0").rstrip(".")
                prev_top = prev_pos + prev_h - 1
                spacing_violations.append(
                    f"{rack.name}: {prev_d.name}(U{int(prev_pos)}–{int(prev_top)}) 与 {curr_d.name}(U{int(curr_pos)}) 间隔 {gap_txt}U"
                )
    if spacing_violations:
        issues.append(ComplianceIssue(
            severity="warning",
            category="机柜U位间距",
            rule_ref="机柜散热间距",
            message=f"发现 {len(spacing_violations)} 处机柜设备间隔 < 1U（紧贴安装不利于理线与散热）",
            details=spacing_violations[:12],
        ))
    elif checked_racks > 0:
        issues.append(ComplianceIssue(
            severity="pass",
            category="机柜U位间距",
            rule_ref="机柜散热间距",
            message=f"已检查 {checked_racks} 台机柜，全部相邻上架设备间隔均 >= 1U",
        ))

    issues.append(ComplianceIssue(
        severity="pass",
        category="图例与自闭环",
        rule_ref="图例自闭环",
        message="已动态复用内置标准图标库，并按各页实际使用元素自动生成自闭环图例",
    ))

    return issues


def generate_appendix_markdown(model: TopologyModel, options: DiagramOptions) -> str:
    """Generate appendix tables (Devices, IP/VLAN, Cable Connections)."""
    ver, mdate, author, reviewer, rev_note = resolve_version_meta(model.site, options)
    title = options.project_title or model.site.project_name or model.site.name
    lines = [
        f"# {title} 网络架构图配套附表",
        "",
        f"- **站点**：{model.site.name}",
        f"- **版本**：{ver}　|　**日期**：{mdate}" + (f"　|　**编制**：{author}" if author else "") + (f"　|　**审核**：{reviewer}" if reviewer else ""),
    ]
    if rev_note:
        lines.append(f"- **修改记录**：{rev_note.strip()}")
    lines.append("")

    lines += [
        "## 1. 设备清单与部署位置",
        "| 设备名称 | 角色 | 型号 | 层级 | 安全域 | 机柜/U位 | 管理IP | 应用/功能说明 |",
        "| --- | --- | --- | --- | --- | --- | --- | --- |",
    ]
    for d in model.devices:
        rack_pos = f"{d.rack_name} U{int(d.position)}" if (d.rack_name and d.position is not None) else (d.rack_name or ("虚拟化" if d.is_vm else "-"))
        lines.append(
            f"| {d.name} | {d.role_name or ('VM' if d.is_vm else '-')} | {d.device_type or '-'} | "
            f"{d.net_layer or '-'} | {d.security_zone or '-'} | {rack_pos} | {d.primary_ip or '-'} | {d.app_desc or '-'} |"
        )
    lines.append("")

    lines += [
        "## 2. IP 网段与 VLAN 规划表",
        "| 网段 (Prefix) | 状态 | VLAN ID | VLAN 名称 | 说明 |",
        "| --- | --- | --- | --- | --- |",
    ]
    for p in model.prefixes:
        lines.append(f"| `{p.prefix}` | {p.status} | {p.vlan_vid or '-'} | {p.vlan_name or '-'} | {p.description or '-'} |")
    if not model.prefixes:
        lines.append("| （暂无网段数据） | - | - | - | - |")
    lines.append("")

    dev_map = {d.id: d for d in model.devices if not d.is_vm}
    lines += [
        "## 3. 物理端口连接与链路平面清单",
        "| 序号 | A端设备 | A端端口 | B端设备 | B端端口 | 链路平面 | 带宽 | 主备/聚合/协议 |",
        "| ---: | --- | --- | --- | --- | --- | --- | --- |",
    ]
    for idx, c in enumerate(model.cables, 1):
        plane = infer_link_plane(c, dev_map.get(c.a_device_id), dev_map.get(c.b_device_id))
        bw = infer_bandwidth_text(c) or "-"
        tags = [t for t in [
            {"active": "主", "standby": "备", "ha_sync": "HA同步"}.get(c.ha_role, ""),
            f"bond:{c.bond_group}" if c.bond_group else "",
            "VPN" if c.is_vpn else "",
            c.protocol,
        ] if t]
        lines.append(
            f"| {idx} | {c.a_device_name} | `{c.a_interface}` | {c.b_device_name} | `{c.b_interface}` | "
            f"{plane} | {bw} | {' / '.join(tags) if tags else '-'} |"
        )
    if not model.cables:
        lines.append("| - | （暂无连线数据） | - | - | - | - | - | - |")
    lines.append("")
    return "\n".join(lines)
