"""NetBox Web views for Draw.io generation, native rack SVG & PDF archive export."""

from __future__ import annotations

import json
import os
import urllib.error
import urllib.parse
import urllib.request

from django.contrib.auth.mixins import LoginRequiredMixin, PermissionRequiredMixin
from django.http import HttpResponse
from django.shortcuts import get_object_or_404, render
from django.urls import reverse
from django.views import View
from dcim.models import Rack, Site

from .collector_orm import collect_from_orm
from .forms import DIAGRAM_CHOICES, ArchDrawioExportForm
from .generator import generate_drawio
from .models_data import DiagramOptions
from .rack_elevation import fetch_rack_svg_orm, merge_rack_svgs
from .renderers.xml_builder import resolve_version_meta

DEFAULT_PDF_SERVICE_URL = "http://host.docker.internal:18089/render-pdf"


def _attachment_headers(filename: str, content_type: str) -> dict[str, str]:
    encoded = urllib.parse.quote(filename)
    ascii_fallback = "".join(c if ord(c) < 128 else "_" for c in filename)
    return {
        "Content-Type": content_type,
        "Content-Disposition": f'attachment; filename="{ascii_fallback}"; filename*=UTF-8\'\'{encoded}',
    }


def _safe_base_name(model, opts: DiagramOptions) -> str:
    base_name = (opts.project_title or model.site.project_name or model.site.slug or "netbox").strip()
    return "".join(ch if ch.isalnum() or ch in ("-", "_", ".") or ord(ch) > 127 else "_" for ch in base_name)


def _build_merged_rack_svg(request, site_obj, model, opts: DiagramOptions) -> str:
    qs = Rack.objects.select_related("site").order_by("name")
    if hasattr(qs, "restrict"):
        qs = qs.restrict(request.user, "view")
    if site_obj:
        qs = qs.filter(site=site_obj)
    base_url = request.build_absolute_uri("/")
    rack_items = []
    for rack in qs:
        svg = fetch_rack_svg_orm(rack, user=request.user, base_url=base_url)
        rack_items.append((rack.name, int(rack.u_height or 42), svg))
    ver, mdate, _, _, _ = resolve_version_meta(model.site, opts)
    proj = opts.project_title or model.site.project_name or model.site.name
    return merge_rack_svgs(rack_items, title=f"{proj} 机柜立面图（NetBox 原生）", version=ver, mod_date=mdate)


def _call_pdf_service(drawio_xml: str, rack_svg: str, title: str) -> bytes:
    url = os.environ.get("ARCH_PDF_SERVICE_URL", DEFAULT_PDF_SERVICE_URL)
    payload = json.dumps(
        {"drawio_xml": drawio_xml, "rack_svg": rack_svg, "title": title},
        ensure_ascii=False,
    ).encode("utf-8")
    req = urllib.request.Request(
        url,
        data=payload,
        headers={"Content-Type": "application/json; charset=utf-8"},
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=90) as resp:
        data = resp.read()
        if not data.startswith(b"%PDF-"):
            raise RuntimeError("PDF 渲染服务返回了无效内容")
        return data


class ArchRackSvgView(LoginRequiredMixin, PermissionRequiredMixin, View):
    permission_required = ("dcim.view_site", "dcim.view_rack")

    def get(self, request, rack_id: int | None = None):
        base_url = request.build_absolute_uri("/")
        if rack_id is not None:
            qs = Rack.objects.select_related("site")
            if hasattr(qs, "restrict"):
                qs = qs.restrict(request.user, "view")
            rack = get_object_or_404(qs, pk=rack_id)
            svg_xml = fetch_rack_svg_orm(rack, user=request.user, base_url=base_url)
            fname = f"{rack.name}_机柜立面_{int(rack.u_height or 42)}U.svg"
            resp = HttpResponse(svg_xml.encode("utf-8"))
            for k, v in _attachment_headers(fname, "image/svg+xml; charset=utf-8").items():
                resp[k] = v
            return resp

        site_param = request.GET.get("site", "").strip()
        site_obj = Site.objects.filter(pk=int(site_param)).first() if site_param.isdigit() else None
        model = collect_from_orm(site_id=site_obj.pk if site_obj else None, user=request.user)
        opts = DiagramOptions(diagrams=["rack"])
        svg_xml = _build_merged_rack_svg(request, site_obj, model, opts)
        ver, _, _, _, _ = resolve_version_meta(model.site, opts)
        fname = f"{_safe_base_name(model, opts)}_机柜立面_{ver}.svg"
        resp = HttpResponse(svg_xml.encode("utf-8"))
        for k, v in _attachment_headers(fname, "image/svg+xml; charset=utf-8").items():
            resp[k] = v
        return resp


