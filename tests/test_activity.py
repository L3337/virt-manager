# Copyright (C) 2026
#
# This work is licensed under the GNU GPLv2 or later.
# See the COPYING file in the top-level directory.

import time

import libvirt

from virtManager.lib.activitysampler import ActivityHold
from virtManager.lib.activitysampler import ActivityState
from virtManager.lib.activitysampler import IDLE_STATE
from virtManager.lib.activitysampler import counter_increased
from virtManager.lib.activitysampler import sample_connection_counters
from virtManager.lib.activitysampler import stats_have_io_counters
from virtManager.lib.activitysampler import sum_allstats_counters


class _FakeVM:
    def __init__(self, name="test", active=True):
        self._name = name
        self._active = active
        self.conn = None

    def get_name(self):
        return self._name

    def is_active(self):
        return self._active


class _FakeWindow:
    def __init__(self, vm):
        self.vm = vm
        self.states = []

    def vmwindow_set_activity(self, state):
        self.states.append(state)


class _FakeConn:
    def __init__(self, uri="test:///default"):
        self._uri = uri
        self.support = self
        self._backend = None

    def get_uri(self):
        return self._uri

    def is_test(self):
        return self._uri.startswith("test:")

    def is_lxc(self):
        return False

    def get_backend(self):
        return self._backend

    def is_error_nosupport(self, err):
        ignore = err
        return False


class _FakeDisk:
    def __init__(self, target):
        self.target = target


class _FakeIface:
    def __init__(self, target_dev):
        self.target_dev = target_dev


class _FakeBackend:
    def __init__(self):
        self.block = {"vda": (0, 100, 0, 40, 0), "vdb": (0, 50, 0, 10, 0)}
        self.iface = {"eth0": (20, 0, 0, 0, 8, 0, 0, 0), "eth1": (5, 0, 0, 0, 2, 0, 0, 0)}

    def blockStats(self, dev):
        return self.block[dev]

    def interfaceStats(self, dev):
        return self.iface[dev]

    def UUIDString(self):
        return "uuid-test"


class _LiveFakeVM(_FakeVM):
    def __init__(self):
        super().__init__()
        self.conn = _FakeConn()
        self._backend = _FakeBackend()

    def get_backend(self):
        return self._backend

    def get_uuid(self):
        return "uuid-test"

    def get_disk_devices_norefresh(self):
        return [_FakeDisk("vda"), _FakeDisk("vdb")]

    def get_interface_devices_norefresh(self):
        return [_FakeIface("eth0"), _FakeIface("eth1")]


def test_sum_allstats_counters_aggregates_devices():
    stats = {
        "block.0.rd.bytes": 100,
        "block.1.rd.bytes": 40,
        "block.0.wr.bytes": 7,
        "block.1.wr.bytes": 3,
        "net.0.rx.bytes": 11,
        "net.1.rx.bytes": 9,
        "net.0.tx.bytes": 4,
        "net.1.tx.bytes": 6,
        "cpu.time": 99,
    }
    assert sum_allstats_counters(stats) == (140, 10, 20, 10)
    assert stats_have_io_counters(stats)
    assert not stats_have_io_counters({})
    assert sum_allstats_counters({}) == (0, 0, 0, 0)


def test_counter_increased_uses_raw_bytes():
    assert counter_increased(10, 11)
    assert not counter_increased(10, 10)
    assert not counter_increased(10, 9)
    assert not counter_increased(None, 4)
    # A change smaller than 1 KiB still counts as activity.
    assert counter_increased(100, 612)


def test_activity_hold_keeps_light_on_briefly():
    hold = ActivityHold(hold_seconds=0.4)
    idle = hold.update((100, 50, 20, 8), 1.0)
    assert idle == IDLE_STATE

    reading = hold.update((180, 50, 20, 8), 1.2)
    assert reading == ActivityState(disk_read=True)

    still_reading = hold.state_at(1.5)
    assert still_reading.disk_read
    assert not still_reading.disk_write

    expired = hold.state_at(1.7)
    assert expired == IDLE_STATE

    both = hold.update((180, 90, 25, 12), 2.0)
    assert both == ActivityState(disk_write=True, net_rx=True, net_tx=True)


