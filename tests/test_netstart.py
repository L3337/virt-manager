# Copyright (C) 2027
#
# This work is licensed under the GNU GPLv2 or later.
# See the COPYING file in the top-level directory.

import builtins
import ipaddress

import pytest

import virtinst

from virtManager.lib import netstart


if not hasattr(builtins, "_"):
    builtins._ = lambda message: message


NESTED_ROUTES = """
Iface	Destination	Gateway 	Flags	RefCnt	Use	Metric	Mask		MTU	Window	IRTT
enp1s0	00000000	017AA8C0	0003	0	0	100	00000000	0	0	0
enp1s0	007AA8C0	00000000	0001	0	0	100	00FFFFFF	0	0	0
"""

DEFAULT_XML = """
<network>
  <name>default</name>
  <uuid>dd8fe884-6c02-601e-7551-cca97df1c5df</uuid>
  <forward mode='nat'/>
  <bridge name='virbr0' stp='on' delay='0'/>
  <ip address='192.168.122.1' netmask='255.255.255.0'>
    <dhcp>
      <range start='192.168.122.2' end='192.168.122.254'/>
      <host mac='52:54:00:aa:bb:cc' name='guest' ip='192.168.122.10'/>
      <bootp file='pxelinux.0' server='192.168.122.1'/>
    </dhcp>
  </ip>
</network>
"""


class _FakeIface:
    def __init__(self, netname):
        self.type = "network"
        self.source = netname
        self.network = netname


class _FakeGuestXML:
    def __init__(self, netname=None):
        self.devices = self
        self.interface = [_FakeIface(netname)] if netname else []


class _FakeVM:
    def __init__(self, netname=None):
        self._xml = _FakeGuestXML(netname)

    def get_xmlobj(self, inactive=False):
        ignore = inactive
        return self._xml


class _FakeNet:
    def __init__(self, name="default", xml=DEFAULT_XML, start_error=None):
        self._name = name
        self._xml = xml.replace(
            "<name>default</name>", "<name>%s</name>" % name
        )
        self._active = False
        self._autostart = True
        self.start_error = start_error
        self.started = False
        self.defined_xml = None
        self.autostart_set = None

    def get_name(self):
        return self._name

    def is_active(self):
        return self._active

    def set_active(self, value):
        self._active = value

    def get_xmlobj(self, inactive=False):
        ignore = inactive
        return virtinst.Network(None, parsexml=self._xml)

    def get_autostart(self):
        return self._autostart

    def set_autostart(self, value):
        self.autostart_set = value
        self._autostart = value

    def define_xml(self, xml):
        self.defined_xml = xml
        self._xml = xml

    def start(self):
        if self.start_error:
            raise self.start_error
        self.started = True
        self._active = True

    def get_ipv4_network(self):
        xmlobj = self.get_xmlobj()
        subnet = netstart.ipv4_network_from_xml(xmlobj)
        return [str(subnet) if subnet else None, [None, None]]


class _FakeConn:
    def __init__(self, vms=None, nets=None, test=False, remote=False):
        self._vms = vms or []
        self._nets = nets or []
        self._test = test
        self._remote = remote

    def is_test(self):
        return self._test

    def is_remote(self):
        return self._remote

    def list_vms(self):
        return self._vms

    def list_nets(self):
        return self._nets


def test_parse_host_routes_skips_default_and_reads_nested_subnet():
    routes = netstart.parse_host_routes(NESTED_ROUTES)
    assert routes == [ipaddress.ip_network("192.168.122.0/24")]


def test_find_unused_private_subnet_prefers_123_when_122_is_used():
    used = netstart.parse_host_routes(NESTED_ROUTES)
    used.append(ipaddress.ip_network("192.168.122.0/24"))
    assert netstart.find_unused_private_subnet(used) == ipaddress.ip_network(
        "192.168.123.0/24"
    )


def test_find_unused_private_subnet_skips_occupied_preferred_range():
    used = [
        ipaddress.ip_network("192.168.122.0/24"),
        ipaddress.ip_network("192.168.123.0/24"),
    ]
    assert netstart.find_unused_private_subnet(used) == ipaddress.ip_network(
        "192.168.124.0/24"
    )


def test_rewrite_network_ipv4_moves_bridge_dhcp_host_and_bootp():
    xmlobj = virtinst.Network(None, parsexml=DEFAULT_XML)
    new_net = ipaddress.ip_network("192.168.123.0/24")
    netstart.rewrite_network_ipv4(xmlobj, new_net)

    ipobj = xmlobj.ips[0]
    assert xmlobj.name == "default"
    assert xmlobj.bridge == "virbr0"
    assert ipobj.address == "192.168.123.1"
    assert ipobj.ranges[0].start == "192.168.123.2"
    assert ipobj.ranges[0].end == "192.168.123.254"
    assert ipobj.hosts[0].ip == "192.168.123.10"
    assert ipobj.bootp_server == "192.168.123.1"