class ArchDrawioExportView(LoginRequiredMixin, PermissionRequiredMixin, View):
    permission_required = ("dcim.view_site", "dcim.view_device")
    template_name = "netbox_arch_drawio/export.html"

    def _context(self, form: ArchDrawioExportForm, model, opts: DiagramOptions, result, pdf_error: str = ""):
        rack_elev_url = reverse("dcim:rack_elevation_list")
        if model.site.id:
            rack_elev_url = f"{rack_elev_url}?site_id={model.site.id}"
        rack_svg_site_url = reverse("plugins:netbox_arch_drawio:rack_svg_site")
        if model.site.id:
            rack_svg_site_url = f"{rack_svg_site_url}?site={model.site.id}"
        return {
            "form": form,
            "diagram_choices": DIAGRAM_CHOICES,
            "selected_diagrams": list(opts.diagrams),
            "bool_opts": {
                "show_ip": opts.show_ip,
                "show_bandwidth": opts.show_bandwidth,
                "show_protocol": opts.show_protocol,
                "show_ports": opts.show_ports,
            },
            "model": model,
            "result": result,
            "phys_count": len([d for d in model.devices if not d.is_vm]),
            "vm_count": len([d for d in model.devices if d.is_vm]),
            "rack_elev_url": rack_elev_url,
            "rack_svg_site_url": rack_svg_site_url,
            "pdf_error": pdf_error,
        }

    def _build_opts_and_model(self, request, form: ArchDrawioExportForm, override_diagrams: list[str] | None = None):
        cd = form.cleaned_data
        site_obj = cd.get("site")
        model = collect_from_orm(
            site_id=site_obj.pk if site_obj else None,
            user=request.user,
        )
        diagrams = override_diagrams if override_diagrams is not None else (cd.get("diagrams") or ["logical", "physical", "security", "rack"])
        opts = DiagramOptions(
            diagrams=list(diagrams),
            force_logical_tier=cd.get("force_logical_tier") or "auto",
            routing_mode=cd.get("routing_mode") or "straight",
            corner_style=cd.get("corner_style") or "rounded",
            project_title=(cd.get("project_title") or "").strip(),
            version=(cd.get("version") or "").strip(),
            author=(cd.get("author") or "").strip(),
            reviewer=(cd.get("reviewer") or "").strip(),
            revision_note=(cd.get("revision_note") or "").strip(),
            show_ip=bool(cd.get("show_ip")),
            show_bandwidth=bool(cd.get("show_bandwidth")),
            show_protocol=bool(cd.get("show_protocol")),
            show_ports=bool(cd.get("show_ports")),
        )
        return site_obj, model, opts

    def get(self, request):
        site_param = request.GET.get("site", "").strip()
        if site_param == "all":
            site_obj = None
        elif site_param.isdigit():
            site_obj = Site.objects.filter(pk=int(site_param)).first()
        else:
            site_obj = Site.objects.order_by("name").first() or Site.objects.first()

        initial = {}
        if site_obj:
            initial["site"] = site_obj.pk
        form = ArchDrawioExportForm(initial=initial)
        opts = DiagramOptions(diagrams=["logical", "physical", "security", "rack"])
        model = collect_from_orm(site_id=site_obj.pk if site_obj else None, user=request.user)
        result = generate_drawio(model, opts)
        return render(request, self.template_name, self._context(form, model, opts, result))

    def post(self, request):
        form = ArchDrawioExportForm(request.POST)
        action = request.POST.get("action", "preview")
        if not form.is_valid():
            selected_diagrams = request.POST.getlist("diagrams") or ["logical", "physical", "security", "rack"]
            return render(
                request,
                self.template_name,
                {
                    "form": form,
                    "diagram_choices": DIAGRAM_CHOICES,
                    "selected_diagrams": selected_diagrams,
                    "bool_opts": {
                        "show_ip": "show_ip" in request.POST,
                        "show_bandwidth": "show_bandwidth" in request.POST,
                        "show_protocol": "show_protocol" in request.POST,
                        "show_ports": "show_ports" in request.POST,
                    },
                },
            )

        single_map = {
            "download_logical": ("logical", "逻辑网络图"),
            "download_physical": ("physical", "物理网络图"),
            "download_security": ("security", "安全架构图"),
        }
        if action in single_map:
            dkind, label = single_map[action]
            _, model, opts = self._build_opts_and_model(request, form, override_diagrams=[dkind])
            result = generate_drawio(model, opts)
            ver, _, _, _, _ = resolve_version_meta(model.site, opts)
            fname = f"{_safe_base_name(model, opts)}_{label}_{ver}.drawio"
            resp = HttpResponse(result.drawio_xml.encode("utf-8"))
            for k, v in _attachment_headers(fname, "application/xml; charset=utf-8").items():
                resp[k] = v
            return resp

        if action == "download_rack_svg":
            site_obj, model, opts = self._build_opts_and_model(request, form)
            svg_xml = _build_merged_rack_svg(request, site_obj, model, opts)
            ver, _, _, _, _ = resolve_version_meta(model.site, opts)
            fname = f"{_safe_base_name(model, opts)}_机柜立面_{ver}.svg"
            resp = HttpResponse(svg_xml.encode("utf-8"))
            for k, v in _attachment_headers(fname, "image/svg+xml; charset=utf-8").items():
                resp[k] = v
            return resp

        site_obj, model, opts = self._build_opts_and_model(request, form)

        if action == "download_pdf":
            drawio_kinds = [k for k in opts.diagrams if k != "rack"]
            include_rack = "rack" in opts.diagrams and bool(model.racks)
            drawio_xml = ""
            pdf_result = None
            if drawio_kinds:
                pdf_opts = DiagramOptions(**{**opts.__dict__, "diagrams": drawio_kinds})
                pdf_result = generate_drawio(model, pdf_opts)
                drawio_xml = pdf_result.drawio_xml
            rack_svg = _build_merged_rack_svg(request, site_obj, model, opts) if include_rack else ""
            ver, _, _, _, _ = resolve_version_meta(model.site, opts)
            pdf_title = f"{_safe_base_name(model, opts)} 网络架构图 ({ver})"
            pdf_name = (
                pdf_result.filename.replace(".drawio", ".pdf")
                if pdf_result is not None
                else f"{_safe_base_name(model, opts)}_网络架构图_{ver}.pdf"
            )
            try:
                pdf_bytes = _call_pdf_service(drawio_xml, rack_svg, pdf_title)
            except (urllib.error.URLError, RuntimeError, TimeoutError) as exc:
                err_result = pdf_result if (pdf_result is not None and opts.diagrams == drawio_kinds) else generate_drawio(model, opts)
                return render(
                    request,
                    self.template_name,
                    self._context(form, model, opts, err_result, pdf_error=f"PDF 渲染服务调用失败：{exc}"),
                    status=502,
                )
            resp = HttpResponse(pdf_bytes)
            for k, v in _attachment_headers(pdf_name, "application/pdf").items():
                resp[k] = v
            return resp

        result = generate_drawio(model, opts)

        if action == "download_drawio":
            resp = HttpResponse(result.drawio_xml.encode("utf-8"))
            for k, v in _attachment_headers(result.filename, "application/xml; charset=utf-8").items():
                resp[k] = v
            return resp

        if action == "download_appendix":
            md_name = result.filename.replace(".drawio", ".附表.md")
            resp = HttpResponse(result.appendix_markdown.encode("utf-8"))
            for k, v in _attachment_headers(md_name, "text/markdown; charset=utf-8").items():
                resp[k] = v
            return resp

        return render(request, self.template_name, self._context(form, model, opts, result))