def test_activity_hold_resets_when_counters_go_backwards():
    hold = ActivityHold(hold_seconds=0.4)
    hold.update((500, 500, 500, 500), 1.0)
    hold.update((800, 500, 500, 500), 1.1)
    reset = hold.update((10, 10, 10, 10), 1.2)
    assert reset.disk_read
    later = hold.update((10, 10, 10, 10), 1.3)
    assert later.disk_read
    assert hold.state_at(1.6) == IDLE_STATE


def test_sample_connection_counters_uses_domain_list_stats():
    class _Dom:
        def UUIDString(self):
            return "uuid-qemu"

    class _Backend:
        def domainListGetStats(self, doms, flags, unused):
            ignore = (doms, flags, unused)
            return [
                (
                    _Dom(),
                    {
                        "block.0.rd.bytes": 9,
                        "block.1.rd.bytes": 1,
                        "block.0.wr.bytes": 4,
                        "net.0.rx.bytes": 3,
                        "net.0.tx.bytes": 2,
                    },
                )
            ]

    vm = _LiveFakeVM()
    vm.conn = _FakeConn("qemu:///system")
    vm.conn._backend = _Backend()
    vm.get_uuid = lambda: "uuid-qemu"
    counters, supported = sample_connection_counters(vm.conn, [vm], True)
    assert counters[vm] == (10, 4, 3, 2)
    assert supported is True


def test_sample_connection_counters_aggregates_fallback_devices():
    vm = _LiveFakeVM()
    counters, supported = sample_connection_counters(vm.conn, [vm], True)
    assert counters[vm] == (150, 50, 25, 10)
    assert supported is True


def test_sample_connection_counters_skips_inactive_vms():
    vm = _LiveFakeVM()
    vm._active = False
    counters, _supported = sample_connection_counters(vm.conn, [vm], True)
    assert counters == {}


def test_sample_device_counters_from_test_driver():
    conn = libvirt.open("test:///default")
    dom = conn.lookupByName("test")

    class _TestVM:
        def __init__(self):
            self.conn = _FakeConn("test:///default")
            self._backend = dom

        def get_name(self):
            return "test"

        def is_active(self):
            return True

        def get_backend(self):
            return self._backend

        def get_uuid(self):
            return dom.UUIDString()

        def get_disk_devices_norefresh(self):
            return [_FakeDisk("vda")]

        def get_interface_devices_norefresh(self):
            return [_FakeIface("testnet0")]

    vm = _TestVM()
    first, _supported = sample_connection_counters(vm.conn, [vm], True)
    assert first[vm][0] > 0

    # The test driver derives these counters from the current time, so two
    # samples taken in the same timer tick can be equal.
    deadline = time.monotonic() + 1.0
    second = first
    while time.monotonic() < deadline:
        second, _supported = sample_connection_counters(vm.conn, [vm], True)
        if second[vm][0] > first[vm][0] and second[vm][2] > first[vm][2]:
            break
        time.sleep(0.001)

    assert second[vm][0] > first[vm][0]
    assert second[vm][2] > first[vm][2]


def _activity_monitor():
    import gi

    gi.require_version("Gtk", "3.0")
    gi.require_version("Gdk", "3.0")
    from virtManager import config as _config
    from virtManager.lib.activitymonitor import vmmActivityMonitor

    ignore = _config
    return vmmActivityMonitor


def test_activity_monitor_starts_and_stops_with_window_visibility():
    vmmActivityMonitor = _activity_monitor()
    vmmActivityMonitor.reset_instance()
    monitor = vmmActivityMonitor.get_instance()
    window = _FakeWindow(_FakeVM())

    assert not monitor.is_running()
    monitor.window_shown(window)
    assert monitor.is_running()
    assert monitor.visible_windows() == [window]
    assert window.states[-1] == IDLE_STATE

    monitor.window_hidden(window)
    assert not monitor.is_running()
    assert monitor.visible_windows() == []
    vmmActivityMonitor.reset_instance()


def test_activity_monitor_keeps_running_until_last_window_hides():
    vmmActivityMonitor = _activity_monitor()
    vmmActivityMonitor.reset_instance()
    monitor = vmmActivityMonitor.get_instance()
    first = _FakeWindow(_FakeVM("one"))
    second = _FakeWindow(_FakeVM("two"))

    monitor.window_shown(first)
    monitor.window_shown(second)
    assert monitor.is_running()

    monitor.window_hidden(first)
    assert monitor.is_running()
    assert monitor.visible_windows() == [second]

    monitor.window_hidden(second)
    assert not monitor.is_running()
    vmmActivityMonitor.reset_instance()
