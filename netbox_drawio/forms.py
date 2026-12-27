"""Django form for bilingual Draw.io network architecture export options inside NetBox."""

from __future__ import annotations

from django import forms
from dcim.models import Site

from .i18n import LANGUAGE_CHOICES, normalize_lang, t


def get_diagram_choices(lang: str = "zh") -> list[tuple[str, str]]:
    norm = normalize_lang(lang)
    return [
        ("logical", t("ui_diag_logical", norm)),
        ("physical", t("ui_diag_physical", norm)),
        ("security", t("ui_diag_security", norm)),
        ("rack", t("ui_diag_rack", norm)),
    ]


DIAGRAM_CHOICES = get_diagram_choices("zh")


class ArchDrawioExportForm(forms.Form):
    language = forms.ChoiceField(
        choices=LANGUAGE_CHOICES,
        initial="zh",
        required=False,
        label=t("ui_lang_label", "zh"),
        widget=forms.Select(attrs={"class": "form-select", "id": "id_language"}),
    )
    site = forms.ModelChoiceField(
        queryset=Site.objects.all().order_by("name"),
        required=False,
        empty_label=t("ui_field_site_all", "zh"),
        label=t("ui_field_site", "zh"),
        widget=forms.Select(attrs={"class": "form-select", "id": "id_site"}),
    )
    diagrams = forms.MultipleChoiceField(
        choices=DIAGRAM_CHOICES,
        initial=["logical", "physical", "security", "rack"],
        required=False,
        label=t("ui_field_diagrams", "zh"),
        widget=forms.CheckboxSelectMultiple(),
    )
    force_logical_tier = forms.ChoiceField(
        choices=[
            ("auto", t("ui_tier_auto", "zh")),
            ("l2", t("ui_tier_l2", "zh")),
            ("l3", t("ui_tier_l3", "zh")),
        ],
        initial="auto",
        label=t("ui_field_tier", "zh"),
        widget=forms.Select(attrs={"class": "form-select"}),
    )
    routing_mode = forms.ChoiceField(
        choices=[
            ("straight", t("ui_routing_straight", "zh")),
            ("orthogonal", t("ui_routing_ortho", "zh")),
        ],
        initial="straight",
        required=False,
        label=t("ui_field_routing", "zh"),
        widget=forms.Select(attrs={"class": "form-select"}),
    )
    corner_style = forms.ChoiceField(
        choices=[
            ("rounded", t("ui_corner_rounded", "zh")),
            ("sharp", t("ui_corner_sharp", "zh")),
        ],
        initial="rounded",
        required=False,
        label=t("ui_field_corner", "zh"),
        widget=forms.Select(attrs={"class": "form-select"}),
    )
    project_title = forms.CharField(
        required=False,
        label=t("ui_field_title", "zh"),
        widget=forms.TextInput(attrs={"class": "form-control", "placeholder": t("ui_field_title_ph", "zh")}),
    )
    version = forms.CharField(
        required=False,
        label=t("ui_field_version", "zh"),
        widget=forms.TextInput(attrs={"class": "form-control", "placeholder": "V1.0 / V1.1 / V2.0"}),
    )
    author = forms.CharField(
        required=False,
        label=t("ui_field_author", "zh"),
        widget=forms.TextInput(attrs={"class": "form-control"}),
    )
    reviewer = forms.CharField(
        required=False,
        label=t("ui_field_reviewer", "zh"),
        widget=forms.TextInput(attrs={"class": "form-control"}),
    )
    revision_note = forms.CharField(
        required=False,
        label=t("ui_field_revnote", "zh"),
        widget=forms.TextInput(attrs={"class": "form-control", "placeholder": t("ui_field_revnote_ph", "zh")}),
    )
    show_ip = forms.BooleanField(required=False, initial=False, label=t("ui_field_show_ip", "zh"))
    show_bandwidth = forms.BooleanField(required=False, initial=False, label=t("ui_field_show_bw", "zh"))
    show_protocol = forms.BooleanField(required=False, initial=True, label=t("ui_field_show_proto", "zh"))
    show_ports = forms.BooleanField(required=False, initial=False, label=t("ui_field_show_ports", "zh"))

    def __init__(self, *args, lang: str = "zh", **kwargs):
        super().__init__(*args, **kwargs)
        self.lang = normalize_lang(lang)
        self.fields["language"].label = t("ui_lang_label", self.lang)
        self.fields["site"].label = t("ui_field_site", self.lang)
        self.fields["site"].empty_label = t("ui_field_site_all", self.lang)
        self.fields["diagrams"].label = t("ui_field_diagrams", self.lang)
        self.fields["diagrams"].choices = get_diagram_choices(self.lang)
        self.fields["force_logical_tier"].label = t("ui_field_tier", self.lang)
        self.fields["force_logical_tier"].choices = [
            ("auto", t("ui_tier_auto", self.lang)),
            ("l2", t("ui_tier_l2", self.lang)),
            ("l3", t("ui_tier_l3", self.lang)),
        ]
        self.fields["routing_mode"].label = t("ui_field_routing", self.lang)
        self.fields["routing_mode"].choices = [
            ("straight", t("ui_routing_straight", self.lang)),
            ("orthogonal", t("ui_routing_ortho", self.lang)),
        ]
        self.fields["corner_style"].label = t("ui_field_corner", self.lang)
        self.fields["corner_style"].choices = [
            ("rounded", t("ui_corner_rounded", self.lang)),
            ("sharp", t("ui_corner_sharp", self.lang)),
        ]
        self.fields["project_title"].label = t("ui_field_title", self.lang)
        self.fields["project_title"].widget.attrs["placeholder"] = t("ui_field_title_ph", self.lang)
        self.fields["version"].label = t("ui_field_version", self.lang)
        self.fields["author"].label = t("ui_field_author", self.lang)
        self.fields["reviewer"].label = t("ui_field_reviewer", self.lang)
        self.fields["revision_note"].label = t("ui_field_revnote", self.lang)
        self.fields["revision_note"].widget.attrs["placeholder"] = t("ui_field_revnote_ph", self.lang)
        self.fields["show_ip"].label = t("ui_field_show_ip", self.lang)
        self.fields["show_bandwidth"].label = t("ui_field_show_bw", self.lang)
        self.fields["show_protocol"].label = t("ui_field_show_proto", self.lang)
        self.fields["show_ports"].label = t("ui_field_show_ports", self.lang)
