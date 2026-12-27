"""Command-line interface for NetBox -> Draw.io / SVG / PDF architecture generator."""

from __future__ import annotations

import argparse
import os
from pathlib import Path
import sys

from .collector_api import collect_from_api
from .generator import generate_drawio
from .i18n import export_filename, normalize_lang, site_display_name, t
from .models_data import DiagramOptions
from .rack_elevation import fetch_rack_svg_api, merge_rack_svgs
from .renderers.xml_builder import resolve_version_meta


def _ensure_utf8_stdio() -> None:
    """Avoid UnicodeEncodeError on Windows cp1252/GBK consoles."""
    for stream in (sys.stdout, sys.stderr):
        reconf = getattr(stream, "reconfigure", None)
        if callable(reconf):
            try:
                reconf(encoding="utf-8", errors="replace")
            except Exception:
                pass


def _safe_base_name(model, opts: DiagramOptions) -> str:
    base_name = (opts.project_title or model.site.project_name or model.site.slug or "netbox").strip()
    return "".join(ch if ch.isalnum() or ch in ("-", "_", ".") or ord(ch) > 127 else "_" for ch in base_name)


def _fetch_merged_rack_svg(url: str, token: str, model, opts: DiagramOptions) -> str:
    lang = normalize_lang(opts.language)
    items = []
    for r in model.racks:
        svg = fetch_rack_svg_api(base_url=url, token=token, rack_id=r.id)
        items.append((r.name, int(r.u_height or 42), svg))
    ver, mdate, _, _, _ = resolve_version_meta(model.site, opts)
    proj = opts.project_title or model.site.project_name or site_display_name(model.site, lang)
    return merge_rack_svgs(
        items,
        title=t("rack_svg_title", lang, proj=proj),
        version=ver,
        mod_date=mdate,
        language=lang,
    )


