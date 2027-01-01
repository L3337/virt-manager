# Copyright (C) 2027
#
# This work is licensed under the GNU GPLv2 or later.
# See the COPYING file in the top-level directory.

import ipaddress
import os

from virtinst import log


COLLISION_ERROR = "Network is already in use by interface"
DEFAULT_NETWORK_NAME = "default"
ROUTE_FILE = "/proc/net/route"


class NetworkStartCancelled(Exception):
    """
    The user declined to start or remap a virtual network.
    """


def is_collision_error(error):
    return COLLISION_ERROR in str(error)


def _le_hex_to_ipv4(value):
    packed = int(value, 16).to_bytes(4, "little")
    return ipaddress.IPv4Address(packed)


def parse_host_routes(route_text):
    """
    Parse /proc/net/route text into IPv4 networks.

    The default route is ignored because it covers every address.
    """
    routes = []
    if not route_text:
        return routes

    for line in route_text.splitlines():
        fields = line.split()
        if len(fields) < 8 or fields[0] == "Iface":
            continue
        try:
            dest = _le_hex_to_ipv4(fields[1])
            mask = _le_hex_to_ipv4(fields[7])
        except (ValueError, ipaddress.AddressValueError):
            continue
        if int(dest) == 0 and int(mask) == 0:
            continue
        try:
            route = ipaddress.ip_network("%s/%s" % (dest, mask), strict=False)
            routes.append(route)
        except ValueError:
            continue
    return routes


def read_host_route_text(route_file=ROUTE_FILE):
    if not os.path.exists(route_file):
        return ""
    try:
        with open(route_file) as handle:
            return handle.read()
    except Exception:
        log.debug(
            "Could not read host routes from %s", route_file, exc_info=True
        )
        return ""


def subnet_overlaps_routes(subnet, routes):
    if subnet is None:
        return False
    for route in routes:
        if subnet.overlaps(route):
            return True
    return False


def find_unused_private_subnet(used_networks):
    """
    Return an unused 192.168.x.0/24, preferring 123 through 254.
    """
    used = [net for net in used_networks if net is not None]
    candidates = list(range(123, 255)) + list(range(0, 123))
    for third in candidates:
        candidate = ipaddress.ip_network("192.168.%d.0/24" % third)
        if not any(candidate.overlaps(net) for net in used):
            return candidate
    return None


def ipv4_network_from_xml(xmlobj):
    ipobj = _ipv4_ipobj(xmlobj)
    if not ipobj or not ipobj.address:
        return None
    try:
        if ipobj.prefix:
            spec = "%s/%s" % (ipobj.address, ipobj.prefix)
        elif ipobj.netmask:
            spec = "%s/%s" % (ipobj.address, ipobj.netmask)
        else:
            spec = ipobj.address
        return ipaddress.ip_network(spec, strict=False)
    except ValueError:
        log.debug("Could not parse IPv4 network from XML", exc_info=True)
        return None


def _ipv4_ipobj(xmlobj):
    for ipobj in xmlobj.ips:
        if ipobj.family in (None, "ipv4"):
            return ipobj
    return None


def _remap_ipv4_address(address, old_net, new_net):
    if not address:
        return address
    try:
        ipaddr = ipaddress.ip_address(str(address))
    except ValueError:
        return address
    if ipaddr not in old_net:
        return address
    offset = int(ipaddr) - int(old_net.network_address)
    return str(new_net.network_address + offset)


def rewrite_network_ipv4(xmlobj, new_net):
    """
    Move IPv4 bridge, DHCP, host, and bootp addresses onto new_net.

    The network name and bridge device are left unchanged.
    """
    ipobj = _ipv4_ipobj(xmlobj)
    old_net = ipv4_network_from_xml(xmlobj)
    if not ipobj or old_net is None:
        raise RuntimeError(
            _("The default network has no IPv4 subnet to move.")
        )
    if old_net.prefixlen != 24 or new_net.prefixlen != 24:
        raise RuntimeError(
            _("Only /24 virtual networks can be moved automatically.")
        )

    ipobj.address = _remap_ipv4_address(ipobj.address, old_net, new_net)
    if ipobj.bootp_server:
        ipobj.bootp_server = _remap_ipv4_address(
            ipobj.bootp_server, old_net, new_net
        )
    for dhcp_range in ipobj.ranges:
        dhcp_range.start = _remap_ipv4_address(
            dhcp_range.start, old_net, new_net
        )
        dhcp_range.end = _remap_ipv4_address(dhcp_range.end, old_net, new_net)
    for host in ipobj.hosts:
        host.ip = _remap_ipv4_address(host.ip, old_net, new_net)
    return xmlobj


