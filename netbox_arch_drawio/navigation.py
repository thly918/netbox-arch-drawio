"""NetBox sidebar menu registration for network architecture diagram export."""

from netbox.plugins import PluginMenu, PluginMenuItem

menu = PluginMenu(
    label="网络架构图导出",
    icon_class="mdi mdi-vector-polyline",
    groups=(
        (
            "架构图工具",
            (
                PluginMenuItem(
                    link="plugins:netbox_arch_drawio:export",
                    link_text="生成 Draw.io 架构图",
                    permissions=["dcim.view_site", "dcim.view_device"],
                ),
            ),
        ),
    ),
)
