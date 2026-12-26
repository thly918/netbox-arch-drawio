"""Automated NetBox -> Draw.io network architecture diagram generator & NetBox plugin."""

__version__ = "1.0.0"

try:
    from netbox.plugins import PluginConfig
except ImportError:
    PluginConfig = None

if PluginConfig is not None:

    class ArchDrawioConfig(PluginConfig):
        name = "netbox_arch_drawio"
        verbose_name = "网络架构图导出"
        description = "基于 NetBox 拓扑数据自动生成 Draw.io 架构图、原生机柜立面 SVG、A3 矢量 PDF 与拓扑审查报告"
        version = __version__
        author = "NetBox Arch Drawio"
        base_url = "arch-drawio"
        min_version = "4.7.0"
        required_settings = []
        default_settings = {}

    config = ArchDrawioConfig