def _guest_uses_network(vm, netname):
    xmlobjs = []
    try:
        xmlobjs.append(vm.get_xmlobj())
    except Exception:
        log.debug("Could not read guest XML for %s", vm, exc_info=True)
    try:
        xmlobjs.append(vm.get_xmlobj(inactive=True))
    except Exception:
        log.debug(
            "Could not read inactive guest XML for %s", vm, exc_info=True
        )

    for xmlobj in xmlobjs:
        for iface in xmlobj.devices.interface:
            source = iface.source or iface.network
            if iface.type == "network" and source == netname:
                return True
            if iface.network == netname:
                return True
    return False


def guests_use_network(conn, netname):
    try:
        vms = conn.list_vms()
    except Exception:
        log.debug(
            "Could not list guests while checking network use",
            exc_info=True,
        )
        return True
    for vm in vms:
        if _guest_uses_network(vm, netname):
            return True
    return False


def _conn_libvirt_networks(conn, skip_name=None):
    networks = []
    try:
        nets = conn.list_nets()
    except Exception:
        log.debug("Could not list virtual networks", exc_info=True)
        return networks
    for net in nets:
        if skip_name and net.get_name() == skip_name:
            continue
        try:
            cidr, _dhcp = net.get_ipv4_network()
        except Exception:
            log.debug("Could not read IPv4 subnet for %s", net, exc_info=True)
            continue
        if not cidr:
            continue
        try:
            networks.append(ipaddress.ip_network(str(cidr), strict=False))
        except ValueError:
            continue
    return networks


def _used_networks(conn, netobj, routes):
    used = list(routes)
    current = ipv4_network_from_xml(netobj.get_xmlobj(inactive=True))
    if current is not None:
        used.append(current)
    used.extend(_conn_libvirt_networks(conn, skip_name=netobj.get_name()))
    return used


def can_remap_default_network(conn, netobj):
    if not netobj or netobj.get_name() != DEFAULT_NETWORK_NAME:
        return False
    if netobj.is_active():
        return False
    xmlobj = netobj.get_xmlobj(inactive=True)
    subnet = ipv4_network_from_xml(xmlobj)
    if subnet is None or subnet.prefixlen != 24:
        return False
    if guests_use_network(conn, netobj.get_name()):
        return False
    return True


def _host_routes_for_conn(conn, route_text):
    if route_text is not None:
        return parse_host_routes(route_text)
    if conn.is_test() or conn.is_remote():
        return []
    return parse_host_routes(read_host_route_text())


def _remap_default_network(conn, netobj, ask_yes_no, routes, start_error):
    xmlobj = netobj.get_xmlobj(inactive=True)
    current = ipv4_network_from_xml(xmlobj)
    new_net = find_unused_private_subnet(_used_networks(conn, netobj, routes))
    if new_net is None:
        if start_error:
            raise start_error
        raise RuntimeError(
            _("No unused private subnet is available for the default network.")
        )

    current_text = str(current) if current else _("the current subnet")
    accepted = ask_yes_no(
        _("The default virtual network cannot start."),
        _(
            "The default network uses %(current)s, which is already "
            "in use on this computer. Move it to %(new)s and start it?"
        )
        % {"current": current_text, "new": str(new_net)},
    )
    if not accepted:
        raise NetworkStartCancelled(
            _("The default virtual network was not moved.")
        )

    autostart = False
    try:
        autostart = bool(netobj.get_autostart())
    except Exception:
        log.debug(
            "Could not read autostart for default network", exc_info=True
        )

    rewrite_network_ipv4(xmlobj, new_net)
    netobj.define_xml(xmlobj.get_xml())
    try:
        netobj.set_autostart(autostart)
    except Exception:
        log.debug(
            "Could not restore autostart for default network",
            exc_info=True,
        )
    netobj.start()
    log.debug("Moved default network to %s and started it", new_net)


def prepare_virtual_network(
    conn, netobj, ask_yes_no, prompt_start=False, route_text=None
):
    """
    Start an inactive virtual network, remapping default on subnet collision.

    Easy Mode starts the network without a prompt. Advanced Mode asks first.
    """
    if not netobj or netobj.is_active():
        return

    netname = netobj.get_name()
    if prompt_start:
        accepted = ask_yes_no(
            _("Virtual Network is not active."),
            _(
                "Virtual Network '%s' is not active. "
                "Would you like to start the network now?"
            )
            % netname,
        )
        if not accepted:
            raise NetworkStartCancelled(
                _("Virtual Network '%s' is not active.") % netname
            )

    routes = _host_routes_for_conn(conn, route_text)
    subnet = ipv4_network_from_xml(netobj.get_xmlobj(inactive=True))
    overlaps = subnet_overlaps_routes(subnet, routes)
    if can_remap_default_network(conn, netobj) and overlaps:
        _remap_default_network(conn, netobj, ask_yes_no, routes, None)
        return

    try:
        netobj.start()
        log.debug("Started network '%s'", netname)
        return
    except Exception as start_error:
        collision = is_collision_error(start_error)
        if collision and can_remap_default_network(conn, netobj):
            _remap_default_network(
                conn, netobj, ask_yes_no, routes, start_error
            )
            return
        raise
