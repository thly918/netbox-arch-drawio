"""Collect TopologyModel directly from NetBox 4.7 Django ORM."""

from __future__ import annotations

from typing import Optional

from .icon_library import infer_icon_key, infer_net_layer, infer_security_zone
from .models_data import (
    CableLink,
    DeviceNode,
    InterfaceInfo,
    PrefixInfo,
    RackInfo,
    SiteMeta,
    TopologyModel,
    VlanInfo,
)


def _cf(obj, key: str, default=""):
    data = getattr(obj, "custom_field_data", None) or {}
    val = data.get(key)
    return default if val is None else val


def collect_from_orm(
    site_id: Optional[int] = None,
    site_slug: Optional[str] = None,
    user=None,
) -> TopologyModel:
    from dcim.models import Cable, Device, Interface, Rack, Site
    from ipam.models import Prefix, VLAN
    from virtualization.models import VirtualMachine

    site_obj = None
    if site_id:
        site_obj = Site.objects.filter(pk=site_id).first()
    elif site_slug:
        site_obj = Site.objects.filter(slug=site_slug).first()

    if site_obj:
        site_meta = SiteMeta(
            id=site_obj.pk,
            name=site_obj.name,
            slug=site_obj.slug,
            project_name=str(_cf(site_obj, "arch_project_name", "")),
            doc_version=str(_cf(site_obj, "arch_doc_version", "")) or "V1.0",
            author=str(_cf(site_obj, "arch_author", "")),
            reviewer=str(_cf(site_obj, "arch_reviewer", "")),
            revision_note=str(_cf(site_obj, "arch_revision_note", "")),
            description=site_obj.description or "",
        )
    else:
        site_meta = SiteMeta(name="全部站点", slug="all")

    # Devices
    dev_qs = Device.objects.select_related(
        "site", "rack", "role", "device_type", "device_type__manufacturer", "primary_ip4", "tenant"
    ).prefetch_related("interfaces", "interfaces__lag", "interfaces__untagged_vlan")
    if user is not None and hasattr(dev_qs, "restrict"):
        dev_qs = dev_qs.restrict(user, "view")
    if site_obj:
        dev_qs = dev_qs.filter(site=site_obj)

    devices: list[DeviceNode] = []
    device_ids: set[int] = set()
    dev_by_rack: dict[int, list[DeviceNode]] = {}

    for d in dev_qs.order_by("id"):
        device_ids.add(d.pk)
        role_slug = d.role.slug if d.role else ""
        role_name = d.role.name if d.role else ""
        tenant_name = d.tenant.name if d.tenant else ""
        icon_key = infer_icon_key(
            role_slug=role_slug,
            role_name=role_name,
            device_name=d.name,
            is_vm=False,
            custom_icon=str(_cf(d, "arch_icon", "")),
        )
        net_layer = infer_net_layer(
            role_slug=role_slug,
            role_name=role_name,
            device_name=d.name,
            icon_key=icon_key,
            is_vm=False,
            custom_layer=str(_cf(d, "arch_net_layer", "")),
        )
        sec_zone = infer_security_zone(
            device_name=d.name,
            tenant_name=tenant_name,
            net_layer=net_layer,
            icon_key=icon_key,
            custom_zone=str(_cf(d, "arch_security_zone", "")),
        )
        ifaces: list[InterfaceInfo] = []
        for iface in d.interfaces.all():
            ifaces.append(
                InterfaceInfo(
                    id=iface.pk,
                    name=iface.name,
                    if_type=str(iface.type or ""),
                    speed_kbps=iface.speed,
                    mgmt_only=bool(iface.mgmt_only),
                    lag_name=iface.lag.name if iface.lag else "",
                    vlan_vid=iface.untagged_vlan.vid if iface.untagged_vlan else None,
                    vlan_name=iface.untagged_vlan.name if iface.untagged_vlan else "",
                    description=iface.description or "",
                )
            )
        node = DeviceNode(
            id=d.pk,
            name=d.name,
            role_slug=role_slug,
            role_name=role_name,
            device_type=d.device_type.model if d.device_type else "",
            manufacturer=d.device_type.manufacturer.name if (d.device_type and d.device_type.manufacturer) else "",
            site_id=d.site_id,
            site_name=d.site.name if d.site else "",
            rack_id=d.rack_id,
            rack_name=d.rack.name if d.rack else "",
            position=float(d.position) if d.position is not None else None,
            u_height=float(d.device_type.u_height) if (d.device_type and d.device_type.u_height) else 1.0,
            face=str(d.face or "front"),
            primary_ip=str(d.primary_ip4.address) if d.primary_ip4 else "",
            status=str(d.status or "active"),
            net_layer=net_layer,
            security_zone=sec_zone,
            icon_key=icon_key,
            layer_badge=str(_cf(d, "arch_layer_badge", "")),
            app_desc=str(_cf(d, "arch_app_desc", "")),
            is_vm=False,
            interfaces=ifaces,
            netbox_url=d.get_absolute_url() if hasattr(d, "get_absolute_url") else "",
        )
        devices.append(node)
        if d.rack_id:
            dev_by_rack.setdefault(d.rack_id, []).append(node)

    # Virtual Machines (for HCI / Resource Pool & Security Ops)
    vm_qs = VirtualMachine.objects.select_related("site", "cluster", "role", "primary_ip4", "tenant")
    if user is not None and hasattr(vm_qs, "restrict"):
        vm_qs = vm_qs.restrict(user, "view")
    if site_obj:
        vm_qs = vm_qs.filter(site=site_obj)

    for vm in vm_qs.order_by("id"):
        role_slug = vm.role.slug if vm.role else ""
        role_name = vm.role.name if vm.role else ""
        tenant_name = vm.tenant.name if vm.tenant else ""
        icon_key = infer_icon_key(
            role_slug=role_slug,
            role_name=role_name,
            device_name=vm.name,
            is_vm=True,
            custom_icon=str(_cf(vm, "arch_icon", "")),
        )
        net_layer = infer_net_layer(
            role_slug=role_slug,
            role_name=role_name,
            device_name=vm.name,
            icon_key=icon_key,
            is_vm=True,
            custom_layer=str(_cf(vm, "arch_net_layer", "")),
        )
        sec_zone = infer_security_zone(
            device_name=vm.name,
            tenant_name=tenant_name,
            net_layer=net_layer,
            icon_key=icon_key,
            custom_zone=str(_cf(vm, "arch_security_zone", "")),
        )
        devices.append(
            DeviceNode(
                id=vm.pk,
                name=vm.name,
                role_slug=role_slug,
                role_name=role_name,
                site_id=vm.site_id,
                site_name=vm.site.name if vm.site else "",
                primary_ip=str(vm.primary_ip4.address) if vm.primary_ip4 else "",
                status=str(vm.status or "active"),
                net_layer=net_layer,
                security_zone=sec_zone,
                icon_key=icon_key,
                app_desc=str(_cf(vm, "arch_app_desc", "")),
                is_vm=True,
                cluster_name=vm.cluster.name if vm.cluster else "",
            )
        )

    # Cables between collected devices
    cables: list[CableLink] = []
    cable_qs = Cable.objects.all()
    if user is not None and hasattr(cable_qs, "restrict"):
        cable_qs = cable_qs.restrict(user, "view")
    for c in cable_qs.order_by("id"):
        a_terms = [t for t in c.a_terminations if isinstance(t, Interface)]
        b_terms = [t for t in c.b_terminations if isinstance(t, Interface)]
        if not a_terms or not b_terms:
            continue
        ia, ib = a_terms[0], b_terms[0]
        if ia.device_id not in device_ids or ib.device_id not in device_ids:
            continue
        cables.append(
            CableLink(
                id=c.pk,
                a_device_id=ia.device_id,
                a_device_name=ia.device.name,
                a_interface=ia.name,
                b_device_id=ib.device_id,
                b_device_name=ib.device.name,
                b_interface=ib.name,
                a_if_type=str(ia.type or ""),
                b_if_type=str(ib.type or ""),
                a_speed_kbps=ia.speed,
                b_speed_kbps=ib.speed,
                a_mgmt_only=bool(ia.mgmt_only),
                b_mgmt_only=bool(ib.mgmt_only),
                a_lag_name=ia.lag.name if ia.lag else "",
                b_lag_name=ib.lag.name if ib.lag else "",
                cable_type=str(c.type or ""),
                status=str(c.status or "connected"),
                color=str(c.color or ""),
                label=str(c.label or ""),
                link_plane=str(_cf(c, "arch_link_plane", "")),
                bandwidth=str(_cf(c, "arch_bandwidth", "")),
                ha_role=str(_cf(c, "arch_ha_role", "")),
                bond_group=str(_cf(c, "arch_bond_group", "")),
                is_vpn=bool(_cf(c, "arch_is_vpn", False)),
                protocol=str(_cf(c, "arch_protocol", "")),
            )
        )

    # Native WirelessLinks (wireless green dashed links)
    try:
        from wireless.models import WirelessLink
        wl_qs = WirelessLink.objects.select_related("interface_a__device", "interface_b__device")
        if user is not None and hasattr(wl_qs, "restrict"):
            wl_qs = wl_qs.restrict(user, "view")
        for wl in wl_qs.order_by("id"):
            ia, ib = wl.interface_a, wl.interface_b
            if not ia or not ib:
                continue
            if ia.device_id not in device_ids or ib.device_id not in device_ids:
                continue
            cables.append(
                CableLink(
                    id=1_000_000 + wl.pk,
                    a_device_id=ia.device_id,
                    a_device_name=ia.device.name,
                    a_interface=ia.name,
                    b_device_id=ib.device_id,
                    b_device_name=ib.device.name,
                    b_interface=ib.name,
                    a_if_type=str(ia.type or ""),
                    b_if_type=str(ib.type or ""),
                    cable_type="wireless",
                    status=str(wl.status or "connected"),
                    link_plane="wireless",
                    bandwidth=wl.ssid or "Wi-Fi",
                )
            )
    except Exception:
        pass

    # Racks
    rack_qs = Rack.objects.select_related("site")
    if user is not None and hasattr(rack_qs, "restrict"):
        rack_qs = rack_qs.restrict(user, "view")
    if site_obj:
        rack_qs = rack_qs.filter(site=site_obj)
    racks = [
        RackInfo(
            id=r.pk,
            name=r.name,
            site_name=r.site.name if r.site else "",
            u_height=int(r.u_height or 42),
            description=r.description or "",
            devices=dev_by_rack.get(r.pk, []),
        )
        for r in rack_qs.order_by("name")
    ]

    # VLANs & Prefixes
    vlan_qs = VLAN.objects.select_related("site", "role")
    if site_obj:
        vlan_qs = vlan_qs.filter(site=site_obj)
    vlans = [
        VlanInfo(
            vid=v.vid,
            name=v.name,
            status=str(v.status or "active"),
            site_name=v.site.name if v.site else "",
            role=v.role.name if v.role else "",
            description=v.description or "",
        )
        for v in vlan_qs.order_by("vid")
    ]

    prefix_qs = Prefix.objects.select_related("vlan", "vrf", "scope_type")
    prefixes: list[PrefixInfo] = []
    for p in prefix_qs.order_by("prefix"):
        if site_obj:
            is_site_scope = (
                p.scope_type is not None
                and p.scope_type.app_label == "dcim"
                and p.scope_type.model == "site"
                and p.scope_id == site_obj.pk
            )
            is_site_vlan = p.vlan is not None and p.vlan.site_id == site_obj.pk
            if not (is_site_scope or is_site_vlan):
                continue
        prefixes.append(
            PrefixInfo(
                prefix=str(p.prefix),
                status=str(p.status or "active"),
                vlan_vid=p.vlan.vid if p.vlan else None,
                vlan_name=p.vlan.name if p.vlan else "",
                vrf=p.vrf.name if p.vrf else "",
                description=p.description or "",
            )
        )

    return TopologyModel(
        site=site_meta,
        devices=devices,
        cables=cables,
        racks=racks,
        prefixes=prefixes,
        vlans=vlans,
    )
