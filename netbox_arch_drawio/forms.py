"""Django form for Draw.io network architecture export options inside NetBox."""

from django import forms
from dcim.models import Site

from .models_data import CORNER_STYLE_CHOICES, ROUTING_MODE_CHOICES

DIAGRAM_CHOICES = [
    ("logical", "1. 逻辑网络架构图（自动识别二层扁平 / 三层架构）"),
    ("physical", "2. 物理网络架构图（多平面分色 / 动态端口 / Bond聚合）"),
    ("security", "3. 安全架构图（纯数据驱动安全域 / 真实链路 / 审计）"),
    ("rack", "4. 原生机柜立面图（合并 .drawio 附机柜页 / PDF 归档附原生 SVG 页）"),
]


class ArchDrawioExportForm(forms.Form):
    site = forms.ModelChoiceField(
        queryset=Site.objects.all().order_by("name"),
        required=False,
        empty_label="全部站点（合并导出）",
        label="目标站点",
        widget=forms.Select(attrs={"class": "form-select", "id": "id_site"}),
    )
    diagrams = forms.MultipleChoiceField(
        choices=DIAGRAM_CHOICES,
        initial=["logical", "physical", "security", "rack"],
        required=False,
        label="生成图纸页签",
        widget=forms.CheckboxSelectMultiple(),
    )
    force_logical_tier = forms.ChoiceField(
        choices=[
            ("auto", "自动判别（有汇聚设备画三层，否则画二层扁平）"),
            ("l2", "强制二层扁平架构"),
            ("l3", "强制三层架构"),
        ],
        initial="auto",
        label="逻辑图架构层级",
        widget=forms.Select(attrs={"class": "form-select"}),
    )
    routing_mode = forms.ChoiceField(
        choices=ROUTING_MODE_CHOICES,
        initial="straight",
        required=False,
        label="连线走线风格",
        widget=forms.Select(attrs={"class": "form-select"}),
    )
    corner_style = forms.ChoiceField(
        choices=CORNER_STYLE_CHOICES,
        initial="rounded",
        required=False,
        label="折线拐角样式",
        widget=forms.Select(attrs={"class": "form-select"}),
    )
    project_title = forms.CharField(
        required=False,
        label="项目/系统名称（留空读取站点属性）",
        widget=forms.TextInput(attrs={"class": "form-control", "placeholder": "留空则读取站点默认项目名称"}),
    )
    version = forms.CharField(
        required=False,
        label="图纸版本号（留空读取站点属性，默认 V1.0）",
        widget=forms.TextInput(attrs={"class": "form-control", "placeholder": "V1.0 / V1.1 / V2.0"}),
    )
    author = forms.CharField(
        required=False,
        label="编制人",
        widget=forms.TextInput(attrs={"class": "form-control"}),
    )
    reviewer = forms.CharField(
        required=False,
        label="审核/批准人",
        widget=forms.TextInput(attrs={"class": "form-control"}),
    )
    revision_note = forms.CharField(
        required=False,
        label="本次修改说明（写入图签与附表）",
        widget=forms.TextInput(attrs={"class": "form-control", "placeholder": "例：V1.0 初版发布"}),
    )
    show_ip = forms.BooleanField(required=False, initial=False, label="节点显示管理 IP（10pt 第二行）")
    show_bandwidth = forms.BooleanField(required=False, initial=False, label="链路显示带宽/速率标注")
    show_protocol = forms.BooleanField(required=False, initial=True, label="链路显示协议/数据流标注")
    show_ports = forms.BooleanField(required=False, initial=False, label="物理连线显示两端接口名")
