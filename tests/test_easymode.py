# Copyright (C) 2026
#
# This work is licensed under the GNU GPLv2 or later.
# See the COPYING file in the top-level directory.

import builtins
import os
import tempfile
import time

import pytest

from tests.utils import TOPDIR


if not hasattr(builtins, "_"):
    builtins._ = lambda message: message

# Gio caches schema sources on first use, so point at the in-tree schemas
# before GTK or virt-manager modules are imported.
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
    not _gtk_display_available(), reason="Easy Mode needs a GTK display"
)


def _easy_mode():
    import gi

    gi.require_version("LibvirtGLib", "1.0")
    from gi.repository import GLib
    from gi.repository import Gtk
    from gi.repository import LibvirtGLib

    from virtinst import BuildConfig
    from virtManager import config
    from virtManager.connmanager import vmmConnectionManager
    from virtManager.easymode import vmmEasyMode
    from virtManager.engine import vmmEngine
    from virtManager.lib.testmock import CLITestOptionsClass

    if not config.vmmConfig.is_initialized():
        keyfile = tempfile.NamedTemporaryFile(prefix="easy-mode-", suffix=".ini", delete=False)
        keyfile.close()
        config.vmmConfig.get_instance(
            BuildConfig,
            CLITestOptionsClass(["first-run", "gsettings-keyfile=%s" % keyfile.name]),
        )
        LibvirtGLib.init(None)
        LibvirtGLib.event_register()

        uri = "test:///default"
        engine = vmmEngine.get_instance()
        engine._default_startup(True, uri)
        conn = vmmConnectionManager.get_instance().add_conn(uri)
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

    easy = vmmEasyMode()
    easy.show(None, "test:///default")
    easy.widget("easy-install-later").set_active(True)
    return easy


def _wait_for_folder_pool(easy, timeout=5):
    from gi.repository import GLib
    from gi.repository import Gtk

    folder = easy.widget("easy-folder").get_text().strip()
    deadline = time.time() + timeout
    ctx = GLib.MainContext.default()
    while time.time() < deadline:
        if easy._pool_for_folder(folder):
            return
        while Gtk.events_pending():
            Gtk.main_iteration_do(False)
        while ctx.pending():
            ctx.iteration(False)
        time.sleep(0.05)
    raise AssertionError("storage pool for %s did not appear" % folder)


def _select_os(easy, name):
    from virtinst.osdict import OSDB

    osobj = OSDB.lookup_os(name)
    assert osobj is not None
    easy._os_list.select_os(osobj)
    easy.widget("easy-name").set_text("%s-disk-size" % name)
    return osobj


def test_easy_mode_keeps_user_disk_size_on_create():
    easy = _easy_mode()
    from virtManager.easymode import PAGE_FINISH, PAGE_HW, PAGE_NAME

    try:
        _select_os(easy, "debian13")
        assert easy._validate(PAGE_NAME)
        assert easy.widget("easy-disk").get_value() == 20

        easy.widget("easy-pages").set_current_page(PAGE_HW)
        easy.widget("easy-disk").set_value(50)
        easy.widget("easy-pages").set_current_page(PAGE_FINISH)
        assert easy.widget("easy-disk").get_value() == 50

        # Create re-validates the first page. That used to reapply Debian's
        # 20 GiB recommendation and ignore the size chosen on Setup.
        assert easy._validate(PAGE_NAME)
        assert easy.widget("easy-disk").get_value() == 50

        _wait_for_folder_pool(easy)
        guest, _installer = easy._build_guest()
        disk = guest.devices.disk[0]
        vol = disk.get_vol_install()
        assert vol.capacity == 50 * 1024 * 1024 * 1024
        # Easy Mode must not preallocate the full virtual disk.
        assert vol.allocation == 0
        assert vol.format == "qcow2"
    finally:
        easy._close()


def test_easy_mode_updates_unedited_disk_when_os_changes():
    easy = _easy_mode()
    from virtManager.easymode import PAGE_NAME

    try:
        _select_os(easy, "debian13")
        assert easy._validate(PAGE_NAME)
        assert easy.widget("easy-disk").get_value() == 20

        _select_os(easy, "ubuntu24.04")
        assert easy._validate(PAGE_NAME)
        assert easy.widget("easy-disk").get_value() == 25
    finally:
        easy._close()


def test_easy_console_display_settings_for_2d_and_follow():
    from virtManager.config import vmmConfig
    from virtManager.easymode import GFX_2D, GFX_VENUS, GFX_VIRGL, easy_console_display_settings

    always = vmmConfig.CONSOLE_SCALE_ALWAYS
    never = vmmConfig.CONSOLE_SCALE_NEVER

    assert easy_console_display_settings(GFX_2D, True) == (always, 1)
    assert easy_console_display_settings(GFX_2D, False) == (always, None)
    assert easy_console_display_settings(GFX_VIRGL, True) == (never, 1)
    assert easy_console_display_settings(GFX_VENUS, True) == (never, 1)
    assert easy_console_display_settings(GFX_VIRGL, False) == (None, None)


