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

_APP_KEEPALIVE = False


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

    global _APP_KEEPALIVE
    if not _APP_KEEPALIVE:
        # Closing the Easy Mode window drops the counter to zero and would
        # otherwise schedule app exit, which breaks later connection opens.
        vmmEngine.get_instance().increment_window_counter()
        _APP_KEEPALIVE = True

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
        raise AssertionError("guest create should not start after network failure")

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

        monkeypatch.setattr(virtinst.DeviceInterface, "set_default_source", use_default_network)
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


def _pump_until(conn, timeout=5):
    from gi.repository import GLib
    from gi.repository import Gtk

    deadline = time.time() + timeout
    ctx = GLib.MainContext.default()
    while time.time() < deadline:
        while Gtk.events_pending():
            Gtk.main_iteration_do(False)
        while ctx.pending():
            ctx.iteration(False)
        if conn.is_active():
            return
        time.sleep(0.05)
    raise AssertionError("connection did not become active")


def test_easy_mode_uses_guest_arch_for_resources():
    easy = _easy_mode()
    try:
        assert easy._guest_arch()
        _select_os(easy, "debian13")
        easy._disk_edited = False
        easy._apply_os_recommendations(easy._os_list.get_selected_os())
        assert easy.widget("easy-disk").get_value() == 20
    finally:
        easy._close()


def test_easy_mode_foreign_media_needs_advanced():
    easy = _easy_mode()
    try:
        easy._detected_media_arch = "aarch64"
        assert easy._media_needs_advanced("Fedora-Server-dvd-aarch64.iso")
        easy._detected_media_arch = "x86_64"
        assert easy._media_needs_advanced("Fedora-Workstation-Live-45-1.4.aarch64.iso")
        easy._detected_media_arch = easy._guest_arch()
        assert not easy._media_needs_advanced("native.iso")
        assert easy._mapped_media_arch("native.iso") == easy._guest_arch()
        easy._detected_media_arch = None
        assert not easy._media_needs_advanced("plain.iso")
    finally:
        easy._close()


def test_easy_mode_media_kinds():
    from virtManager.easymode import EASY_MEDIA_EXTENSIONS
    from virtManager.easymode import media_is_compressed
    from virtManager.easymode import media_is_disk_image

    assert "raw" in EASY_MEDIA_EXTENSIONS
    assert "xz" in EASY_MEDIA_EXTENSIONS
    assert media_is_compressed("Fedora-Workstation-Disk-45-1.4.aarch64.raw.xz")
    assert not media_is_disk_image("Fedora-Workstation-Disk-45-1.4.aarch64.raw.xz")
    assert media_is_disk_image("Fedora-Workstation-Disk-45-1.4.aarch64.raw")
    assert not media_is_disk_image("Fedora-Workstation-Live-45-1.4.aarch64.iso")


def test_easy_mode_advanced_prefill_uses_media_arch():
    easy = _easy_mode()
    from tests import utils
    from virtManager.connmanager import vmmConnectionManager
    from virtManager.createvm import vmmCreateVM
    from virtManager.easymode import vmmEasyMode
    from virtManager.lib import uiutil

    uri = utils.URIs.kvm_x86
    iso = os.path.join(tempfile.gettempdir(), "Fedora-Workstation-Live-45-1.4.aarch64.iso")
    created = False
    try:
        with open(iso, "wb") as handle:
            handle.write(b"not-an-iso")
        conn = vmmConnectionManager.get_instance().add_conn(uri)
        conn.open()
        _pump_until(conn)
        easy._close()
        easy = vmmEasyMode()
        easy.show(None, uri)
        easy.widget("easy-name").set_text("fedora-arm")
        easy.widget("easy-iso").set_text(iso)
        easy._advanced_clicked(None)
        created = True
        create = vmmCreateVM._instance
        assert create is not None
        assert create.is_visible()
        assert create.widget("create-vm-name").get_text() == "fedora-arm"
        assert create._mediacombo.get_path(store_media=False) == iso
        assert uiutil.get_list_selection(create.widget("arch"), column=1) == "aarch64"
        assert create.widget("arch-expander").get_expanded()
        create.widget("method-manual").set_active(True)
        if not create._os_list.get_selected_os():
            from virtinst.osdict import OSDB

            create._os_list.select_os(OSDB.lookup_os("debian13"))
        assert create._validate_install_page() is True
        assert create.widget("create-vm-name").get_text() == "fedora-arm"
    finally:
        if created and vmmCreateVM._instance:
            vmmCreateVM._instance._close()
        easy._close()
        if os.path.exists(iso):
            os.remove(iso)