def main(argv=None) -> int:
    _ensure_utf8_stdio()
    default_lang = normalize_lang(os.environ.get("NETBOX_DRAWIO_LANG", "zh"))
    parser = argparse.ArgumentParser(
        prog="netbox-drawio",
        description=t("cli_desc", default_lang),
    )
    parser.add_argument("--lang", choices=["zh", "en"], default=default_lang, help="Output language: zh or en (env: NETBOX_DRAWIO_LANG)")
    parser.add_argument("--url", default=os.environ.get("NETBOX_URL", "http://127.0.0.1:8000"), help="NetBox URL")
    parser.add_argument("--token", default=os.environ.get("NETBOX_TOKEN", ""), help="NetBox API Token (env: NETBOX_TOKEN)")
    parser.add_argument("--site", default="", help="NetBox Site slug (blank exports all sites)")
    parser.add_argument("--site-id", type=int, default=None, help="NetBox Site ID")
    parser.add_argument("--diagrams", default="logical,physical,security,rack", help="Comma-separated: logical,physical,security,rack")
    parser.add_argument("--tier", choices=["auto", "l2", "l3"], default="auto", help="Logical diagram tier mode")
    parser.add_argument("--routing", choices=["straight", "orthogonal"], default="straight", help="Link routing style: straight or orthogonal")
    parser.add_argument("--corner-style", choices=["rounded", "sharp"], default="rounded", help="Corner style: rounded or sharp")
    parser.add_argument("--title", default="", help="Project/diagram title prefix")
    parser.add_argument("--version", default="", help="Version string, e.g. V1.0")
    parser.add_argument("--author", default="", help="Author")
    parser.add_argument("--reviewer", default="", help="Reviewer")
    parser.add_argument("--show-ip", action="store_true", help="Show management IP on the second line")
    parser.add_argument("--no-ip", action="store_true", help="Hide management IP (backward compatible)")
    parser.add_argument("--show-bandwidth", action="store_true", help="Show bandwidth labels on links")
    parser.add_argument("--no-bandwidth", action="store_true", help="Hide bandwidth labels (backward compatible)")
    parser.add_argument("--show-ports", action="store_true", help="Show physical port names")
    parser.add_argument("-o", "--output", default="", help="Output .drawio path (default: cwd or --out-dir)")
    parser.add_argument("--out-dir", default=".", help="Output directory")
    parser.add_argument("--split", action="store_true", help="Also export individual .drawio files (logical/physical/security)")
    parser.add_argument("--with-rack-svg", action="store_true", help="Export merged native NetBox rack elevation .svg")
    parser.add_argument("--pdf", action="store_true", help="Also generate A3 landscape vector PDF (.pdf)")
    parser.add_argument("--with-appendix", action="store_true", help="Also generate Markdown appendix (.md)")
    parser.add_argument("--check-only", action="store_true", help="Run compliance & layout checks only without writing files")

    args = parser.parse_args(argv)
    lang = normalize_lang(args.lang)
    if not args.token:
        print(t("cli_err_token", lang), file=sys.stderr)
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
        language=lang,
    )
    result = generate_drawio(model, opts)

    print(t("cli_report_hdr", lang, site=site_display_name(model.site, lang)))
    details_lbl = t("cli_details", lang)
    for item in result.issues:
        icon = {"pass": "[PASS]", "warning": "[WARN]", "error": "[ERR ]"}[item.severity]
        print(f"  {icon} [{item.category}] {item.message} ({item.rule_ref})")
        if item.details:
            print(f"         {details_lbl}: {', '.join(item.details)}")
    from .compliance import run_layout_audit
    layout_probs = run_layout_audit(result.drawio_xml)
    print(t("cli_layout_audit", lang, count=len(layout_probs)))
    for lp in layout_probs[:10]:
        print(f"  [LAYOUT:{lp.kind}] [{lp.page}] {lp.message}")
    print(t(
        "cli_stats", lang,
        devs=len([d for d in model.devices if not d.is_vm]),
        vms=len([d for d in model.devices if d.is_vm]),
        cables=len(model.cables),
        racks=len(model.racks),
    ))

    if args.check_only:
        return 1 if result.error_count else 0

    out_dir = Path(args.out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    out_file = Path(args.output) if args.output else (out_dir / result.filename)
    out_file.parent.mkdir(parents=True, exist_ok=True)
    out_file.write_text(result.drawio_xml, encoding="utf-8")
    print(t("cli_gen_drawio", lang, path=out_file.resolve(), size=out_file.stat().st_size))

    base_name = _safe_base_name(model, opts)
    ver, _, _, _, _ = resolve_version_meta(model.site, opts)

    if args.split:
        for kind in ("logical", "physical", "security"):
            if kind not in diag_list:
                continue
            s_opts = DiagramOptions(**{**opts.__dict__, "diagrams": [kind]})
            s_res = generate_drawio(model, s_opts)
            s_file = out_dir / export_filename(base_name, kind, ver, lang)
            s_file.write_text(s_res.drawio_xml, encoding="utf-8")
            print(t("cli_gen_split", lang, path=s_file.resolve(), size=s_file.stat().st_size))

    rack_svg_text = ""
    if args.with_rack_svg or (args.pdf and "rack" in diag_list and model.racks):
        if model.racks:
            rack_svg_text = _fetch_merged_rack_svg(args.url, args.token, model, opts)
            if args.with_rack_svg:
                svg_file = out_dir / export_filename(base_name, "rack_svg", ver, lang)
                svg_file.write_text(rack_svg_text, encoding="utf-8")
                print(t("cli_gen_svg", lang, path=svg_file.resolve(), size=svg_file.stat().st_size))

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
            title=t("pdf_title", lang, base_name=base_name, version=ver),
            language=lang,
        )
        pdf_file = out_file.with_suffix(".pdf")
        pdf_file.write_bytes(pdf_bytes)
        print(t("cli_gen_pdf", lang, path=pdf_file.resolve(), size=len(pdf_bytes)))

    if args.with_appendix:
        md_file = out_file.with_suffix(".appendix.md")
        md_file.write_text(result.appendix_markdown, encoding="utf-8")
        print(t("cli_gen_appendix", lang, path=md_file.resolve()))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
