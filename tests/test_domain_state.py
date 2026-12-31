# Copyright (C) 2026
#
# This work is licensed under the GNU GPLv2 or later.
# See the COPYING file in the top-level directory.

import builtins
import os
import tempfile
import time

import libvirt
import pytest

from tests.utils import TOPDIR


if not hasattr(builtins, "_"):
    builtins._ = lambda message: message

os.environ["GSETTINGS_SCHEMA_DIR"] = os.path.join(TOPDIR, "data")
os.environ.setdefault("GSETTINGS_BACKEND", "memory")


def _gtk_display_available():
    try:
        import gi

        gi.require_version("Gtk", "3.0")
        gi.require_version("Gdk", "3.0")
        from gi.repository import Gtk
    except (ImportError, ValueError):
        return False
    return bool(Gtk.init_check()[0])


pytestmark = pytest.mark.skipif(
    not _gtk_display_available(), reason="Domain state tests need a GTK display"
)


def _open_test_conn():
    import gi

    gi.require_version("LibvirtGLib", "1.0")
    from gi.repository import GLib
    from gi.repository import Gtk
    from gi.repository import LibvirtGLib

    from virtinst import BuildConfig
    from virtManager import config
    from virtManager.connmanager import vmmConnectionManager
    from virtManager.engine import vmmEngine
    from virtManager.lib.testmock import CLITestOptionsClass

    if not config.vmmConfig.is_initialized():
        keyfile = tempfile.NamedTemporaryFile(prefix="domain-state-", suffix=".ini", delete=False)
        keyfile.close()
        config.vmmConfig.get_instance(
            BuildConfig,
            CLITestOptionsClass(["first-run", "gsettings-keyfile=%s" % keyfile.name]),
        )
        LibvirtGLib.init(None)
        LibvirtGLib.event_register()
        engine = vmmEngine.get_instance()
        engine._default_startup(True, "test:///default")

    uri = "test:///default"
    conn = vmmConnectionManager.get_instance().add_conn(uri)
    if not conn.is_active():
        conn.open()
        ctx = GLib.MainContext.default()
        for _ in range(50):
            while Gtk.events_pending():
                Gtk.main_iteration_do(False)
            while ctx.pending():
                ctx.iteration(False)
            if conn.is_active():
                break
            time.sleep(0.05)
    assert conn.is_active()
    return conn


def _running_vm(conn):
    for vm in conn.list_vms():
        if vm.get_backend().info()[0] == libvirt.VIR_DOMAIN_RUNNING:
            return vm
    raise AssertionError("test:///default has no running VM")


def _set_cached_status(vm, status):
    # pylint: disable=protected-access
    vm._vmmLibvirtObject__status = status


def test_publish_refreshes_stale_paused_status():
    conn = _open_test_conn()
    vm = _running_vm(conn)
    name = vm.get_name()

    conn._objects.remove(vm)
    _set_cached_status(vm, libvirt.VIR_DOMAIN_PAUSED)
    assert vm.is_paused()

    conn._new_object_cb(vm, False)

    assert conn.get_vm_by_name(name) is vm
    assert vm.status() == libvirt.VIR_DOMAIN_RUNNING
    assert not vm.is_paused()


def test_resume_recovers_when_domain_is_already_running():
    conn = _open_test_conn()
    vm = _running_vm(conn)

    _set_cached_status(vm, libvirt.VIR_DOMAIN_PAUSED)
    assert vm.is_paused()

    vm.resume()

    assert vm.status() == libvirt.VIR_DOMAIN_RUNNING
    assert not vm.is_paused()


def test_event_recache_failure_still_refreshes_domain_status():
    conn = _open_test_conn()
    vm = _running_vm(conn)

    _set_cached_status(vm, libvirt.VIR_DOMAIN_PAUSED)
    assert vm.is_paused()

    def boom(flags):
        ignore = flags
        raise RuntimeError("forced XML refresh failure")

    orig = vm._XMLDesc
    vm._XMLDesc = boom
    try:
        vm.recache_from_event_loop()
    finally:
        vm._XMLDesc = orig

    assert vm.status() == libvirt.VIR_DOMAIN_RUNNING
    assert not vm.is_paused()