def test_easy_mode_advanced_generates_name_when_empty():
    easy = _easy_mode()
    from tests import utils
    from virtManager.connmanager import vmmConnectionManager
    from virtManager.createvm import vmmCreateVM
    from virtManager.easymode import vmmEasyMode
    from virtinst.osdict import OSDB

    uri = utils.URIs.kvm_x86
    created = False
    try:
        conn = vmmConnectionManager.get_instance().add_conn(uri)
        conn.open()
        _pump_until(conn)
        easy._close()
        easy = vmmEasyMode()
        easy.show(None, uri)
        easy.widget("easy-name").set_text("")
        easy._advanced_clicked(None)
        created = True
        create = vmmCreateVM._instance
        assert create is not None
        assert create.widget("create-vm-name").get_text() == ""
        create.widget("method-manual").set_active(True)
        create._os_list.select_os(OSDB.lookup_os("debian13"))
        assert create._validate_install_page() is True
        assert create.widget("create-vm-name").get_text()
    finally:
        if created and vmmCreateVM._instance:
            vmmCreateVM._instance._close()
        easy._close()


def test_easy_mode_aarch64_guest_defaults():
    easy = _easy_mode()
    from tests import utils
    from virtManager.connmanager import vmmConnectionManager
    from virtManager.easymode import vmmEasyMode

    uri = utils.URIs.kvm_aarch64
    try:
        conn = vmmConnectionManager.get_instance().add_conn(uri)
        conn.open()
        _pump_until(conn)
        easy._close()
        easy = vmmEasyMode()
        easy.show(None, uri)
        easy.widget("easy-install-later").set_active(True)
        _select_os(easy, "debian13")
        easy.widget("easy-name").set_text("aarch64-easy")
        easy.widget("easy-use-gaming").set_active(True)
        easy.widget("easy-mouse-game").set_active(True)
        _wait_for_folder_pool(easy)
        guest, _installer = easy._build_guest()
        assert guest.os.arch == "aarch64"
        assert guest.is_uefi()
        buses = [inp.bus for inp in guest.devices.input if inp.type == "mouse"]
        assert "ps2" not in buses
        assert easy._guest_arch() == "aarch64"
        assert "Windows 11" in (easy._windows_easy_mode_label() or "")
    finally:
        easy._close()


def test_easy_mode_windows_arm64_guest_defaults():
    easy = _easy_mode()
    from tests import utils
    from virtManager.connmanager import vmmConnectionManager
    from virtManager.easymode import os_supports_easy_mode, vmmEasyMode
    from virtinst.osdict import OSDB

    uri = utils.URIs.kvm_aarch64
    try:
        conn = vmmConnectionManager.get_instance().add_conn(uri)
        conn.open()
        _pump_until(conn)
        easy._close()
        easy = vmmEasyMode()
        easy.show(None, uri)
        easy.widget("easy-install-later").set_active(True)
        _select_os(easy, "win11")
        easy.widget("easy-name").set_text("win11-arm64-easy")
        _wait_for_folder_pool(easy)
        guest, _installer = easy._build_guest()
        assert guest.os.arch == "aarch64"
        assert guest.is_uefi()
        videos = [dev.model for dev in guest.devices.video]
        assert "ramfb" in videos
        assert os_supports_easy_mode(OSDB.lookup_os("win11"), "aarch64")
        assert not os_supports_easy_mode(OSDB.lookup_os("win10"), "aarch64")
        options = easy._windows_install_options(guest)
        assert options["arch"] == "aarch64"
    finally:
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
