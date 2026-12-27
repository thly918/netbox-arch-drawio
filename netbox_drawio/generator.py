"""Top-level orchestrator: NetBox TopologyModel -> multi-page .drawio XML + report."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Optional

from .compliance import generate_appendix_markdown, run_compliance_check
from .i18n import export_filename, get_lang
from .icon_library import get_icon_library
from .models_data import ComplianceIssue, DiagramOptions, TopologyModel
from .renderers.logical import render_logical_diagram
from .renderers.physical import render_physical_diagram
from .renderers.rack import render_rack_diagram
from .renderers.security import render_security_diagram
from .renderers.xml_builder import create_mxfile, resolve_version_meta, to_xml_string


@dataclass
class GenerationResult:
    filename: str
    drawio_xml: str
    issues: list[ComplianceIssue]
    appendix_markdown: str

    @property
    def error_count(self) -> int:
        return sum(1 for i in self.issues if i.severity == "error")

    @property
    def warning_count(self) -> int:
        return sum(1 for i in self.issues if i.severity == "warning")


def generate_drawio(
    model: TopologyModel,
    options: Optional[DiagramOptions] = None,
    icon_lib_path: Optional[str] = None,
) -> GenerationResult:
    opts = options or DiagramOptions()
    icons = get_icon_library(icon_lib_path)
    mxfile = create_mxfile()

    requested = opts.diagrams or ["logical", "physical", "security", "rack"]
    for kind in requested:
        if kind == "logical":
            render_logical_diagram(mxfile, model, icons, opts)
        elif kind == "physical":
            render_physical_diagram(mxfile, model, icons, opts)
        elif kind == "security":
            render_security_diagram(mxfile, model, icons, opts)
        elif kind == "rack":
            render_rack_diagram(mxfile, model, icons, opts)

    xml_str = to_xml_string(mxfile)
    issues = run_compliance_check(model, opts)
    appendix_md = generate_appendix_markdown(model, opts)

    lang = get_lang(opts)
    ver, _, _, _, _ = resolve_version_meta(model.site, opts)
    base_name = (opts.project_title or model.site.project_name or model.site.slug or "netbox").strip()
    safe_name = "".join(ch if ch.isalnum() or ch in ("-", "_", ".") or ord(ch) > 127 else "_" for ch in base_name)
    filename = export_filename(safe_name, "merged", ver, lang)

    return GenerationResult(
        filename=filename,
        drawio_xml=xml_str,
        issues=issues,
        appendix_markdown=appendix_md,
    )
