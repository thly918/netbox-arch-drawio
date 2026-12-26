"""Collect TopologyModel via NetBox REST API (for standalone host CLI, zero Django dependency)."""

from __future__ import annotations

import json
import urllib.parse
import urllib.request
from typing import Any, Optional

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


class NetBoxAPIClient:
    def __init__(self, base_url: str, token: str, timeout: int = 20):
        self.base_url = base_url.rstrip("/")
        self.token = token.strip()
        self.timeout = timeout

    def _auth_header(self) -> str:
        # Support both NetBox v2 (nbt_...) Bearer token and legacy Token
        if self.token.startswith("Bearer ") or self.token.startswith("Token "):
            return self.token
        if self.token.startswith("nbt_"):
            return f"Bearer {self.token}"
        return f"Token {self.token}"

    def get_json(self, path: str, params: Optional[dict[str, Any]] = None) -> dict[str, Any]:
        if path.startswith("http://") or path.startswith("https://"):
            url = path
        else:
            url = f"{self.base_url}/api/{path.lstrip('/')}"
            if params:
                q = urllib.parse.urlencode({k: v for k, v in params.items() if v is not None})
                if q:
                    url = f"{url}?{q}"
        req = urllib.request.Request(
            url,
            headers={
                "Authorization": self._auth_header(),
                "Accept": "application/json",
                "User-Agent": "netbox-arch-drawio/1.0",
            },
        )
        with urllib.request.urlopen(req, timeout=self.timeout) as resp:
            return json.loads(resp.read().decode("utf-8"))

    def list_all(self, path: str, params: Optional[dict[str, Any]] = None) -> list[dict[str, Any]]:
        p = dict(params or {})
        p.setdefault("limit", 200)
        results: list[dict[str, Any]] = []
        data = self.get_json(path, p)
        results.extend(data.get("results", []))
        nxt = data.get("next")
        while nxt:
            data = self.get_json(nxt)
            results.extend(data.get("results", []))
            nxt = data.get("next")
        return results


def _cf(d: dict[str, Any], key: str, default=""):
    cfs = d.get("custom_fields") or {}
    val = cfs.get(key)
    if isinstance(val, dict) and "value" in val:
        val = val.get("value")
    return default if val is None else val


def _val(obj: Any) -> str:
    if isinstance(obj, dict):
        return str(obj.get("value") or obj.get("label") or "")
    return str(obj or "")