def test_easy_mode_linux_2d_scales_display_always():
    easy = _easy_mode()
    from virtManager.easymode import GFX_2D, easy_console_display_settings
    from virtManager.config import vmmConfig

    try:
        _select_os(easy, "debian13")
        easy.widget("easy-use-desktop").set_active(True)
        easy.widget("easy-gfx-2d").set_active(True)
        easy.widget("easy-win-follow").set_active(True)

        pending = easy._pending_console_from_ui()
        assert pending["gfx"] == GFX_2D
        assert pending["follow"] is True
        assert easy_console_display_settings(pending["gfx"], pending["follow"]) == (
            vmmConfig.CONSOLE_SCALE_ALWAYS,
            1,
        )
    finally:
        easy._close()


def test_easy_mode_linux_2d_fallback_scales_display_always():
    easy = _easy_mode()
    from virtManager.easymode import GFX_2D, easy_console_display_settings
    from virtManager.config import vmmConfig

    original_caps = easy._host_3d_caps
    try:
        easy._host_3d_caps = lambda: (
            False,
            False,
            "This computer cannot run VirGL, so Virtio 2D will be used.",
        )
        _select_os(easy, "debian13")
        easy.widget("easy-use-desktop").set_active(True)
        easy._gfx_edited = False
        easy._update_graphics_status()
        easy._apply_purpose_defaults()

        assert easy.widget("easy-gfx-2d").get_active()
        pending = easy._pending_console_from_ui()
        assert pending["gfx"] == GFX_2D
        assert pending["follow"] is True
        assert easy_console_display_settings(pending["gfx"], pending["follow"]) == (
            vmmConfig.CONSOLE_SCALE_ALWAYS,
            1,
        )
    finally:
        easy._host_3d_caps = original_caps
        easy._close()


def test_easy_mode_linux_virgl_follow_keeps_scale_never():
    easy = _easy_mode()
    from virtManager.easymode import GFX_VIRGL, easy_console_display_settings
    from virtManager.config import vmmConfig

    try:
        _select_os(easy, "debian13")
        easy.widget("easy-use-desktop").set_active(True)
        easy._gfx_edited = False
        easy._apply_purpose_defaults()

        pending = easy._pending_console_from_ui()
        assert pending["gfx"] == GFX_VIRGL
        assert pending["follow"] is True
        assert easy_console_display_settings(pending["gfx"], pending["follow"]) == (
            vmmConfig.CONSOLE_SCALE_NEVER,
            1,
        )
    finally:
        easy._close()


def test_easy_mode_network_start_failure_aborts_create(monkeypatch):
    easy = _easy_mode()
    import virtinst

    started = {"install": False}
    errors = []

    def fail_install(*args, **kwargs):
        ignore = args
        ignore = kwargs
        started["install"] = True
        raise AssertionError(
            "guest create should not start after network failure"
        )

    def capture_err(summary, details=None, **kwargs):
        ignore = kwargs
        errors.append((summary, details))

    try:
        _select_os(easy, "debian11")
        from virtManager.easymode import PAGE_HW, PAGE_NAME

        assert easy._validate(PAGE_NAME)
        easy.widget("easy-pages").set_current_page(PAGE_HW)
        assert easy._validate(PAGE_HW)
        _wait_for_folder_pool(easy)

        netobj = easy.conn.get_net_by_name("default")
        was_active = netobj.is_active()
        if was_active:
            netobj.stop()
            netobj.force_status_refresh()
        assert not netobj.is_active()

        def fail_start():
            raise RuntimeError("internal error: could not start network")

        monkeypatch.setattr(netobj, "start", fail_start)

        def use_default_network(self):
            self.type = self.TYPE_VIRTUAL
            self.source = "default"

        monkeypatch.setattr(
            virtinst.DeviceInterface, "set_default_source", use_default_network
        )
        monkeypatch.setattr(easy, "_start_install", fail_install)
        monkeypatch.setattr(easy.err, "show_err", capture_err)

        with pytest.raises(RuntimeError, match="could not start network"):
            easy._build_guest()

        easy._create_clicked(None)
        assert started["install"] is False
        assert errors
        assert "could not start network" in str(errors[0][1])
    finally:
        monkeypatch.undo()
        try:
            netobj = easy.conn.get_net_by_name("default")
            if not netobj.is_active():
                netobj.start()
        except Exception:
            pass
        easy._close()


def test_easy_mode_windows_2d_scales_display_always():
    easy = _easy_mode()
    from virtManager.easymode import GFX_2D, easy_console_display_settings
    from virtManager.config import vmmConfig

    try:
        _select_os(easy, "win10")
        pending = easy._pending_console_from_ui()
        assert pending["gfx"] == GFX_2D
        assert pending["follow"] is True
        assert easy_console_display_settings(pending["gfx"], pending["follow"]) == (
            vmmConfig.CONSOLE_SCALE_ALWAYS,
            1,
        )
    finally:
        easy._close()
