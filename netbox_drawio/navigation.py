"""NetBox sidebar menu registration for NetBox Draw.io."""

from netbox.plugins import PluginMenu, PluginMenuItem

menu = PluginMenu(
    label="NetBox Draw.io",
    icon_class="mdi mdi-vector-polyline",
    groups=(
        (
            "Architecture Diagrams",
            (
                PluginMenuItem(
                    link="plugins:netbox_drawio:export",
                    link_text="Generate Architecture Diagrams",
                    permissions=["dcim.view_site", "dcim.view_device"],
                ),
            ),
        ),
    ),
)
