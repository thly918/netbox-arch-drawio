"""Automated NetBox -> Draw.io network architecture diagram generator & NetBox plugin."""

__version__ = "1.1.0"

try:
    from netbox.plugins import PluginConfig
except ImportError:
    PluginConfig = None

if PluginConfig is not None:

    class NetBoxDrawioConfig(PluginConfig):
        name = "netbox_drawio"
        verbose_name = "NetBox Draw.io"
        description = (
            "Automated bilingual (ZH/EN) Draw.io network architecture diagram, "
            "native rack SVG, and vector A3 PDF generator for NetBox 4.7+"
        )
        version = __version__
        author = "netbox-drawio contributors"
        base_url = "drawio"
        min_version = "4.7.0"
        required_settings = []
        default_settings = {}

    config = NetBoxDrawioConfig
