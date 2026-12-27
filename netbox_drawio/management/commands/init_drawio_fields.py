"""Idempotent NetBox management command to initialize generic arch_* custom fields."""

from __future__ import annotations

from django.core.management.base import BaseCommand
from django.db import transaction

from netbox_drawio.models_data import (
    HA_ROLE_CHOICES,
    ICON_CHOICES,
    LAYER_BADGE_CHOICES,
    LINK_PLANE_CHOICES,
    NET_LAYER_CHOICES,
    SECURITY_ZONE_CHOICES,
)


def init_arch_drawio_fields() -> dict[str, int]:
    """Create or update the 6 ChoiceSets and 16 CustomFields idempotently."""
    from core.models import ObjectType
    from dcim.models import Cable, Device, Site
    from extras.models import CustomField, CustomFieldChoiceSet
    from virtualization.models import VirtualMachine

    def upsert_choices(name: str, choices: list[tuple[str, str]], desc: str = "") -> tuple[CustomFieldChoiceSet, bool]:
        return CustomFieldChoiceSet.objects.update_or_create(
            name=name,
            defaults={
                "description": desc,
                "extra_choices": [[k, v] for k, v in choices],
                "order_alphabetically": False,
            },
        )

    with transaction.atomic():
        cs_specs = [
            ("架构_网络层级", NET_LAYER_CHOICES, "网络拓扑分层"),
            ("架构_安全域分区", SECURITY_ZONE_CHOICES, "安全域与业务分区"),
            ("架构_标准图标", ICON_CHOICES, "网络设备与组件标准图标"),
            ("架构_设备层级标识", LAYER_BADGE_CHOICES, "L2/L3 设备层级标识"),
            ("架构_链路平面", LINK_PLANE_CHOICES, "物理/逻辑/安全链路平面分类"),
            ("架构_主备标识", HA_ROLE_CHOICES, "主备与 HA 同步标识"),
        ]
        cs_map: dict[str, CustomFieldChoiceSet] = {}
        cs_created = 0
        for name, choices, desc in cs_specs:
            cs, created = upsert_choices(name, choices, desc)
            cs_map[name] = cs
            if created:
                cs_created += 1

        ot_dev = ObjectType.objects.get_for_model(Device)
        ot_vm = ObjectType.objects.get_for_model(VirtualMachine)
        ot_cable = ObjectType.objects.get_for_model(Cable)
        ot_site = ObjectType.objects.get_for_model(Site)

        cf_specs = [
            # Device & VM fields
            ("arch_net_layer", "select", "网络层级", "架构图属性", [ot_dev, ot_vm], cs_map["架构_网络层级"], 100, "决定设备在逻辑图/物理图/安全图中的所属层次"),
            ("arch_security_zone", "select", "安全域/业务分区", "架构图属性", [ot_dev, ot_vm], cs_map["架构_安全域分区"], 110, "决定设备归属的彩色虚线分区框与安全域"),
            ("arch_icon", "select", "标准设备图标", "架构图属性", [ot_dev, ot_vm], cs_map["架构_标准图标"], 120, "留空则按设备角色或名称自动匹配内置标准图标"),
            ("arch_layer_badge", "select", "L2/L3 标识", "架构图属性", [ot_dev], cs_map["架构_设备层级标识"], 130, "在设备名旁标注 L2/L3/核心汇聚层级标识"),
            ("arch_app_desc", "text", "应用系统/功能描述", "架构图属性", [ot_dev, ot_vm], None, 140, "在逻辑图或安全图中标注系统功能描述"),
            # Cable fields
            ("arch_link_plane", "select", "链路平面/类型", "架构图属性", [ot_cable], cs_map["架构_链路平面"], 200, "决定物理/逻辑/安全图连线颜色与线型"),
            ("arch_bandwidth", "text", "带宽标注", "架构图属性", [ot_cable], None, 210, "如 10GE / GE / LACP，2×10 Gbit/s，总带宽≥20 Gbit/s"),
            ("arch_ha_role", "select", "主备/HA标识", "架构图属性", [ot_cable], cs_map["架构_主备标识"], 220, "区分主/备/HA同步链路"),
            ("arch_bond_group", "text", "聚合/Bond组号", "架构图属性", [ot_cable], None, 230, "如 bond0 / 1,3 / 2,4（用于物理图绘制聚合椭圆与编号块）"),
            ("arch_is_vpn", "boolean", "VPN/加密通道", "架构图属性", [ot_cable], None, 240, "在链路上叠加锁形加密标识"),
            ("arch_protocol", "text", "协议/数据流标注", "架构图属性", [ot_cable], None, 250, "如 HTTP/443、JDBC/5432、SNMP/161"),
            # Site fields
            ("arch_project_name", "text", "项目/系统名称", "架构图签信息", [ot_site], None, 300, "作为图纸主标题前缀与归档文件名"),
            ("arch_doc_version", "text", "图纸版本号", "架构图签信息", [ot_site], None, 310, "格式：V1.0 / V1.1 / V2.0"),
            ("arch_author", "text", "编制人", "架构图签信息", [ot_site], None, 320, "图签编制人"),
            ("arch_reviewer", "text", "审核/批准人", "架构图签信息", [ot_site], None, 330, "图签审核人"),
            ("arch_revision_note", "longtext", "修改记录", "架构图签信息", [ot_site], None, 340, "填写修改时间、版本说明与修改原因"),
        ]

        cf_created = 0
        for name, ctype, label, group_name, ots, choice_set, weight, desc in cf_specs:
            cf, created = CustomField.objects.update_or_create(
                name=name,
                defaults={
                    "type": ctype,
                    "label": label,
                    "group_name": group_name,
                    "choice_set": choice_set,
                    "weight": weight,
                    "description": desc,
                    "required": False,
                },
            )
            cf.object_types.set(ots)
            if created:
                cf_created += 1

    return {
        "choice_sets": len(cs_specs),
        "choice_sets_created": cs_created,
        "custom_fields": len(cf_specs),
        "custom_fields_created": cf_created,
    }


init_drawio_fields = init_arch_drawio_fields


class Command(BaseCommand):
    help = "Idempotently create or update arch_* CustomFieldChoiceSets and CustomFields for netbox_drawio."

    def handle(self, *args, **options):
        stats = init_drawio_fields()
        self.stdout.write(
            self.style.SUCCESS(
                "Initialized netbox_drawio schema: "
                f"{stats['choice_sets']} choice sets ({stats['choice_sets_created']} created), "
                f"{stats['custom_fields']} custom fields ({stats['custom_fields_created']} created)."
            )
        )
