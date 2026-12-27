"""Automated network architecture topology compliance checker & appendix tables."""

from __future__ import annotations

from collections import defaultdict

from .i18n import get_lang, join_sep, site_display_name, t
from .models_data import ComplianceIssue, DiagramOptions, TopologyModel
from .renderers.layout_engine import LayoutProblem, audit_drawio_layout
from .renderers.xml_builder import infer_bandwidth_text, infer_link_plane, resolve_version_meta


def run_layout_audit(drawio_xml: str) -> list[LayoutProblem]:
    """Run automated geometry & XML integrity audit on generated .drawio XML."""
    return audit_drawio_layout(drawio_xml)


def run_compliance_check(model: TopologyModel, options: DiagramOptions) -> list[ComplianceIssue]:
    """Check topology against general network architecture design review items."""
    lang = get_lang(options)
    issues: list[ComplianceIssue] = []
    phys_devs = [d for d in model.devices if not d.is_vm]
    dev_map = {d.id: d for d in phys_devs}

    fws = [d for d in phys_devs if d.net_layer == "security_boundary"]
    if not fws:
        issues.append(ComplianceIssue(
            severity="error",
            category=t("cmp_cat_boundary", lang),
            rule_ref=t("cmp_ref_boundary", lang),
            message=t("cmp_boundary_missing", lang),
            details=[t("cmp_boundary_missing_det", lang)],
        ))
    elif len(fws) == 1:
        issues.append(ComplianceIssue(
            severity="warning",
            category=t("cmp_cat_ha", lang),
            rule_ref=t("cmp_ref_ha", lang),
            message=t("cmp_boundary_single", lang, name=fws[0].name),
            details=[t("cmp_boundary_single_det", lang)],
        ))
    else:
        issues.append(ComplianceIssue(
            severity="pass",
            category=t("cmp_cat_boundary", lang),
            rule_ref=t("cmp_ref_boundary", lang),
            message=t("cmp_boundary_ok", lang, count=len(fws), names=", ".join(d.name for d in fws[:4])),
        ))

    cores = [d for d in phys_devs if d.net_layer in ("core", "core_agg")]
    if not cores:
        issues.append(ComplianceIssue(
            severity="error",
            category=t("cmp_cat_core", lang),
            rule_ref=t("cmp_ref_core", lang),
            message=t("cmp_core_missing", lang),
        ))
    elif len(cores) == 1:
        issues.append(ComplianceIssue(
            severity="warning",
            category=t("cmp_cat_core_ha", lang),
            rule_ref=t("cmp_ref_ha", lang),
            message=t("cmp_core_single", lang, name=cores[0].name),
        ))
    else:
        issues.append(ComplianceIssue(
            severity="pass",
            category=t("cmp_cat_core_ha", lang),
            rule_ref=t("cmp_ref_core", lang),
            message=t("cmp_core_ok", lang, count=len(cores)),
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
            category=t("cmp_cat_conn", lang),
            rule_ref=t("cmp_ref_conn", lang),
            message=t("cmp_conn_isolated", lang, count=len(isolated)),
            details=isolated[:12],
        ))
    else:
        issues.append(ComplianceIssue(
            severity="pass",
            category=t("cmp_cat_conn", lang),
            rule_ref=t("cmp_ref_conn", lang),
            message=t("cmp_conn_ok", lang),
        ))

    critical_devs = [d for d in phys_devs if d.net_layer in ("security_boundary", "core", "core_agg", "aggregation")]
    single_link_details: list[str] = []
    for d in critical_devs:
        cnt = non_stack_links[d.id]
        if cnt <= 1:
            note = t("cmp_ha_note", lang) if d.id in ha_paired else ""
            single_link_details.append(t("cmp_single_link_det", lang, name=d.name, cnt=cnt, note=note))
    if single_link_details:
        issues.append(ComplianceIssue(
            severity="warning",
            category=t("cmp_cat_single_link", lang),
            rule_ref=t("cmp_ref_link_ha", lang),
            message=t("cmp_single_link_warn", lang, count=len(single_link_details)),
            details=single_link_details[:12],
        ))
    elif critical_devs:
        issues.append(ComplianceIssue(
            severity="pass",
            category=t("cmp_cat_single_link", lang),
            rule_ref=t("cmp_ref_link_ha", lang),
            message=t("cmp_single_link_ok", lang),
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
            category=t("cmp_cat_bw", lang),
            rule_ref=t("cmp_ref_bw", lang),
            message=t("cmp_bw_warn", lang, count=len(no_bw)),
            details=no_bw[:10],
        ))
    else:
        issues.append(ComplianceIssue(
            severity="pass",
            category=t("cmp_cat_bw", lang),
            rule_ref=t("cmp_ref_bw", lang),
            message=t("cmp_bw_ok", lang, count=len(model.cables)),
        ))

    if no_plane_explicit:
        issues.append(ComplianceIssue(
            severity="warning",
            category=t("cmp_cat_plane", lang),
            rule_ref=t("cmp_ref_plane", lang),
            message=t("cmp_plane_warn", lang, count=len(no_plane_explicit)),
            details=no_plane_explicit[:8],
        ))
    else:
        issues.append(ComplianceIssue(
            severity="pass",
            category=t("cmp_cat_plane", lang),
            rule_ref=t("cmp_ref_plane", lang),
            message=t("cmp_plane_ok", lang),
        ))

    ver, mdate, author, reviewer, _ = resolve_version_meta(model.site, options)
    if not author:
        issues.append(ComplianceIssue(
            severity="warning",
            category=t("cmp_cat_titleblock", lang),
            rule_ref=t("cmp_ref_titleblock", lang),
            message=t("cmp_tb_warn", lang, ver=ver, mdate=mdate),
        ))
    else:
        msg = t("cmp_tb_ok", lang, ver=ver, mdate=mdate, author=author)
        if reviewer:
            msg += t("cmp_tb_reviewer", lang, reviewer=reviewer)
        issues.append(ComplianceIssue(
            severity="pass",
            category=t("cmp_cat_titleblock", lang),
            rule_ref=t("cmp_ref_titleblock", lang),
            message=msg,
        ))

    unracked = [
        d.name for d in phys_devs
        if d.rack_id is None and d.net_layer in ("security_boundary", "core", "core_agg", "aggregation", "resource_pool")
    ]
    if unracked:
        issues.append(ComplianceIssue(
            severity="warning",
            category=t("cmp_cat_rack", lang),
            rule_ref=t("cmp_ref_rack", lang),
            message=t("cmp_rack_warn", lang, count=len(unracked)),
            details=unracked[:10],
        ))
    elif model.racks:
        issues.append(ComplianceIssue(
            severity="pass",
            category=t("cmp_cat_rack", lang),
            rule_ref=t("cmp_ref_rack", lang),
            message=t("cmp_rack_ok", lang, count=len(model.racks)),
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
                    t(
                        "cmp_spacing_det", lang,
                        rack=rack.name, prev=prev_d.name,
                        p0=int(prev_pos), p1=int(prev_top),
                        curr=curr_d.name, c0=int(curr_pos), gap=gap_txt,
                    )
                )
    if spacing_violations:
        issues.append(ComplianceIssue(
            severity="warning",
            category=t("cmp_cat_spacing", lang),
            rule_ref=t("cmp_ref_spacing", lang),
            message=t("cmp_spacing_warn", lang, count=len(spacing_violations)),
            details=spacing_violations[:12],
        ))
    elif checked_racks > 0:
        issues.append(ComplianceIssue(
            severity="pass",
            category=t("cmp_cat_spacing", lang),
            rule_ref=t("cmp_ref_spacing", lang),
            message=t("cmp_spacing_ok", lang, count=checked_racks),
        ))

    issues.append(ComplianceIssue(
        severity="pass",
        category=t("cmp_cat_legend", lang),
        rule_ref=t("cmp_ref_legend", lang),
        message=t("cmp_legend_ok", lang),
    ))

    return issues


def generate_appendix_markdown(model: TopologyModel, options: DiagramOptions) -> str:
    """Generate appendix tables (Devices, IP/VLAN, Cable Connections)."""
    lang = get_lang(options)
    ver, mdate, author, reviewer, rev_note = resolve_version_meta(model.site, options)
    site_name = site_display_name(model.site, lang)
    title = options.project_title or model.site.project_name or site_name
    meta_line = t("app_meta", lang, ver=ver, mdate=mdate)
    if author:
        meta_line += t("app_author", lang, author=author)
    if reviewer:
        meta_line += t("app_reviewer", lang, reviewer=reviewer)

    lines = [
        t("app_title", lang, title=title),
        "",
        t("app_site", lang, site=site_name),
        meta_line,
    ]
    if rev_note:
        lines.append(t("app_rev_note", lang, note=rev_note.strip()))
    lines.append("")

    lines += [
        t("app_sec1", lang),
        t("app_sec1_hdr", lang),
        "| --- | --- | --- | --- | --- | --- | --- | --- |",
    ]
    vm_word = t("app_vm", lang)
    for d in model.devices:
        rack_pos = (
            f"{d.rack_name} U{int(d.position)}"
            if (d.rack_name and d.position is not None)
            else (d.rack_name or (vm_word if d.is_vm else "-"))
        )
        lines.append(
            f"| {d.name} | {d.role_name or ('VM' if d.is_vm else '-')} | {d.device_type or '-'} | "
            f"{d.net_layer or '-'} | {d.security_zone or '-'} | {rack_pos} | {d.primary_ip or '-'} | {d.app_desc or '-'} |"
        )
    lines.append("")

    lines += [
        t("app_sec2", lang),
        t("app_sec2_hdr", lang),
        "| --- | --- | --- | --- | --- |",
    ]
    for p in model.prefixes:
        lines.append(f"| `{p.prefix}` | {p.status} | {p.vlan_vid or '-'} | {p.vlan_name or '-'} | {p.description or '-'} |")
    if not model.prefixes:
        lines.append(t("app_sec2_empty", lang))
    lines.append("")

    dev_map = {d.id: d for d in model.devices if not d.is_vm}
    ha_map = {
        "active": t("ha_active_plain", lang),
        "standby": t("ha_standby_plain", lang),
        "ha_sync": t("ha_sync_plain", lang),
    }
    lines += [
        t("app_sec3", lang),
        t("app_sec3_hdr", lang),
        "| ---: | --- | --- | --- | --- | --- | --- | --- |",
    ]
    for idx, c in enumerate(model.cables, 1):
        plane = infer_link_plane(c, dev_map.get(c.a_device_id), dev_map.get(c.b_device_id))
        bw = infer_bandwidth_text(c) or "-"
        tags = [tk for tk in [
            ha_map.get(c.ha_role, ""),
            f"bond:{c.bond_group}" if c.bond_group else "",
            "VPN" if c.is_vpn else "",
            c.protocol,
        ] if tk]
        lines.append(
            f"| {idx} | {c.a_device_name} | `{c.a_interface}` | {c.b_device_name} | `{c.b_interface}` | "
            f"{plane} | {bw} | {' / '.join(tags) if tags else '-'} |"
        )
    if not model.cables:
        lines.append(t("app_sec3_empty", lang))
    lines.append("")
    return "\n".join(lines)