def test_prepare_virtual_network_starts_inactive_network():
    netobj = _FakeNet()
    conn = _FakeConn(nets=[netobj], test=True)
    asked = []

    netstart.prepare_virtual_network(
        conn, netobj, lambda *args: asked.append(args) or True
    )

    assert netobj.started
    assert not asked


def test_prepare_virtual_network_start_failure_is_raised():
    error = RuntimeError("internal error: could not start network")
    netobj = _FakeNet(start_error=error)
    conn = _FakeConn(nets=[netobj], test=True)

    with pytest.raises(RuntimeError, match="could not start network"):
        netstart.prepare_virtual_network(conn, netobj, lambda *args: True)

    assert not netobj.started
    assert netobj.defined_xml is None


def test_prepare_virtual_network_remap_on_collision_error():
    error = RuntimeError(
        "internal error: Network is already in use by interface enp1s0"
    )
    starts = {"count": 0}

    netobj = _FakeNet()

    def start():
        starts["count"] += 1
        if starts["count"] == 1:
            raise error
        netobj.started = True
        netobj.set_active(True)

    netobj.start = start
    conn = _FakeConn(nets=[netobj], test=True)
    asked = []

    def ask(text1, text2):
        asked.append((text1, text2))
        return True

    netstart.prepare_virtual_network(conn, netobj, ask)

    assert asked
    assert "192.168.123.0/24" in asked[0][1]
    assert netobj.defined_xml is not None
    rewritten = virtinst.Network(None, parsexml=netobj.defined_xml)
    assert rewritten.ips[0].address == "192.168.123.1"
    assert rewritten.ips[0].ranges[0].start == "192.168.123.2"
    assert netobj.autostart_set is True
    assert netobj.started


def test_prepare_virtual_network_remap_declined_aborts():
    error = RuntimeError(
        "internal error: Network is already in use by interface enp1s0"
    )
    netobj = _FakeNet(start_error=error)
    conn = _FakeConn(nets=[netobj], test=True)

    with pytest.raises(netstart.NetworkStartCancelled):
        netstart.prepare_virtual_network(conn, netobj, lambda *args: False)

    assert netobj.defined_xml is None
    assert not netobj.started


def test_prepare_virtual_network_custom_network_is_not_remapped():
    error = RuntimeError(
        "internal error: Network is already in use by interface enp1s0"
    )
    netobj = _FakeNet(name="labnet", start_error=error)
    conn = _FakeConn(nets=[netobj], test=True)

    with pytest.raises(RuntimeError, match="already in use"):
        netstart.prepare_virtual_network(conn, netobj, lambda *args: True)

    assert netobj.defined_xml is None


def test_prepare_virtual_network_skips_remap_when_guest_uses_default():
    error = RuntimeError(
        "internal error: Network is already in use by interface enp1s0"
    )
    netobj = _FakeNet(start_error=error)
    conn = _FakeConn(vms=[_FakeVM("default")], nets=[netobj], test=True)

    with pytest.raises(RuntimeError, match="already in use"):
        netstart.prepare_virtual_network(conn, netobj, lambda *args: True)

    assert netobj.defined_xml is None


def test_prepare_virtual_network_predetects_host_route_collision():
    netobj = _FakeNet()
    conn = _FakeConn(nets=[netobj], test=True)
    asked = []

    def ask(text1, text2):
        asked.append((text1, text2))
        return True

    netstart.prepare_virtual_network(
        conn, netobj, ask, route_text=NESTED_ROUTES
    )

    assert asked
    assert netobj.defined_xml is not None
    assert netobj.started


def test_prepare_virtual_network_test_conn_skips_host_routes_by_default():
    netobj = _FakeNet()
    conn = _FakeConn(nets=[netobj], test=True)

    netstart.prepare_virtual_network(conn, netobj, lambda *args: True)

    assert netobj.defined_xml is None
    assert netobj.started


def test_prepare_virtual_network_prompt_start_cancel_aborts():
    netobj = _FakeNet()
    conn = _FakeConn(nets=[netobj], test=True)

    with pytest.raises(netstart.NetworkStartCancelled):
        netstart.prepare_virtual_network(
            conn, netobj, lambda *args: False, prompt_start=True
        )

    assert not netobj.started