def collect_from_api(
    base_url: str,
    token: str,
    site_slug: Optional[str] = None,
    site_id: Optional[int] = None,
) -> TopologyModel:
    cli = NetBoxAPIClient(base_url, token)

    site_obj: Optional[dict[str, Any]] = None
    if site_id:
        site_obj = cli.get_json(f"dcim/sites/{site_id}/")
    elif site_slug:
        sites = cli.list_all("dcim/sites/", {"slug": site_slug})
        site_obj = sites[0] if sites else None

    if site_obj:
        site_meta = SiteMeta(
            id=site_obj["id"],
            name=site_obj["name"],
            slug=site_obj["slug"],
            project_name=str(_cf(site_obj, "arch_project_name", "")),
            doc_version=str(_cf(site_obj, "arch_doc_version", "")) or "V1.0",
            author=str(_cf(site_obj, "arch_author", "")),
            reviewer=str(_cf(site_obj, "arch_reviewer", "")),
            revision_note=str(_cf(site_obj, "arch_revision_note", "")),
            description=site_obj.get("description") or "",
        )
    else:
        site_meta = SiteMeta(name="全部站点", slug="all")

    site_filter = {"site_id": site_meta.id} if site_meta.id else {}

    # Preload device-type u_height values (brief device_type in /dcim/devices/ omits u_height)
    dtype_u_height: dict[int, float] = {}
    for dt in cli.list_all("dcim/device-types/"):
        if dt.get("id") is not None and dt.get("u_height") is not None:
            dtype_u_height[int(dt["id"])] = float(dt["u_height"])

    # Interfaces grouped by device
    ifaces_by_dev: dict[int, list[InterfaceInfo]] = {}
    iface_by_id: dict[int, InterfaceInfo] = {}
    for it in cli.list_all("dcim/interfaces/", site_filter):
        dev = it.get("device") or {}
        did = dev.get("id")
        if not did:
            continue
        uv = it.get("untagged_vlan") or {}
        lag = it.get("lag") or {}
        info = InterfaceInfo(
            id=int(it["id"]),
            name=it["name"],
            if_type=_val(it.get("type")),
            speed_kbps=it.get("speed"),
            mgmt_only=bool(it.get("mgmt_only")),
            lag_name=lag.get("name", "") if isinstance(lag, dict) else "",
            vlan_vid=uv.get("vid") if isinstance(uv, dict) else None,
            vlan_name=uv.get("name", "") if isinstance(uv, dict) else "",
            description=it.get("description") or "",
        )
        ifaces_by_dev.setdefault(int(did), []).append(info)
        iface_by_id[info.id] = info

    # Devices
    devices: list[DeviceNode] = []
    device_ids: set[int] = set()
    dev_by_rack: dict[int, list[DeviceNode]] = {}
    for d in cli.list_all("dcim/devices/", {"ordering": "id", **site_filter}):
        did = int(d["id"])
        device_ids.add(did)
        role = d.get("role") or {}
        dtype = d.get("device_type") or {}
        mfr = dtype.get("manufacturer") or {}
        site = d.get("site") or {}
        rack = d.get("rack") or {}
        tenant = d.get("tenant") or {}
        ip4 = d.get("primary_ip4") or {}

        icon_key = infer_icon_key(
            role_slug=role.get("slug", ""),
            role_name=role.get("name", ""),
            device_name=d["name"],
            is_vm=False,
            custom_icon=str(_cf(d, "arch_icon", "")),
        )
        net_layer = infer_net_layer(
            role_slug=role.get("slug", ""),
            role_name=role.get("name", ""),
            device_name=d["name"],
            icon_key=icon_key,
            is_vm=False,
            custom_layer=str(_cf(d, "arch_net_layer", "")),
        )
        sec_zone = infer_security_zone(
            device_name=d["name"],
            tenant_name=tenant.get("name", ""),
            net_layer=net_layer,
            icon_key=icon_key,
            custom_zone=str(_cf(d, "arch_security_zone", "")),
        )
        dt_id = dtype.get("id")
        if dt_id is not None and int(dt_id) in dtype_u_height:
            u_h = dtype_u_height[int(dt_id)]
        else:
            u_h = float(dtype.get("u_height") or 1.0)
        node = DeviceNode(
            id=did,
            name=d["name"],
            role_slug=role.get("slug", ""),
            role_name=role.get("name", ""),
            device_type=dtype.get("model", ""),
            manufacturer=mfr.get("name", ""),
            site_id=site.get("id"),
            site_name=site.get("name", ""),
            rack_id=rack.get("id"),
            rack_name=rack.get("name", ""),
            position=float(d["position"]) if d.get("position") is not None else None,
            u_height=u_h,
            face=_val(d.get("face")) or "front",
            primary_ip=ip4.get("address", ""),
            status=_val(d.get("status")) or "active",
            net_layer=net_layer,
            security_zone=sec_zone,
            icon_key=icon_key,
            layer_badge=str(_cf(d, "arch_layer_badge", "")),
            app_desc=str(_cf(d, "arch_app_desc", "")),
            is_vm=False,
            interfaces=ifaces_by_dev.get(did, []),
            netbox_url=d.get("display_url", ""),
        )
        devices.append(node)
        if rack.get("id"):
            dev_by_rack.setdefault(int(rack["id"]), []).append(node)

    # VMs
    for vm in cli.list_all("virtualization/virtual-machines/", {"ordering": "id", **site_filter}):
        role = vm.get("role") or {}
        site = vm.get("site") or {}
        cluster = vm.get("cluster") or {}
        tenant = vm.get("tenant") or {}
        ip4 = vm.get("primary_ip4") or {}
        icon_key = infer_icon_key(
            role_slug=role.get("slug", ""),
            role_name=role.get("name", ""),
            device_name=vm["name"],
            is_vm=True,
            custom_icon=str(_cf(vm, "arch_icon", "")),
        )
        net_layer = infer_net_layer(
            role_slug=role.get("slug", ""),
            role_name=role.get("name", ""),
            device_name=vm["name"],
            icon_key=icon_key,
            is_vm=True,
            custom_layer=str(_cf(vm, "arch_net_layer", "")),
        )
        sec_zone = infer_security_zone(
            device_name=vm["name"],
            tenant_name=tenant.get("name", ""),
            net_layer=net_layer,
            icon_key=icon_key,
            custom_zone=str(_cf(vm, "arch_security_zone", "")),
        )
        devices.append(
            DeviceNode(
                id=int(vm["id"]),
                name=vm["name"],
                role_slug=role.get("slug", ""),
                role_name=role.get("name", ""),
                site_id=site.get("id"),
                site_name=site.get("name", ""),
                primary_ip=ip4.get("address", ""),
                status=_val(vm.get("status")) or "active",
                net_layer=net_layer,
                security_zone=sec_zone,
                icon_key=icon_key,
                app_desc=str(_cf(vm, "arch_app_desc", "")),
                is_vm=True,
                cluster_name=cluster.get("name", ""),
            )
        )

    # Cables
    cables: list[CableLink] = []
    for c in cli.list_all("dcim/cables/", {"ordering": "id", **site_filter}):
        a_list = c.get("a_terminations") or []
        b_list = c.get("b_terminations") or []
        if not a_list or not b_list:
            continue
        ta, tb = a_list[0], b_list[0]
        if ta.get("object_type") != "dcim.interface" or tb.get("object_type") != "dcim.interface":
            continue
        oa, ob = ta.get("object") or {}, tb.get("object") or {}
        da, db = oa.get("device") or {}, ob.get("device") or {}
        if not da.get("id") or not db.get("id"):
            continue
        if int(da["id"]) not in device_ids or int(db["id"]) not in device_ids:
            continue
        ia = iface_by_id.get(int(ta["object_id"]))
        ib = iface_by_id.get(int(tb["object_id"]))
        cables.append(
            CableLink(
                id=int(c["id"]),
                a_device_id=int(da["id"]),
                a_device_name=da.get("name", ""),
                a_interface=oa.get("name", ""),
                b_device_id=int(db["id"]),
                b_device_name=db.get("name", ""),
                b_interface=ob.get("name", ""),
                a_if_type=ia.if_type if ia else "",
                b_if_type=ib.if_type if ib else "",
                a_speed_kbps=ia.speed_kbps if ia else None,
                b_speed_kbps=ib.speed_kbps if ib else None,
                a_mgmt_only=ia.mgmt_only if ia else False,
                b_mgmt_only=ib.mgmt_only if ib else False,
                a_lag_name=ia.lag_name if ia else "",
                b_lag_name=ib.lag_name if ib else "",
                cable_type=_val(c.get("type")),
                status=_val(c.get("status")) or "connected",
                color=c.get("color") or "",
                label=c.get("label") or "",
                link_plane=str(_cf(c, "arch_link_plane", "")),
                bandwidth=str(_cf(c, "arch_bandwidth", "")),
                ha_role=str(_cf(c, "arch_ha_role", "")),
                bond_group=str(_cf(c, "arch_bond_group", "")),
                is_vpn=bool(_cf(c, "arch_is_vpn", False)),
                protocol=str(_cf(c, "arch_protocol", "")),
            )
        )

    # Native WirelessLinks
    try:
        for wl in cli.list_all("wireless/wireless-links/"):
            ia = wl.get("interface_a") or {}
            ib = wl.get("interface_b") or {}
            da = ia.get("device") or {}
            db = ib.get("device") or {}
            if not da.get("id") or not db.get("id"):
                continue
            if int(da["id"]) not in device_ids or int(db["id"]) not in device_ids:
                continue
            cables.append(
                CableLink(
                    id=1_000_000 + int(wl["id"]),
                    a_device_id=int(da["id"]),
                    a_device_name=da.get("name", ""),
                    a_interface=ia.get("name", ""),
                    b_device_id=int(db["id"]),
                    b_device_name=db.get("name", ""),
                    b_interface=ib.get("name", ""),
                    cable_type="wireless",
                    status=_val(wl.get("status")) or "connected",
                    link_plane="wireless",
                    bandwidth=wl.get("ssid") or "Wi-Fi",
                )
            )
    except Exception:
        pass

    # Racks
    racks = [
        RackInfo(
            id=int(r["id"]),
            name=r["name"],
            site_name=(r.get("site") or {}).get("name", ""),
            u_height=int(r.get("u_height") or 42),
            description=r.get("description") or "",
            devices=dev_by_rack.get(int(r["id"]), []),
        )
        for r in cli.list_all("dcim/racks/", site_filter)
    ]

    # VLANs & Prefixes
    raw_vlans = cli.list_all("ipam/vlans/", site_filter)
    site_vlan_ids = {int(v["id"]) for v in raw_vlans if v.get("id") is not None}
    vlans = [
        VlanInfo(
            vid=int(v["vid"]),
            name=v["name"],
            status=_val(v.get("status")) or "active",
            site_name=(v.get("site") or {}).get("name", ""),
            role=(v.get("role") or {}).get("name", ""),
            description=v.get("description") or "",
        )
        for v in raw_vlans
    ]
    prefixes: list[PrefixInfo] = []
    for p in cli.list_all("ipam/prefixes/"):
        if site_meta.id is not None:
            scope_obj = p.get("scope") or {}
            is_site_scope = (
                p.get("scope_type") == "dcim.site"
                and scope_obj.get("id") == site_meta.id
            )
            vlan_obj = p.get("vlan") or {}
            is_site_vlan = vlan_obj.get("id") in site_vlan_ids
            if not (is_site_scope or is_site_vlan):
                continue
        prefixes.append(
            PrefixInfo(
                prefix=p["prefix"],
                status=_val(p.get("status")) or "active",
                vlan_vid=(p.get("vlan") or {}).get("vid"),
                vlan_name=(p.get("vlan") or {}).get("name", ""),
                vrf=(p.get("vrf") or {}).get("name", ""),
                description=p.get("description") or "",
            )
        )

    return TopologyModel(
        site=site_meta,
        devices=devices,
        cables=cables,
        racks=racks,
        prefixes=prefixes,
        vlans=vlans,
        netbox_base_url=base_url,
    )
