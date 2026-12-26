"""Command-line interface for NetBox -> Draw.io / SVG / PDF architecture generator."""

from __future__ import annotations

import argparse
import os
from pathlib import Path
import sys

from .collector_api import collect_from_api
from .generator import generate_drawio
from .models_data import DiagramOptions
from .rack_elevation import fetch_rack_svg_api, merge_rack_svgs
from .renderers.xml_builder import resolve_version_meta


def _safe_base_name(model, opts: DiagramOptions) -> str:
    base_name = (opts.project_title or model.site.project_name or model.site.slug or "netbox").strip()
    return "".join(ch if ch.isalnum() or ch in ("-", "_", ".") or ord(ch) > 127 else "_" for ch in base_name)


def _fetch_merged_rack_svg(url: str, token: str, model, opts: DiagramOptions) -> str:
    items = []
    for r in model.racks:
        svg = fetch_rack_svg_api(base_url=url, token=token, rack_id=r.id)
        items.append((r.name, int(r.u_height or 42), svg))
    ver, mdate, _, _, _ = resolve_version_meta(model.site, opts)
    proj = opts.project_title or model.site.project_name or model.site.name
    return merge_rack_svgs(items, title=f"{proj} 机柜立面图（NetBox 原生）", version=ver, mod_date=mdate)


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(
        prog="netbox-drawio",
        description="基于 NetBox 拓扑数据自动生成 Draw.io 网络架构图、原生机柜 SVG、PDF 归档与拓扑审查报告",
    )
    parser.add_argument("--url", default=os.environ.get("NETBOX_URL", "http://127.0.0.1:8000"), help="NetBox URL")
    parser.add_argument("--token", default=os.environ.get("NETBOX_TOKEN", ""), help="NetBox API Token (或环境变量 NETBOX_TOKEN)")
    parser.add_argument("--site", default="", help="NetBox Site slug（留空导出全部站点）")
    parser.add_argument("--site-id", type=int, default=None, help="NetBox Site ID")
    parser.add_argument("--diagrams", default="logical,physical,security,rack", help="逗号分隔：logical,physical,security,rack")
    parser.add_argument("--tier", choices=["auto", "l2", "l3"], default="auto", help="逻辑图分层模式")
    parser.add_argument("--routing", choices=["straight", "orthogonal"], default="straight", help="连线走线风格：straight（默认简洁直连/跨区正交）或 orthogonal（全图 90° 正交）")
    parser.add_argument("--corner-style", choices=["rounded", "sharp"], default="rounded", help="折线拐角样式：rounded（默认轻圆角 rounded=1;arcSize=8）或 sharp（90° 直角 rounded=0）")
    parser.add_argument("--title", default="", help="项目/图纸标题前缀")
    parser.add_argument("--version", default="", help="版本号，如 V1.0")
    parser.add_argument("--author", default="", help="编制人")
    parser.add_argument("--reviewer", default="", help="审核人")
    parser.add_argument("--show-ip", action="store_true", help="在节点第二行显示管理 IP（默认不显示）")
    parser.add_argument("--no-ip", action="store_true", help="不在节点中显示管理 IP（向后兼容）")
    parser.add_argument("--show-bandwidth", action="store_true", help="在逻辑链路上显示带宽标注（默认不显示）")
    parser.add_argument("--no-bandwidth", action="store_true", help="不在链路上显示带宽标注（向后兼容）")
    parser.add_argument("--show-ports", action="store_true", help="在物理链路上显示端口名")
    parser.add_argument("-o", "--output", default="", help="输出 .drawio 文件路径（默认写入当前目录或 --out-dir）")
    parser.add_argument("--out-dir", default=".", help="输出目录")
    parser.add_argument("--split", action="store_true", help="同时分拆导出单图独立 .drawio（逻辑/物理/安全）")
    parser.add_argument("--with-rack-svg", action="store_true", help="通过 NetBox API 导出合并原生机柜立面 .svg")
    parser.add_argument("--pdf", action="store_true", help="同时生成 A3 横向矢量 PDF 归档版 (.pdf)")
    parser.add_argument("--with-appendix", action="store_true", help="同时输出配套附表 (.md)")
    parser.add_argument("--check-only", action="store_true", help="仅执行拓扑合规审查，不写文件")

    args = parser.parse_args(argv)
    if not args.token:
        print("错误：请通过 --token 或环境变量 NETBOX_TOKEN 提供 NetBox API Token。", file=sys.stderr)
        return 2

    show_ip = bool(args.show_ip and not args.no_ip)
    show_bw = bool(args.show_bandwidth and not args.no_bandwidth)
    diag_list = [x.strip() for x in args.diagrams.split(",") if x.strip()]

    model = collect_from_api(
        base_url=args.url,
        token=args.token,
        site_slug=args.site or None,
        site_id=args.site_id,
    )
    opts = DiagramOptions(
        diagrams=diag_list,
        force_logical_tier=args.tier,
        routing_mode=args.routing,
        corner_style=args.corner_style,
        project_title=args.title,
        version=args.version,
        author=args.author,
        reviewer=args.reviewer,
        show_ip=show_ip,
        show_bandwidth=show_bw,
        show_ports=args.show_ports,
    )
    result = generate_drawio(model, opts)

    print(f"=== 网络架构拓扑审查报告（站点: {model.site.name}）===")
    for item in result.issues:
        icon = {"pass": "[PASS]", "warning": "[WARN]", "error": "[ERR ]"}[item.severity]
        print(f"  {icon} [{item.category}] {item.message} ({item.rule_ref})")
        if item.details:
            print(f"         明细: {', '.join(item.details)}")
    from .compliance import run_layout_audit
    layout_probs = run_layout_audit(result.drawio_xml)
    print(f"布局审查：{len(layout_probs)} 个几何/连线问题")
    for lp in layout_probs[:10]:
        print(f"  [LAYOUT:{lp.kind}] [{lp.page}] {lp.message}")
    print(f"统计：设备={len([d for d in model.devices if not d.is_vm])}台, VM/组件={len([d for d in model.devices if d.is_vm])}个, 连线={len(model.cables)}条, 机柜={len(model.racks)}台")

    if args.check_only:
        return 1 if result.error_count else 0

    out_dir = Path(args.out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    out_file = Path(args.output) if args.output else (out_dir / result.filename)
    out_file.parent.mkdir(parents=True, exist_ok=True)
    out_file.write_text(result.drawio_xml, encoding="utf-8")
    print(f"已生成 Draw.io 文件: {out_file.resolve()} ({out_file.stat().st_size} bytes)")

    base_name = _safe_base_name(model, opts)
    ver, _, _, _, _ = resolve_version_meta(model.site, opts)

    if args.split:
        for kind, cn_lbl in (("logical", "逻辑网络图"), ("physical", "物理网络图"), ("security", "安全架构图")):
            if kind not in diag_list:
                continue
            s_opts = DiagramOptions(**{**opts.__dict__, "diagrams": [kind]})
            s_res = generate_drawio(model, s_opts)
            s_file = out_dir / f"{base_name}_{cn_lbl}_{ver}.drawio"
            s_file.write_text(s_res.drawio_xml, encoding="utf-8")
            print(f"已生成单图 Draw.io: {s_file.resolve()} ({s_file.stat().st_size} bytes)")

    rack_svg_text = ""
    if args.with_rack_svg or (args.pdf and "rack" in diag_list and model.racks):
        if model.racks:
            rack_svg_text = _fetch_merged_rack_svg(args.url, args.token, model, opts)
            if args.with_rack_svg:
                svg_file = out_dir / f"{base_name}_机柜立面_{ver}.svg"
                svg_file.write_text(rack_svg_text, encoding="utf-8")
                print(f"已生成原生机柜立面 SVG: {svg_file.resolve()} ({svg_file.stat().st_size} bytes)")

    if args.pdf:
        from .pdf_renderer import render_pdf_bytes

        pdf_kinds = [k for k in diag_list if k != "rack"]
        pdf_xml = ""
        if pdf_kinds:
            p_opts = DiagramOptions(**{**opts.__dict__, "diagrams": pdf_kinds})
            pdf_xml = generate_drawio(model, p_opts).drawio_xml
        pdf_bytes = render_pdf_bytes(
            drawio_xml=pdf_xml,
            rack_svg=rack_svg_text if ("rack" in diag_list and rack_svg_text) else "",
            title=f"{base_name} 网络架构图 ({ver})",
        )
        pdf_file = out_file.with_suffix(".pdf")
        pdf_file.write_bytes(pdf_bytes)
        print(f"已生成 PDF 归档版: {pdf_file.resolve()} ({len(pdf_bytes)} bytes)")

    if args.with_appendix:
        md_file = out_file.with_suffix(".appendix.md")
        md_file.write_text(result.appendix_markdown, encoding="utf-8")
        print(f"已生成规范附表: {md_file.resolve()}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
