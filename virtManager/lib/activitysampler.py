# Copyright (C) 2026
#
# This work is licensed under the GNU GPLv2 or later.
# See the COPYING file in the top-level directory.

import re

import libvirt

from virtinst import log


SAMPLE_INTERVAL_MS = 250
HOLD_SECONDS = 0.4

_BLOCK_RD = re.compile(r"block\.[0-9]+\.rd\.bytes$")
_BLOCK_WR = re.compile(r"block\.[0-9]+\.wr\.bytes$")
_NET_RX = re.compile(r"net\.[0-9]+\.rx\.bytes$")
_NET_TX = re.compile(r"net\.[0-9]+\.tx\.bytes$")


class ActivityState:
    """
    Disk and network activity for one VM, after hold timing is applied.
    """

    def __init__(self, disk_read=False, disk_write=False, net_rx=False, net_tx=False):
        self.disk_read = bool(disk_read)
        self.disk_write = bool(disk_write)
        self.net_rx = bool(net_rx)
        self.net_tx = bool(net_tx)

    def as_tuple(self):
        return (self.disk_read, self.disk_write, self.net_rx, self.net_tx)

    def __eq__(self, other):
        if not isinstance(other, ActivityState):
            return False
        return self.as_tuple() == other.as_tuple()

    def __repr__(self):
        return "ActivityState(disk_read=%s, disk_write=%s, net_rx=%s, net_tx=%s)" % self.as_tuple()


IDLE_STATE = ActivityState()


def sum_allstats_counters(stats):
    """
    Aggregate raw block and interface byte counters from a domain stats dict.
    """
    disk_rd = 0
    disk_wr = 0
    net_rx = 0
    net_tx = 0
    if not stats:
        return disk_rd, disk_wr, net_rx, net_tx

    for key, value in stats.items():
        if _BLOCK_RD.match(key):
            disk_rd += int(value)
        elif _BLOCK_WR.match(key):
            disk_wr += int(value)
        elif _NET_RX.match(key):
            net_rx += int(value)
        elif _NET_TX.match(key):
            net_tx += int(value)
    return disk_rd, disk_wr, net_rx, net_tx


def stats_have_io_counters(stats):
    if not stats:
        return False
    for key in stats:
        if _BLOCK_RD.match(key) or _BLOCK_WR.match(key) or _NET_RX.match(key) or _NET_TX.match(key):
            return True
    return False


def counter_increased(previous, current):
    if previous is None or current is None:
        return False
    if current < previous:
        return False
    return current > previous


class ActivityHold:
    """
    Turns raw counter samples into held activity lights.
    """

    def __init__(self, hold_seconds=HOLD_SECONDS):
        self.hold_seconds = hold_seconds
        self._prev = None
        self._last_active = {
            "disk_read": 0.0,
            "disk_write": 0.0,
            "net_rx": 0.0,
            "net_tx": 0.0,
        }

    def reset(self):
        self._prev = None
        for key in self._last_active:
            self._last_active[key] = 0.0

    def update(self, counters, now):
        if counters is None:
            self.reset()
            return IDLE_STATE

        if self._prev is not None:
            names = ("disk_read", "disk_write", "net_rx", "net_tx")
            for index, name in enumerate(names):
                if counter_increased(self._prev[index], counters[index]):
                    self._last_active[name] = now
        self._prev = tuple(counters)
        return self.state_at(now)

    def state_at(self, now):
        def held(name):
            last = self._last_active[name]
            return last > 0.0 and (now - last) < self.hold_seconds

        return ActivityState(
            disk_read=held("disk_read"),
            disk_write=held("disk_write"),
            net_rx=held("net_rx"),
            net_tx=held("net_tx"),
        )


def _sample_block_bytes(backend, dev):
    io = backend.blockStats(dev)
    if not io:
        return 0, 0
    return int(io[1] or 0), int(io[3] or 0)


def _sample_iface_bytes(backend, dev):
    io = backend.interfaceStats(dev)
    if not io:
        return 0, 0
    return int(io[0] or 0), int(io[4] or 0)


def sample_device_counters(vm):
    """
    Sum raw disk and network bytes by walking the VM devices.
    """
    backend = vm.get_backend()
    disk_rd = 0
    disk_wr = 0
    net_rx = 0
    net_tx = 0

    if vm.conn.is_lxc():
        try:
            disk_rd, disk_wr = _sample_block_bytes(backend, "")
        except libvirt.libvirtError as err:
            log.debug("LXC disk activity stats failed for %s: %s", vm.get_name(), err)
    else:
        for disk in vm.get_disk_devices_norefresh():
            dev = disk.target
            if not dev:
                continue
            try:
                rd, wr = _sample_block_bytes(backend, dev)
            except libvirt.libvirtError as err:
                log.debug("Disk activity stats failed for %s %s: %s", vm.get_name(), dev, err)
                continue
            disk_rd += rd
            disk_wr += wr

    for iface in vm.get_interface_devices_norefresh():
        dev = iface.target_dev
        if not dev:
            continue
        try:
            rx, tx = _sample_iface_bytes(backend, dev)
        except libvirt.libvirtError as err:
            log.debug("Network activity stats failed for %s %s: %s", vm.get_name(), dev, err)
            continue
        net_rx += rx
        net_tx += tx

    return disk_rd, disk_wr, net_rx, net_tx


def sample_connection_counters(conn, vms, list_stats_supported=True):
    """
    Return {vm: (rd, wr, rx, tx)} for the given running VMs on one connection.
    """
    result = {}
    active = [vm for vm in vms if vm.is_active()]
    if not active:
        return result, list_stats_supported

    stats_by_uuid = {}
    if list_stats_supported and not conn.is_test():
        try:
            flags = libvirt.VIR_DOMAIN_STATS_BLOCK | libvirt.VIR_DOMAIN_STATS_INTERFACE
            raw = conn.get_backend().domainListGetStats(
                [vm.get_backend() for vm in active], flags, 0
            )
            for dom, stats in raw:
                stats_by_uuid[dom.UUIDString()] = stats
        except libvirt.libvirtError as err:
            if conn.support.is_error_nosupport(err):
                log.debug("conn does not support domainListGetStats()")
                list_stats_supported = False
            else:
                log.debug("Error calling domainListGetStats(): %s", err)

    for vm in active:
        stats = stats_by_uuid.get(vm.get_uuid())
        if stats_have_io_counters(stats):
            result[vm] = sum_allstats_counters(stats)
        else:
            try:
                result[vm] = sample_device_counters(vm)
            except Exception as err:  # pragma: no cover
                log.debug("Activity sample failed for %s: %s", vm.get_name(), err)
                result[vm] = (0, 0, 0, 0)
    return result, list_stats_supported
