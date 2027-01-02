# Copyright (C) 2026
#
# This work is licensed under the GNU GPLv2 or later.
# See the COPYING file in the top-level directory.

import os
import shutil
import threading
import time

from gi.repository import Gdk
from gi.repository import Gio
from gi.repository import GLib
from gi.repository import Gtk
from gi.repository import Pango

import virtinst
from virtinst import log
from virtinst.buildconfig import BuildConfig
from virtinst.osdict import OSDB
from virtinst.osdict import firmware_package_hint
from virtinst.osdict import map_media_arch_to_guest

from . import gfxdriver
from . import winunattend
from .asyncjob import vmmAsyncJob
from .baseclass import vmmGObjectUI
from .connmanager import vmmConnectionManager
from .device.addstorage import vmmAddStorage
from .engine import vmmEngine
from .lib import flatpak
from .lib import netstart
from .lib import uiutil
from .oslist import vmmOSList
from .vmwindow import vmmVMWindow

COMPRESSED_MEDIA_SUFFIXES = (".xz", ".gz", ".bz2", ".zst", ".zstd")
DISK_IMAGE_SUFFIXES = (".raw", ".qcow2", ".qed", ".vmdk", ".vdi", ".img")
EASY_MEDIA_EXTENSIONS = ["iso", "img", "raw", "qcow2", "xz", "gz"]


def media_is_compressed(path):
    name = os.path.basename(str(path or "")).lower()
    return name.endswith(COMPRESSED_MEDIA_SUFFIXES)


def media_looks_like_iso(path):
    if not path:
        return False
    if str(path).lower().endswith(".iso"):
        return True
    try:
        with open(path, "rb") as handle:
            handle.seek(16 * 2048 + 1)
            return handle.read(5) == b"CD001"
    except Exception:
        return False


def media_is_disk_image(path):
    if not path or media_is_compressed(path) or media_looks_like_iso(path):
        return False
    return os.path.basename(str(path)).lower().endswith(DISK_IMAGE_SUFFIXES)


PAGE_NAME, PAGE_WINDOWS, PAGE_HW, PAGE_FINISH = range(4)
COLUMN_WIDTH = 800
DETECT_TIMEOUT = 20

USE_DESKTOP = "desktop"
USE_GAMING = "gaming"
USE_SERVER = "server"

GFX_VIRGL = "virgl"
GFX_VENUS = "venus"
GFX_2D = "2d"

GAMES_MOUNT_TAG = "games"
CPU_CAP = 8
RAM_CAP_MIB = 16 * 1024


def easy_console_display_settings(gfx, follow):
    """
    Return (scaling, resizeguest) for a newly created Easy Mode VM.

    A None value means leave the VM or global default unchanged.
    Virtio 2D always scales the display to fit the window. Follow-window
    still asks the guest to resize when that option is selected.
    """
    from .config import vmmConfig

    scaling = None
    resizeguest = None
    if gfx == GFX_2D:
        scaling = vmmConfig.CONSOLE_SCALE_ALWAYS
    elif follow:
        scaling = vmmConfig.CONSOLE_SCALE_NEVER
    if follow:
        resizeguest = 1
    return scaling, resizeguest


USE_RESOURCES = {
    USE_DESKTOP: {"share": 0.25, "cpu_floor": 2, "ram_floor": 4 * 1024},
    USE_GAMING: {"share": 0.50, "cpu_floor": 4, "ram_floor": 8 * 1024},
    USE_SERVER: {"share": 0.10, "cpu_floor": 1, "ram_floor": 1 * 1024},
}


def os_is_easy_linux(osobj):
    return winunattend.os_is_easy_linux(osobj)


def os_is_easy_windows(osobj):
    return winunattend.os_is_easy_windows(osobj)


def os_supports_easy_mode(osobj, host_arch=None):
    if winunattend.os_is_easy_linux(osobj):
        return True
    if winunattend.os_is_easy_windows(osobj):
        if host_arch is None:
            return True
        return winunattend.windows_easy_mode_supported(osobj, host_arch)
    return False


def _docs_path(filename):
    here = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
    pkgdatadir = os.path.dirname(BuildConfig.ui_dir) if BuildConfig.ui_dir else ""
    candidates = [
        os.path.join(here, "docs", filename),
        os.path.join(pkgdatadir, "docs", filename),
        os.path.join(BuildConfig.prefix or "", "share", "virt-manager", "docs", filename),
    ]
    for path in candidates:
        if path and os.path.exists(path):
            return path
    return candidates[0]


def easy_mode_docs_path():
    return _docs_path("easy-mode.md")


def games_folder_docs_path():
    return _docs_path("games-folder.md")


def gaming_docs_path():
    return _docs_path("gaming.md")


def windows_easy_mode_docs_path():
    return _docs_path("windows-easy-mode.md")


def easy_cpu_default(use, host_cpus):
    host_cpus = max(int(host_cpus or 1), 1)
    spec = USE_RESOURCES.get(use, USE_RESOURCES[USE_DESKTOP])
    cap = min(max(host_cpus // 2, 1), CPU_CAP)
    value = int(round(host_cpus * spec["share"]))
    value = max(value, spec["cpu_floor"])
    value = min(value, cap)
    value = min(value, max(host_cpus - 1, 1))
    return max(value, 1)


def host_cpu_counts(hostinfo, active_cpus):
    threads = max(int(active_cpus or 1), 1)
    cores = threads
    if hostinfo and len(hostinfo) >= 8:
        nodes = max(int(hostinfo[4] or 1), 1)
        sockets = max(int(hostinfo[5] or 1), 1)
        per_socket = max(int(hostinfo[6] or 1), 1)
        cores = min(max(nodes * sockets * per_socket, 1), threads)
    return cores, threads


def easy_ram_default(use, host_mib):
    host_mib = max(int(host_mib or 1024), 256)
    spec = USE_RESOURCES.get(use, USE_RESOURCES[USE_DESKTOP])
    cap = min(max(host_mib // 2, 256), RAM_CAP_MIB)
    value = int(round(host_mib * spec["share"]))
    value = max(value, spec["ram_floor"])
    value = min(value, cap)
    reserve = 1024 if host_mib > 1024 else 256
    value = min(value, max(host_mib - reserve, 256))
    step = 128 if value < 2048 else 512
    value = max(step, int(round(value / float(step)) * step))
    if value >= 2048:
        value = max(2048, int(round(value / 512.0) * 512))
    if value > cap:
        step = 128 if cap < 2048 else 512
        value = max(step, int(cap // step) * step)
    return min(value, cap)


def find_virtiofsd():
    for path in (
        shutil.which("virtiofsd"),
        "/usr/libexec/virtiofsd",
        "/usr/lib/virtiofsd",
        "/usr/lib/qemu/virtiofsd",
        flatpak.host_which("virtiofsd"),
    ):
        if path and (os.path.exists(path) or flatpak.host_exists(path)):
            return path
    return None


class _Column(Gtk.Bin):
    """
    Centers its child and caps its width, so the wizard stays readable
    when the window is maximized.
    """

    def __init__(self, max_width=COLUMN_WIDTH):
        Gtk.Bin.__init__(self)
        self.set_has_window(False)
        self._max_width = max_width

    def _width_for(self, child, width):
        minimum = child.get_preferred_width()[0]
        return max(minimum, min(width, self._max_width))

    def do_get_request_mode(self):
        return Gtk.SizeRequestMode.HEIGHT_FOR_WIDTH

    def do_get_preferred_width(self):
        child = self.get_child()
        if child is None:
            return 0, 0  # pragma: no cover
        minimum, natural = child.get_preferred_width()
        return minimum, max(minimum, min(natural, self._max_width))

    def do_get_preferred_height(self):
        child = self.get_child()
        if child is None:
            return 0, 0  # pragma: no cover
        return child.get_preferred_height_for_width(self._width_for(child, self._max_width))

    def do_get_preferred_height_for_width(self, width):
        child = self.get_child()
        if child is None:
            return 0, 0  # pragma: no cover
        return child.get_preferred_height_for_width(self._width_for(child, width))

    def do_size_allocate(self, allocation):
        self.set_allocation(allocation)
        child = self.get_child()
        if child is None:
            return  # pragma: no cover
        width = self._width_for(child, allocation.width)
        child_alloc = Gdk.Rectangle()
        child_alloc.x = allocation.x + max((allocation.width - width) // 2, 0)
        child_alloc.y = allocation.y
        child_alloc.width = width
        child_alloc.height = allocation.height
        child.size_allocate(child_alloc)


def _add_class(widget, name):
    widget.get_style_context().add_class(name)
    return widget


def has_active_install_connection():
    return any(
        connobj.is_active() for connobj in vmmConnectionManager.get_instance().conns.values()
    )


def show_no_install_connection_error(parentobj=None):
    if parentobj:
        parentobj.err.show_err(_("No active connection to install on."))
        return
    from .error import vmmErrorDialog

    vmmErrorDialog.get_instance().show_err(_("No active connection to install on."))


class vmmEasyMode(vmmGObjectUI):
    @classmethod
    def show_instance(cls, parentobj, uri=None):
        try:
            already_open = bool(cls._instance and cls._instance.is_visible())
            if not already_open and not has_active_install_connection():
                show_no_install_connection_error(parentobj)
                return
            if not cls._instance:
                cls._instance = vmmEasyMode()
            cls._instance.show(parentobj and parentobj.topwin or None, uri=uri)
        except Exception as e:  # pragma: no cover
            if not parentobj:
                raise
            parentobj.err.show_err(_("Error launching create dialog: %s") % str(e))

    def __init__(self):
        vmmGObjectUI.__init__(self, "easymode.ui", "vmm-easy-mode")
        self._cleanup_on_app_close()

        self.conn = None
        self._os_list = vmmOSList()
        self.widget("easy-os-align").add(self._os_list.search_entry)
        self._os_list.connect("os-selected", self._os_selected_cb)

        self._detect_in_progress = False
        self._detected_for_iso = None
        self._detected_media_arch = None
        self._purpose_lock = False
        self._hw_lock = False
        self._gfx_lock = False
        self._mem_edited = False
        self._cpu_edited = False
        self._disk_edited = False
        self._gfx_edited = False
        self._pending_console = None
        self._customize_window = None
        self._customize_installer = None
        self._windows_unattend_iso = None
        self._windows_virtio_iso = None
        self._pending_windows = None
        self._install_cancel = threading.Event()

        model = Gtk.ListStore(str, str)
        self.widget("easy-conn").set_model(model)
        uiutil.init_combo_text_column(self.widget("easy-conn"), 1)

        self.builder.connect_signals(
            {
                "on_easy_delete_event": self._close_requested,
                "on_easy_cancel_clicked": self._close_requested,
                "on_easy_back_clicked": self._back_clicked,
                "on_easy_forward_clicked": self._forward_clicked,
                "on_easy_create_clicked": self._create_clicked,
                "on_easy_advanced_clicked": self._advanced_clicked,
                "on_easy_conn_changed": self._conn_changed,
                "on_easy_iso_browse_clicked": self._browse_iso,
                "on_easy_iso_changed": self._iso_changed,
                "on_easy_install_later_toggled": self._install_later_toggled,
                "on_easy_folder_browse_clicked": self._browse_folder,
                "on_easy_folder_changed": self._folder_changed,
                "on_easy_use_toggled": self._use_toggled,
                "on_easy_gfx_toggled": self._gfx_toggled,
                "on_easy_gfx_venus_toggled": self._venus_toggled,
                "on_easy_games_toggled": self._games_toggled,
                "on_easy_games_browse_clicked": self._browse_games_folder,
                "on_easy_games_changed": self._games_folder_changed,
                "on_easy_learn_linux_clicked": self._learn_more,
                "on_easy_learn_storage_clicked": self._learn_more,
                "on_easy_learn_gfx_clicked": self._learn_more,
                "on_easy_learn_window_clicked": self._learn_more,
                "on_easy_learn_games_clicked": self._learn_games,
                "on_easy_learn_mouse_clicked": self._learn_gaming,
                "on_easy_learn_finish_clicked": self._learn_more,
                "on_easy_learn_windows_clicked": self._learn_windows,
                "on_easy_win_unattended_toggled": self._win_unattended_toggled,
                "on_easy_win_edition_changed": self._win_edition_changed,
                "on_easy_win_generic_key_clicked": self._win_generic_key_clicked,
                "on_easy_win_account_later_toggled": self._win_account_later_toggled,
            }
        )
        for widget_id in (
            "easy-use-desktop",
            "easy-use-gaming",
            "easy-use-server",
            "easy-gfx-virgl",
            "easy-gfx-venus",
            "easy-gfx-2d",
            "easy-mouse-desktop",
            "easy-mouse-game",
            "easy-win-follow",
            "easy-win-scale",
        ):
            accessible = self.widget(widget_id).get_accessible()
            accessible.set_name(self.widget(widget_id + "-title").get_text())
            accessible.set_description(self.widget(widget_id + "-desc").get_text())

        for name in ("linux", "storage", "gfx", "window", "finish", "games", "mouse", "windows"):
            button = self.widget("easy-learn-" + name)
            button.set_focus_on_click(False)
            button.get_accessible().set_name(self.widget("easy-learn-%s-label" % name).get_text())

        for widget_id in (
            "easy-gfx-virgl",
            "easy-gfx-venus",
            "easy-gfx-2d",
            "easy-mouse-desktop",
            "easy-mouse-game",
            "easy-win-follow",
            "easy-win-scale",
        ):
            self.widget(widget_id).connect("toggled", self._refresh_display_summary)
        self.widget("easy-display-expander").connect(
            "notify::expanded", self._refresh_display_summary
        )

        for widget_id in (
            "easy-install-later",
            "easy-games-share",
            "easy-win-unattended",
            "easy-win-account-later",
            "easy-customize",
        ):
            # Long option text should wrap on smaller displays.
            label = self.widget(widget_id).get_child()
            label.set_line_wrap(True)
            label.set_xalign(0)

        for page in ("name", "win", "hw", "finish"):
            scroll = self.widget("easy-page-%s-scroll" % page)
            content = self.widget("easy-page-%s" % page)
            content.get_parent().remove(content)
            scroll.remove(scroll.get_child())
            column = _Column()
            column.add(content)
            column.show()
            scroll.add(column)

        footer = self.widget("easy-footer")
        buttons = self.widget("easy-buttons")
        footer.remove(buttons)
        column = _Column()
        column.add(buttons)
        column.show()
        footer.add(column)

        self._steps_shown = None
        self._current_page = PAGE_NAME
        self.widget("easy-pages").connect("switch-page", self._page_changed)
        self.widget("easy-mem").connect("value-changed", self._mem_changed)
        self.widget("easy-cpus").connect("value-changed", self._cpu_changed)
        self.widget("easy-disk").connect("value-changed", self._disk_changed)
        self.widget("easy-name").connect("changed", self._refresh_disk_path)
        self.bind_escape_key_close()

    def show(self, parent, uri):
        log.debug("Showing Easy Mode wizard")
        if not self.is_visible():
            self._reset_state(uri)
            self.topwin.set_transient_for(parent)
            vmmEngine.get_instance().increment_window_counter()
            self.topwin.maximize()
        self.topwin.present()

    def _close(self, ignore1=None, ignore2=None):
        if self.is_visible():
            log.debug("Closing Easy Mode wizard")
            vmmEngine.get_instance().decrement_window_counter()
        self.topwin.hide()
        self._cleanup_customize_window()
        self.conn = None
        self._customize_installer = None

    def _close_requested(self, *ignore):
        self._close()
        return 1

    def _cleanup(self):
        self._cleanup_customize_window()
        self.conn = None
        self._customize_installer = None

    def _reset_state(self, urihint=None):
        self.widget("easy-pages").set_current_page(PAGE_NAME)
        self.widget("easy-name").set_text("")
        self.widget("easy-iso").set_text("")
        self.widget("easy-folder").set_text("")
        self.widget("easy-games-folder").set_text("")
        self.widget("easy-install-later").set_active(False)
        self.widget("easy-customize").set_active(False)
        self.widget("easy-nonlinux-box").hide()
        self.widget("easy-display-expander").set_expanded(False)
        self._reset_windows_fields()
        self._cleanup_customize_window()
        self._customize_installer = None
        self._windows_unattend_iso = None
        self._windows_virtio_iso = None
        self._pending_windows = None
        self._os_list.reset_state()
        self._detected_for_iso = None
        self._detected_media_arch = None
        self._mem_edited = False
        self._cpu_edited = False
        self._disk_edited = False
        self._gfx_edited = False
        self._hw_lock = True
        try:
            self.widget("easy-disk").set_value(20)
        finally:
            self._hw_lock = False
        self.widget("easy-os-status").set_text(
            _("Choose install media to detect the operating system")
        )
        self.widget("easy-use-desktop").set_active(True)
        self._refresh_os_mode()
        self.widget("easy-games-share").set_active(True)
        self._populate_conn_list(urihint)
        if self.conn:
            self._apply_purpose_defaults()
        self._page_changed(None, None, PAGE_NAME)

    def _populate_conn_list(self, urihint=None):
        combo = self.widget("easy-conn")
        model = combo.get_model()
        model.clear()
        default = -1
        connmanager = vmmConnectionManager.get_instance()
        for connobj in connmanager.conns.values():
            if not connobj.is_active():
                continue
            if connobj.get_uri() == urihint:
                default = len(model)
            elif default < 0 and not connobj.is_remote():
                default = len(model)
            model.append([connobj.get_uri(), connobj.get_pretty_desc()])

        if default < 0 and len(model):
            default = 0
        if len(model):
            combo.set_active(default)
        combo.set_visible(len(model) > 1)
        self.widget("easy-conn-label").set_visible(len(model) > 1)
        self._set_conn_from_ui()

    def _set_conn_from_ui(self):
        uri = uiutil.get_list_selection(self.widget("easy-conn"), 0)
        connmanager = vmmConnectionManager.get_instance()
        self.conn = connmanager.conns.get(uri) if uri else None
        if not self.conn:
            self.err.show_err(_("No active connection to install on."))
            return
        self.conn.schedule_priority_tick(pollpool=True)
        self._refresh_hardware_limits()
        self._refresh_folder()
        self._refresh_games_folder()
        self._refresh_graphics_status()
        self._refresh_games_share()
        self._apply_resource_defaults()
        self._refresh_os_mode()
        if not self._gfx_edited:
            self._apply_purpose_defaults()

    def _refresh_hardware_limits(self):
        if not self.conn:
            return
        memory = int(self.conn.host_memory_size() or 0)
        if memory:
            self.widget("easy-mem").set_range(256, max(memory // 1024, 256))
            self.widget("easy-mem-host").set_text(_("Host has %s") % _pretty_memory(memory))
        cores, threads = self._host_cpu_counts()
        self.widget("easy-cpus").set_range(1, max(threads, 1))
        self.widget("easy-cpu-host").set_text(
            _("This computer has %(cores)d cores and %(threads)d threads.")
            % {"cores": cores, "threads": threads}
        )
        self._refresh_cpu_warning()

    def _host_memory_mib(self):
        if not self.conn:
            return 0
        return int(self.conn.host_memory_size() or 0) // 1024

    def _host_arch(self):
        if not self.conn:
            return None
        try:
            return self.conn.caps.host.cpu.arch
        except Exception:
            log.debug("Could not read host architecture", exc_info=True)
            return None

    def _guest_arch(self):
        if not self.conn:
            return self._host_arch() or "x86_64"
        try:
            guest = virtinst.Guest(self.conn.get_backend())
            guest.set_capabilities_defaults(guest.lookup_capsinfo())
            return guest.os.arch or self._host_arch() or "x86_64"
        except Exception:
            log.debug("Could not read guest architecture", exc_info=True)
            return self._host_arch() or "x86_64"

    def _available_guest_archs(self):
        archs = []
        if not self.conn:
            return archs
        try:
            for guest in self.conn.caps.guests:
                if guest.arch not in archs:
                    archs.append(guest.arch)
        except Exception:
            log.debug("Could not read available guest architectures", exc_info=True)
        return archs

    def _media_arch(self, iso=None):
        if iso:
            detected = OSDB.detect_media_arch(iso)
            if detected:
                return detected
        return self._detected_media_arch

    def _mapped_media_arch(self, iso=None):
        return map_media_arch_to_guest(
            self._media_arch(iso), self._host_arch(), self._available_guest_archs()
        )

    def _media_needs_advanced(self, iso):
        media_arch = self._media_arch(iso)
        if not media_arch:
            return False
        mapped = map_media_arch_to_guest(
            media_arch, self._host_arch(), self._available_guest_archs()
        )
        host_arch = self._host_arch()
        guest_arch = self._guest_arch()
        if mapped and mapped == guest_arch:
            return False
        if mapped and host_arch and mapped == host_arch:
            return False
        return True

    def _foreign_media_message(self, iso):
        media_arch = self._media_arch(iso) or _("unknown")
        mapped = map_media_arch_to_guest(
            media_arch, self._host_arch(), self._available_guest_archs()
        )
        if not mapped:
            return _(
                "This install media is %(arch)s. The matching QEMU system emulator "
                "is not installed. Continue in Advanced Mode after installing it."
            ) % {"arch": media_arch}
        return _(
            "This install media is %(arch)s. Easy Mode creates a %(host)s virtual "
            "machine for this computer. Continue in Advanced Mode to install it."
        ) % {"arch": media_arch, "host": self._guest_arch()}

    def _host_cpu_counts(self):
        if not self.conn:
            return 1, 1
        active = int(self.conn.host_active_processor_count() or 1)
        hostinfo = None
        try:
            hostinfo = self.conn.get_backend().getInfo()
        except Exception:
            log.debug("Could not read host CPU topology", exc_info=True)
        return host_cpu_counts(hostinfo, active)

    def _host_cpus(self):
        cores, _threads = self._host_cpu_counts()
        return cores

    def _refresh_cpu_warning(self):
        cores, _threads = self._host_cpu_counts()
        chosen = int(self.widget("easy-cpus").get_value())
        over = chosen > cores
        self.widget("easy-cpu-warn-icon").set_visible(over)
        box_style = self.widget("easy-cpu-warn-box").get_style_context()
        note_style = self.widget("easy-cpu-warn").get_style_context()
        if over:
            box_style.add_class("vmm-easy-warning")
            note_style.remove_class("vmm-easy-note")
            self.widget("easy-cpu-warn").set_text(
                _(
                    "Using more than %(cores)d processors can slow down "
                    "this computer and the VM. Prefer at most %(cores)d."
                )
                % {"cores": cores}
            )
        else:
            box_style.remove_class("vmm-easy-warning")
            note_style.add_class("vmm-easy-note")
            self.widget("easy-cpu-warn").set_text(
                _("Prefer at most %(cores)d processors, one for each core.") % {"cores": cores}
            )

    def _windows_ram_floor(self):
        osobj = self._os_list.get_selected_os()
        if not os_is_easy_windows(osobj):
            return 0
        try:
            res = osobj.get_recommended_resources()
            ram = res.get_recommended_ram(self._guest_arch()) or 0
            return int(ram // (1024 * 1024))
        except Exception:
            log.debug("Could not read Windows RAM recommendation", exc_info=True)
            return 4096 if osobj.name == "win11" else 2048

    def _apply_resource_defaults(self):
        if not self.conn:
            return
        use = self._selected_use()
        self._hw_lock = True
        try:
            if not self._mem_edited:
                ram = easy_ram_default(use, self._host_memory_mib())
                floor = self._windows_ram_floor()
                host_mib = self._host_memory_mib()
                if floor and host_mib:
                    floor = min(floor, max(host_mib - 1024, 256))
                ram = max(ram, floor)
                self.widget("easy-mem").set_value(ram)
            if not self._cpu_edited:
                self.widget("easy-cpus").set_value(easy_cpu_default(use, self._host_cpus()))
        finally:
            self._hw_lock = False

    def _mem_changed(self, src_ignore):
        if not self._hw_lock:
            self._mem_edited = True

    def _cpu_changed(self, src_ignore):
        if not self._hw_lock:
            self._cpu_edited = True
        self._refresh_cpu_warning()

    def _disk_changed(self, src_ignore):
        if not self._hw_lock:
            self._disk_edited = True

    def _home_vm_folder(self):
        return os.path.join(os.path.expanduser("~"), "VMs")

    def _home_games_folder(self):
        return os.path.join(os.path.expanduser("~"), "Games")

    def _pool_for_folder(self, folder):
        if not self.conn or not folder:
            return None
        folder = os.path.abspath(folder)
        try:
            pools = self.conn.get_backend().fetch_all_pools()
        except Exception:
            log.debug("Could not list storage pools", exc_info=True)
            return None
        for poolxml in pools:
            if poolxml.target_path and os.path.abspath(poolxml.target_path) == folder:
                return poolxml
        return None

    def _can_create_folder(self, folder):
        path = os.path.abspath(folder)
        while path and not os.path.exists(path):
            parent = os.path.dirname(path)
            if parent == path:
                break
            path = parent
        return bool(path) and os.path.isdir(path) and os.access(path, os.W_OK | os.X_OK)

    def _folder_is_usable(self, folder):
        if not folder:
            return False
        if os.path.isdir(folder):
            return True
        if self._pool_for_folder(folder) and self.conn and self.conn.is_test():
            return True
        return self._can_create_folder(folder)

    def _default_folder(self):
        saved = self.config.get_easy_mode_disk_folder()
        candidates = []
        if saved:
            candidates.append(saved)
        if self.conn:
            pool = self.conn.get_default_pool()
            if pool and pool.get_target_path():
                candidates.append(pool.get_target_path())
            elif self.conn.get_backend().is_privileged():
                candidates.append("/var/lib/libvirt/images")
            else:
                candidates.append(
                    os.path.join(
                        os.environ.get("XDG_DATA_HOME", os.path.expanduser("~/.local/share")),
                        "libvirt",
                        "images",
                    )
                )
        candidates.append(self._home_vm_folder())
        for folder in candidates:
            if self._folder_is_usable(folder):
                return folder
        return self._home_vm_folder()

    def _default_games_folder(self):
        saved = self.config.get_easy_mode_games_folder()
        if saved and self._folder_is_usable(saved):
            return saved
        return self._home_games_folder()

    def _refresh_folder(self):
        folder = self.widget("easy-folder").get_text().strip() or self._default_folder()
        if folder and self.widget("easy-folder").get_text() != folder:
            self.widget("easy-folder").set_text(folder)
        self._folder_changed(None)

    def _refresh_games_folder(self):
        folder = self.widget("easy-games-folder").get_text().strip() or self._default_games_folder()
        if folder and self.widget("easy-games-folder").get_text() != folder:
            self.widget("easy-games-folder").set_text(folder)
        self._games_folder_changed(None)

    def _folder_changed(self, src_ignore):
        folder = self.widget("easy-folder").get_text().strip()
        free = _folder_free_gib(folder)
        if free is None:
            self.widget("easy-folder-space").set_text(_("Free space could not be checked yet."))
        else:
            self.widget("easy-folder-space").set_text(_("%.1f GiB free on this disk") % free)

        warn = False
        if folder.startswith("/var/lib/libvirt"):
            warn = True
        disk = self.widget("easy-disk").get_value()
        if free is not None and free < max(disk, 20):
            warn = True
        self.widget("easy-folder-warn-box").set_visible(warn)
        self._refresh_disk_path()

    def _planned_disk_path(self):
        if not self.conn:
            return ""
        folder = self.widget("easy-folder").get_text().strip()
        if not folder:
            return ""
        name = self.widget("easy-name").get_text().strip() or "vm"
        folder = os.path.abspath(folder)
        fmt = self.conn.get_default_storage_format()
        suffix = virtinst.StorageVolume.get_file_extension_for_format(fmt) or ".qcow2"
        path = os.path.join(folder, name + suffix)
        idx = 1
        while os.path.exists(path):
            path = os.path.join(folder, "%s-%d%s" % (name, idx, suffix))
            idx += 1
        return path

    def _refresh_disk_path(self, src_ignore=None):
        path = self._planned_disk_path()
        if path:
            self.widget("easy-disk-path").set_text(_("Disk file: %s") % path)
        else:
            self.widget("easy-disk-path").set_text(_("The disk file path will be shown here."))

    def _games_folder_changed(self, src_ignore):
        folder = self.widget("easy-games-folder").get_text().strip()
        free = _folder_free_gib(folder)
        if not self._games_share_wanted():
            return
        if free is None:
            self.widget("easy-games-status").set_text(
                _("Free space for the games folder could not be checked yet.")
            )
        else:
            self.widget("easy-games-status").set_text(
                _("%.1f GiB free for downloaded games") % free
            )

    def _refresh_graphics_status(self):
        self._update_graphics_status()
        self._refresh_display_summary()

    def _update_graphics_status(self):
        if self._windows_selected():
            self.widget("easy-gfx-2d").set_active(True)
            self.widget("easy-gfx-status").set_text(_("Windows Easy Mode uses Virtio 2D."))
            return
        virgl_ok, venus_ok, reason = self._host_3d_caps()
        self.widget("easy-gfx-virgl").set_sensitive(virgl_ok)
        self.widget("easy-gfx-venus").set_sensitive(virgl_ok)
        if not virgl_ok:
            self._gfx_lock = True
            try:
                self.widget("easy-gfx-2d").set_active(True)
            finally:
                self._gfx_lock = False
            self.widget("easy-gfx-status").set_text(
                reason or _("This computer cannot run VirGL, so Virtio 2D will be used.")
            )
            return
        if not venus_ok:
            self.widget("easy-gfx-status").set_text(
                _("VirGL is available. Venus needs extra setup on this computer.")
            )
        else:
            self.widget("easy-gfx-status").set_text(_("VirGL is available."))

    def _host_3d_caps(self):
        if not self.conn:
            return False, False, _("No active connection to install on.")
        if self.conn.is_test():
            return True, True, None
        if self.config.get_graphics_type() == "vnc":
            return (
                False,
                False,
                _(
                    "This computer is set up for a simple remote display, "
                    "so VirGL is not available."
                ),
            )
        if not os.path.exists("/dev/dri") and not flatpak.host_exists("/dev/dri"):
            return False, False, _("No graphics device was found for VirGL.")
        venus_ok = bool(gfxdriver.find_render_server())
        sandbox = None
        try:
            sandbox = gfxdriver.read_seccomp_sandbox(self.conn)
        except Exception:
            log.debug("Could not read sandbox setting", exc_info=True)
        if sandbox is True:
            venus_ok = False
        return True, venus_ok, None

    def _host_share_ok(self):
        if not self.conn:
            return False, _("No active connection to install on.")
        if self.conn.is_test():
            return True, None
        if not find_virtiofsd():
            return False, _("This computer is missing the helper needed to share a games folder.")
        try:
            guest = virtinst.Guest(self.conn.get_backend())
            domcaps = guest.lookup_domcaps()
            if (
                not domcaps.supports_filesystem_virtiofs()
                or not domcaps.supports_memorybacking_memfd()
            ):
                return False, _("This computer cannot share a folder with the virtual machine.")
        except Exception:
            log.debug("Could not check folder sharing support", exc_info=True)
        return True, None

    def _refresh_games_share(self):
        gaming = self._selected_use() == USE_GAMING and not self._windows_selected()
        self.widget("easy-games-box").set_visible(gaming)
        if not gaming:
            return
        share_ok, reason = self._host_share_ok()
        self.widget("easy-games-share").set_sensitive(share_ok)
        self.widget("easy-games-folder-box").set_sensitive(
            share_ok and self.widget("easy-games-share").get_active()
        )
        if not share_ok:
            self.widget("easy-games-share").set_active(False)
            self.widget("easy-games-status").set_text(
                reason or _("This computer cannot share a games folder with the VM.")
            )
            return
        if not self.widget("easy-games-folder").get_text().strip():
            self._refresh_games_folder()
        self._games_toggled(self.widget("easy-games-share"))

    def _games_share_wanted(self):
        if self._windows_selected():
            return False
        return (
            self._selected_use() == USE_GAMING
            and self.widget("easy-games-share").get_active()
            and self.widget("easy-games-share").get_sensitive()
        )

    def _windows_selected(self):
        return os_is_easy_windows(self._os_list.get_selected_os())

    def _page_sequence(self):
        if self._windows_selected():
            return [PAGE_NAME, PAGE_WINDOWS, PAGE_HW, PAGE_FINISH]
        return [PAGE_NAME, PAGE_HW, PAGE_FINISH]

    def _refresh_steps(self, pagenum):
        seq = self._page_sequence()
        shown = (tuple(seq), pagenum)
        if shown == self._steps_shown:
            return
        self._steps_shown = shown

        names = {
            PAGE_NAME: _("System"),
            PAGE_WINDOWS: _("Windows install"),
            PAGE_HW: _("Setup"),
            PAGE_FINISH: _("Review"),
        }
        steps = self.widget("easy-steps")
        for child in steps.get_children():
            steps.remove(child)
            child.destroy()

        current = seq.index(pagenum) if pagenum in seq else 0
        for idx, page in enumerate(seq):
            if idx:
                line = _add_class(Gtk.Box(), "vmm-easy-step-line")
                line.set_valign(Gtk.Align.CENTER)
                steps.pack_start(line, False, False, 0)
            step = _add_class(Gtk.Box(spacing=6), "vmm-easy-step")
            if idx < current:
                _add_class(step, "vmm-easy-step-done")
            elif idx == current:
                _add_class(step, "vmm-easy-step-current")
            num = _add_class(Gtk.Label(label=str(idx + 1)), "vmm-easy-step-num")
            num.set_valign(Gtk.Align.CENTER)
            step.pack_start(num, False, False, 0)
            step.pack_start(Gtk.Label(label=names[page]), False, False, 0)
            steps.pack_start(step, False, False, 0)
        steps.show_all()
        steps.get_accessible().set_name(
            _("Step %(current)d of %(total)d: %(name)s")
            % {"current": current + 1, "total": len(seq), "name": names[seq[current]]}
        )

    def _next_page(self, page):
        seq = self._page_sequence()
        if page not in seq:
            return PAGE_HW if page == PAGE_NAME else page
        idx = seq.index(page)
        if idx + 1 < len(seq):
            return seq[idx + 1]
        return page

    def _prev_page(self, page):
        seq = self._page_sequence()
        if page not in seq:
            return PAGE_NAME
        idx = seq.index(page)
        if idx > 0:
            return seq[idx - 1]
        return page

    def _page_changed(self, ignore1, ignore2, pagenum):
        if isinstance(pagenum, Gtk.Notebook):
            pagenum = self.widget("easy-pages").get_current_page()
        self._current_page = pagenum
        self._refresh_steps(pagenum)
        page = self.widget("easy-pages").get_nth_page(pagenum)
        page.get_vadjustment().set_value(0)
        self.widget("easy-back").set_sensitive(pagenum != PAGE_NAME)
        self.widget("easy-forward").set_visible(pagenum != PAGE_FINISH)
        self.widget("easy-create").set_visible(pagenum == PAGE_FINISH)
        if pagenum == PAGE_WINDOWS:
            self._refresh_windows_page()
        if pagenum == PAGE_HW:
            self._refresh_os_mode()
            self._apply_resource_defaults()
            self._refresh_games_share()
            self._refresh_disk_path()
            self._refresh_display_summary()
        if pagenum == PAGE_FINISH:
            self._populate_summary()
        GLib.idle_add(self._settle_focus, pagenum)

    def _settle_focus(self, pagenum):
        # Avoid leaving keyboard focus on a Learn more button after a page change.
        if self.topwin is None or pagenum != self._current_page:
            return False
        focused = self.topwin.get_focus()
        if focused is None or focused.get_style_context().has_class("vmm-easy-learn"):
            target = "easy-create" if pagenum == PAGE_FINISH else "easy-forward"
            if pagenum == PAGE_NAME and self.widget("easy-iso").get_sensitive():
                target = "easy-iso"
            self.widget(target).grab_focus()
        return False

    def _back_clicked(self, src_ignore):
        page = self.widget("easy-pages").get_current_page()
        prev_page = self._prev_page(page)
        if prev_page != page:
            self.widget("easy-pages").set_current_page(prev_page)

    def _forward_clicked(self, src_ignore):
        page = self.widget("easy-pages").get_current_page()
        if not self._validate(page):
            return
        next_page = self._next_page(page)
        if next_page != page:
            self.widget("easy-pages").set_current_page(next_page)

    def _validate(self, page):
        if page == PAGE_NAME:
            return self._validate_name_page()
        if page == PAGE_WINDOWS:
            return self._validate_windows_page()
        if page == PAGE_HW:
            return self._validate_hw_page() and self._validate_use_page()
        return True

    def _validate_name_page(self):
        if not self.conn:
            return self.err.val_err(_("No active connection to install on."))
        if self.conn.is_remote():
            return self._offer_advanced(_("Easy Mode currently works with a local connection."))

        install_later = self.widget("easy-install-later").get_active()
        iso = self.widget("easy-iso").get_text().strip()
        if not install_later and not iso:
            return self.err.val_err(_("Choose install media, or install the OS later."))
        if not install_later and not os.path.exists(iso):
            return self.err.val_err(_("The install media could not be found."))
        if iso and media_is_compressed(iso):
            return self.err.val_err(
                _(
                    "This image is compressed. Decompress it, then choose the "
                    ".raw or .iso file. Disk images are imported in Advanced Mode."
                )
            )
        if iso and media_is_disk_image(iso):
            return self._offer_advanced(
                _(
                    "This file is a disk image. Easy Mode installs from an ISO "
                    "or installer image. Continue in Advanced Mode to import it."
                )
            )

        osobj = self._resolve_os()
        if not osobj:
            return self.err.val_err(_("Choose the operating system you are installing."))
        if not os_supports_easy_mode(osobj, self._host_arch()):
            self.widget("easy-nonlinux-box").show()
            return self._offer_advanced(self._unsupported_os_message())
        if iso and self._media_needs_advanced(iso):
            return self._offer_advanced(self._foreign_media_message(iso))

        if iso:
            vmmAddStorage.check_path_search(self, self.conn, iso, beginner=True)
        self._apply_os_recommendations(osobj)
        if not self.widget("easy-name").get_text().strip():
            guest = virtinst.Guest(self.conn.get_backend())
            guest.set_os_name(osobj.name)
            self.widget("easy-name").set_text(virtinst.Guest.generate_name(guest))
        return True

    def _ensure_folder(self, folder, missing_msg, create_msg):
        if not folder:
            return self.err.val_err(missing_msg)
        if os.path.exists(folder) and not os.path.isdir(folder):
            return self.err.val_err(_("That path is not a folder."))
        if not os.path.isdir(folder) and not self._pool_for_folder(folder):
            try:
                os.makedirs(folder, exist_ok=True)
            except Exception as e:
                return self.err.val_err(create_msg, e)
        return True

    def _validate_hw_page(self):
        folder = self.widget("easy-folder").get_text().strip()
        if not self._ensure_folder(
            folder,
            _("Choose a folder for the virtual machine files."),
            _("The VM folder could not be created. Choose a different folder."),
        ):
            return False
        self.config.set_easy_mode_disk_folder(folder)
        try:
            self._ensure_folder_pool(folder)
        except Exception as e:
            return self.err.val_err(
                _("The VM folder could not be prepared. Choose a different folder."),
                e,
            )
        if self._games_share_wanted():
            games = self.widget("easy-games-folder").get_text().strip()
            if not self._ensure_folder(
                games,
                _("Choose a folder for downloaded games."),
                _("The games folder could not be created. Choose a different folder."),
            ):
                return False
            self.config.set_easy_mode_games_folder(games)
            vmmAddStorage.check_path_search(self, self.conn, games, beginner=True)
        return True

    def _validate_use_page(self):
        if self._windows_selected():
            return True
        if self.widget("easy-gfx-venus").get_active():
            virgl_ok, venus_ok, reason = self._host_3d_caps()
            if not virgl_ok or not venus_ok:
                self.err.show_err(
                    _("Venus is not ready on this computer. VirGL will be used instead."),
                    details=reason or "",
                )
                self.widget("easy-gfx-virgl").set_active(True)
        return True

    def _offer_advanced(self, message):
        if self.err.yes_no(message, _("Open Advanced Mode now?")):
            self._advanced_clicked(None)
        return False

    def _apply_os_recommendations(self, osobj):
        try:
            res = osobj.get_recommended_resources()
            storage = res.get_recommended_storage(self._guest_arch())
        except Exception:
            log.debug("Could not read recommended resources", exc_info=True)
            return
        if storage and not self._disk_edited:
            self._hw_lock = True
            try:
                self.widget("easy-disk").set_value(max(storage // (1024**3), 1))
            finally:
                self._hw_lock = False

    def _ensure_folder_pool(self, folder):
        folder = os.path.abspath(folder)
        if self._pool_for_folder(folder):
            return
        backend = self.conn.get_backend()
        poolname = os.path.basename(folder).replace(" ", "_") or "easymode"
        poolname = virtinst.StoragePool.find_free_name(backend, poolname)
        poolxml = virtinst.StoragePool(backend)
        poolxml.name = poolname
        poolxml.type = poolxml.TYPE_DIR
        poolxml.target_path = folder
        poolxml.install(build=True, create=True, autostart=True)
        self.conn.schedule_priority_tick(pollpool=True)

    def _browse_iso(self, src_ignore):
        start = self.config.get_default_directory("media") or None
        path = self.err.browse_local(
            _("Choose install media or a disk image"),
            start_folder=start,
            _type=(EASY_MEDIA_EXTENSIONS, _("Install media and disk images")),
            maximize=True,
        )
        if path:
            self.widget("easy-iso").set_text(path)
            self.config.set_default_directory("media", os.path.dirname(path))

    def _browse_folder(self, src_ignore):
        start = self.widget("easy-folder").get_text().strip() or None
        path = self.err.browse_local(
            _("Choose a folder for VM files"),
            start_folder=start,
            dialog_type=Gtk.FileChooserAction.SELECT_FOLDER,
        )
        if path:
            self.widget("easy-folder").set_text(path)

    def _browse_games_folder(self, src_ignore):
        start = self.widget("easy-games-folder").get_text().strip() or None
        path = self.err.browse_local(
            _("Choose a folder for downloaded games"),
            start_folder=start,
            dialog_type=Gtk.FileChooserAction.SELECT_FOLDER,
        )
        if path:
            self.widget("easy-games-folder").set_text(path)

    def _iso_changed(self, src_ignore):
        iso = self.widget("easy-iso").get_text().strip()
        if not iso or iso == self._detected_for_iso:
            return
        if not os.path.exists(iso):
            return
        self._start_detect(iso)

    def _install_later_toggled(self, src):
        later = src.get_active()
        self.widget("easy-iso").set_sensitive(not later)
        self.widget("easy-iso-browse").set_sensitive(not later)
        if later:
            self.widget("easy-os-status").set_text(
                _("Choose the operating system you will install later.")
            )
        self._refresh_os_mode()

    def _start_detect(self, iso):
        if self._detect_in_progress:
            return
        self._detect_in_progress = True
        self.widget("easy-os-status").set_text(_("Detecting the operating system..."))
        self.widget("easy-forward").set_sensitive(False)

        results = {"osobj": None, "arch": None, "failed": False}

        def _detect():
            try:
                guessed = OSDB.guess_os_by_iso(iso)
                if guessed:
                    results["osobj"] = OSDB.lookup_os(guessed[0])
                results["arch"] = OSDB.detect_media_arch(iso)
            except Exception:
                log.exception("Easy Mode OS detection failed")
                results["failed"] = True
            GLib.idle_add(self._detect_finished, iso, results)

        thread = threading.Thread(target=_detect, name="EasyMode OS detect")
        thread.daemon = True
        thread.start()

    def _detect_finished(self, iso, results):
        self._detect_in_progress = False
        self.widget("easy-forward").set_sensitive(True)
        if self.widget("easy-iso").get_text().strip() != iso:
            return False
        self._detected_for_iso = iso
        self._detected_media_arch = results.get("arch")
        osobj = results.get("osobj")
        if osobj:
            self._os_list.select_os(osobj)
            self.widget("easy-os-status").set_text(
                _("%(os)s (detected from install media)") % {"os": osobj.label}
            )
            self._refresh_os_mode()
        else:
            self.widget("easy-os-status").set_text(
                _("The operating system could not be detected. Choose it below.")
            )
            self.widget("easy-nonlinux-box").hide()
            self._refresh_os_mode()
        return False

    def _resolve_os(self):
        osobj = self._os_list.get_selected_os()
        if osobj:
            return osobj
        text = self._os_list.search_entry.get_text().strip()
        if not text:
            return None
        lowered = text.lower()
        for candidate in OSDB.list_os():
            if candidate.label.lower() == lowered or candidate.name.lower() == lowered:
                self._os_list.select_os(candidate)
                return candidate
        return None

    def _os_selected_cb(self, src_ignore, osobj):
        if not osobj:
            return
        self.widget("easy-os-status").set_text(osobj.label)
        self._refresh_os_mode()

    def _use_toggled(self, src):
        if not src.get_active() or self._purpose_lock:
            return
        self._gfx_edited = False
        self._apply_purpose_defaults()
        self._apply_resource_defaults()
        self._refresh_games_share()

    def _gfx_toggled(self, src):
        if not src.get_active() or self._purpose_lock or self._gfx_lock:
            return
        self._gfx_edited = True

    def _games_toggled(self, src):
        active = bool(src.get_active()) and src.get_sensitive()
        self.widget("easy-games-folder-box").set_sensitive(active)
        if active:
            self._games_folder_changed(None)
        elif self._selected_use() == USE_GAMING and src.get_sensitive():
            self.widget("easy-games-status").set_text(
                _("Downloaded games will be stored on the VM disk.")
            )

    def _apply_purpose_defaults(self):
        self._purpose_lock = True
        try:
            if self._windows_selected():
                self.widget("easy-gfx-2d").set_active(True)
                self.widget("easy-mouse-desktop").set_active(True)
                self.widget("easy-win-follow").set_active(True)
                return
            virgl_ok, _venus_ok, _reason = self._host_3d_caps()
            if self.widget("easy-use-server").get_active():
                self.widget("easy-gfx-2d").set_active(True)
                self.widget("easy-mouse-desktop").set_active(True)
                self.widget("easy-win-scale").set_active(True)
            elif self.widget("easy-use-gaming").get_active():
                if virgl_ok:
                    self.widget("easy-gfx-virgl").set_active(True)
                else:
                    self.widget("easy-gfx-2d").set_active(True)
                self.widget("easy-mouse-game").set_active(True)
                self.widget("easy-win-follow").set_active(True)
            else:
                if virgl_ok:
                    self.widget("easy-gfx-virgl").set_active(True)
                else:
                    self.widget("easy-gfx-2d").set_active(True)
                self.widget("easy-mouse-desktop").set_active(True)
                self.widget("easy-win-follow").set_active(True)
        finally:
            self._purpose_lock = False

    def _venus_toggled(self, src):
        if not src.get_active():
            return
        virgl_ok, venus_ok, reason = self._host_3d_caps()
        if venus_ok:
            return
        self.err.show_err(
            _("Venus is not ready on this computer. VirGL will be used instead."),
            details=reason or "",
        )
        if virgl_ok:
            self.widget("easy-gfx-virgl").set_active(True)
        else:
            self.widget("easy-gfx-2d").set_active(True)
        self.widget("easy-gfx-status").set_text(
            _(
                "Venus can make some games run better, but this "
                "computer is not ready for it yet. VirGL can still "
                "be used."
            )
        )

    def _selected_use(self):
        if self._windows_selected():
            return USE_DESKTOP
        if self.widget("easy-use-gaming").get_active():
            return USE_GAMING
        if self.widget("easy-use-server").get_active():
            return USE_SERVER
        return USE_DESKTOP

    def _selected_gfx(self):
        if self._windows_selected():
            return GFX_2D
        if self.widget("easy-gfx-venus").get_active():
            return GFX_VENUS
        if self.widget("easy-gfx-2d").get_active():
            return GFX_2D
        return GFX_VIRGL

    def _pending_console_from_ui(self):
        if self._windows_selected():
            return {"follow": True, "game_mouse": False, "gfx": GFX_2D}
        return {
            "follow": self.widget("easy-win-follow").get_active(),
            "game_mouse": self.widget("easy-mouse-game").get_active(),
            "gfx": self._selected_gfx(),
        }

    def _refresh_display_summary(self, *ignore):
        gfx = {
            GFX_VIRGL: _("VirGL"),
            GFX_VENUS: _("Venus"),
            GFX_2D: _("Virtio 2D"),
        }[self._selected_gfx()]
        mouse = _("Desktop mouse")
        if self.widget("easy-mouse-game").get_active():
            mouse = _("Game mouse")
        window = _("Follows the window")
        if self.widget("easy-win-scale").get_active():
            window = _("Scaled to fit")
        self.widget("easy-display-summary").set_text(f"{gfx} · {mouse} · {window}")

        self.widget("easy-venus-note-box").set_visible(self.widget("easy-gfx-venus").get_active())
        expanded = self.widget("easy-display-expander").get_expanded()
        fallback = not self.widget("easy-gfx-virgl").get_sensitive()
        self.widget("easy-display-fallback").set_text(self.widget("easy-gfx-status").get_text())
        self.widget("easy-display-fallback-box").set_visible(fallback and not expanded)

    def _populate_summary(self):
        osobj = self._os_list.get_selected_os()
        gfx = {
            GFX_VIRGL: _("VirGL (OpenGL)"),
            GFX_VENUS: _("Venus (OpenGL and Vulkan)"),
            GFX_2D: _("Virtio 2D"),
        }[self._selected_gfx()]
        mouse = _("Desktop mouse")
        if not self._windows_selected() and self.widget("easy-mouse-game").get_active():
            mouse = _("Game mouse")
        window = _("Screen follows the window")
        if not self._windows_selected() and self.widget("easy-win-scale").get_active():
            window = _("Screen is scaled to fit")
        iso = self.widget("easy-iso").get_text().strip() or _("Install later")
        rows = [
            (_("Name"), self.widget("easy-name").get_text().strip() or "-"),
            (_("ISO"), iso),
            (_("OS"), osobj.label if osobj else "-"),
        ]
        if not self._windows_selected():
            use = {
                USE_DESKTOP: _("Desktop"),
                USE_GAMING: _("Gaming or 3D apps"),
                USE_SERVER: _("Server or text install"),
            }[self._selected_use()]
            rows.append((_("Use"), use))
        rows.extend(
            [
                (_("Memory"), _("%d MiB") % int(self.widget("easy-mem").get_value())),
                (_("CPUs"), str(int(self.widget("easy-cpus").get_value()))),
                (_("Disk"), _("%.1f GiB") % float(self.widget("easy-disk").get_value())),
                (_("Disk file"), self._planned_disk_path() or "-"),
            ]
        )
        if self._windows_selected():
            if self.widget("easy-install-later").get_active():
                rows.append((_("Windows install"), _("Later")))
            elif self.widget("easy-win-unattended").get_active():
                edition = self._windows_edition()
                rows.append(
                    (
                        _("Windows install"),
                        _("Automatic, %(edition)s")
                        % {"edition": _("Home") if edition == "home" else _("Pro")},
                    )
                )
                if self.widget("easy-win-account-later").get_active():
                    account = _("Create during setup")
                else:
                    account = _("Local user %s") % (
                        self.widget("easy-win-user").get_text().strip() or "-"
                    )
                rows.append((_("Windows account"), account))
            else:
                rows.append((_("Windows install"), _("Click through Setup")))
            rows.append((_("Windows drivers"), _("virtio-win guest tools after first sign-in")))
        games = self._games_share_wanted()
        if games:
            rows.append(
                (
                    _("Games folder on this computer"),
                    self.widget("easy-games-folder").get_text().strip(),
                )
            )
        rows.extend(
            [
                (_("Graphics"), gfx),
                (_("Mouse"), mouse),
                (_("Window"), window),
            ]
        )

        grid = self.widget("easy-summary")
        for child in grid.get_children():
            grid.remove(child)
            child.destroy()
        for idx, (key, value) in enumerate(rows):
            key_label = _add_class(Gtk.Label(label=key, xalign=0), "vmm-easy-note")
            key_label.set_valign(Gtk.Align.START)
            value_label = Gtk.Label(label=value, xalign=0)
            value_label.set_line_wrap(True)
            value_label.set_line_wrap_mode(Pango.WrapMode.WORD_CHAR)
            value_label.set_selectable(True)
            value_label.set_can_focus(False)
            value_label.set_hexpand(True)
            value_label.set_valign(Gtk.Align.START)
            grid.attach(key_label, 0, idx, 1, 1)
            grid.attach(value_label, 1, idx, 1, 1)
        grid.show_all()
        self.widget("easy-after-card").set_visible(games)

    def _open_docs(self, path):
        uri = Gio.File.new_for_path(path).get_uri()
        try:
            Gtk.show_uri_on_window(self.topwin, uri, Gtk.get_current_event_time())
        except Exception:
            self.err.show_err(
                _("The Easy Mode help file could not be opened."),
                details=path,
            )

    def _learn_more(self, src_ignore):
        self._open_docs(easy_mode_docs_path())

    def _learn_games(self, src_ignore):
        self._open_docs(games_folder_docs_path())

    def _learn_gaming(self, src_ignore):
        self._open_docs(gaming_docs_path())

    def _learn_windows(self, src_ignore):
        self._open_docs(windows_easy_mode_docs_path())

    def _reset_windows_fields(self):
        self.widget("easy-win-unattended").set_active(True)
        self.widget("easy-win-edition").set_active_id(winunattend.EDITION_PRO)
        self.widget("easy-win-key").set_text("")
        self.widget("easy-win-user").set_text(winunattend.default_windows_username())
        self.widget("easy-win-password").set_text("")
        self.widget("easy-win-account-later").set_active(False)
        self._refresh_windows_page()

    def _windows_edition(self):
        edition = self.widget("easy-win-edition").get_active_id()
        if edition in (winunattend.EDITION_HOME, winunattend.EDITION_PRO):
            return edition
        return winunattend.EDITION_PRO

    def _refresh_windows_page(self):
        unattended = self.widget("easy-win-unattended").get_active()
        later = self.widget("easy-win-account-later").get_active()
        self.widget("easy-win-auto-box").set_visible(unattended)
        self.widget("easy-win-manual-note").set_visible(not unattended)
        account_widgets = (
            "easy-win-user-label",
            "easy-win-user",
            "easy-win-password-label",
            "easy-win-password",
        )
        for name in account_widgets:
            self.widget(name).set_sensitive(unattended and not later)

    def _windows_easy_mode_label(self):
        host_arch = (self._host_arch() or "").lower()
        if host_arch in ("aarch64", "arm64"):
            return _("Windows 11")
        if host_arch in ("x86_64", "i686", "i386", "amd64", ""):
            return _("Windows 10 or Windows 11")
        return None

    def _unsupported_os_message(self):
        windows = self._windows_easy_mode_label()
        if windows:
            return _(
                "Easy Mode supports Linux and %(windows)s. "
                "Continue in Advanced Mode to install this operating system."
            ) % {"windows": windows}
        return _(
            "Easy Mode supports Linux on this computer. "
            "Continue in Advanced Mode to install this operating system."
        )

    def _refresh_os_mode(self):
        osobj = self._os_list.get_selected_os()
        windows = os_is_easy_windows(osobj)
        supported = os_supports_easy_mode(osobj, self._host_arch()) if osobj else True
        windows_label = self._windows_easy_mode_label()
        if windows_label:
            self.widget("easy-linux-note").set_text(
                _(
                    "Easy Mode can create Linux virtual machines, "
                    "and %(windows)s virtual machines."
                )
                % {"windows": windows_label}
            )
        else:
            self.widget("easy-linux-note").set_text(
                _("Easy Mode can create Linux virtual machines on this computer.")
            )
        self.widget("easy-nonlinux-label").set_text(self._unsupported_os_message())
        self.widget("easy-nonlinux-box").set_visible(bool(osobj) and not supported)
        linux_use = (
            "easy-use-card",
            "easy-display-card",
            "easy-hw-note",
        )
        for name in linux_use:
            self.widget(name).set_visible(not windows)
        self.widget("easy-win-hw-note").set_visible(windows)
        if windows:
            self.widget("easy-use-desktop").set_active(True)
            self.widget("easy-gfx-2d").set_active(True)
            self.widget("easy-mouse-desktop").set_active(True)
            self.widget("easy-win-follow").set_active(True)
            self.widget("easy-games-box").hide()
        if not self._gfx_edited:
            self._apply_purpose_defaults()
        self._refresh_display_summary()
        self._refresh_steps(self._current_page)

    def _validate_windows_page(self):
        if not self._windows_selected():
            return True
        if self.widget("easy-install-later").get_active():
            return True
        if not self.widget("easy-win-unattended").get_active():
            return True
        key = self.widget("easy-win-key").get_text().strip()
        if not winunattend.product_key_is_valid(key):
            return self.err.val_err(
                _(
                    "Enter a Windows product key, or use a generic install key. "
                    "A generic key does not activate Windows."
                )
            )
        if not self.widget("easy-win-account-later").get_active():
            username = self.widget("easy-win-user").get_text().strip()
            if not username:
                return self.err.val_err(
                    _("Enter a Windows username, or create the account during setup.")
                )
        return True

    def _win_unattended_toggled(self, src_ignore):
        self._refresh_windows_page()

    def _win_edition_changed(self, src_ignore):
        key = winunattend.normalize_product_key(self.widget("easy-win-key").get_text())
        if key in winunattend.GENERIC_KEYS.values():
            self.widget("easy-win-key").set_text(
                winunattend.generic_product_key(self._windows_edition())
            )

    def _win_generic_key_clicked(self, src_ignore):
        self.widget("easy-win-key").set_text(
            winunattend.generic_product_key(self._windows_edition())
        )

    def _win_account_later_toggled(self, src_ignore):
        self._refresh_windows_page()

    def _apply_windows_hardware(self, guest):
        winunattend.force_windows_storage_layout(guest)
        winunattend.force_windows_nic(guest)
        video = None
        for dev in guest.devices.video:
            video = dev
            break
        if video is None:
            video = virtinst.DeviceVideo(guest.conn)
            video.set_defaults(guest)
            guest.add_device(video)
        if guest.os.is_arm():
            video.model = "ramfb"
        else:
            video.model = "virtio"
        gfxdriver.apply_video_3d(guest, video, accel3d=False, sync_graphics=True)

    def _advanced_clicked(self, src_ignore):
        from .createvm import vmmCreateVM

        iso = self.widget("easy-iso").get_text().strip()
        prefill = {
            "name": self.widget("easy-name").get_text().strip(),
            "osobj": self._resolve_os(),
            "arch": self._media_arch(iso),
        }
        if iso and media_is_disk_image(iso):
            prefill["import_path"] = iso
        else:
            prefill["iso"] = iso
        uri = self.conn and self.conn.get_uri() or None
        parent = self.topwin.get_transient_for()
        self._close()
        vmmCreateVM.show_advanced(parent, uri, prefill)

    def _conn_changed(self, src_ignore):
        if self.widget("easy-conn").get_active() < 0:
            return
        self._set_conn_from_ui()

    def _create_clicked(self, src_ignore):
        if not self._validate(PAGE_NAME) or not self._validate(PAGE_HW):
            return
        if self._windows_selected() and not self._validate_windows_page():
            return
        if not self._validate_use_page():
            return
        try:
            guest, installer = self._build_guest()
        except Exception as e:
            self.err.show_err(_("The virtual machine could not be prepared."), e)
            return

        self._pending_console = self._pending_console_from_ui()
        self._pending_windows = None
        if self._windows_selected() and not self.widget("easy-install-later").get_active():
            if self.widget("easy-iso").get_text().strip():
                self._pending_windows = self._windows_install_options(guest)
        if self.widget("easy-customize").get_active():
            try:
                log.debug("User requested Easy Mode customize, launching dialog")
                self._show_customize_dialog(guest, installer)
            except Exception as e:
                self.err.show_err(_("The virtual machine could not be prepared."), e)
            return
        self._start_install(guest, installer)

    def _cancel_install(self, asyncjob):
        self._install_cancel.set()
        asyncjob.job_canceled = True

    def _vm_exists(self, guest):
        if not self.conn or not guest:
            return False
        for vm in self.conn.list_vms():
            if vm.get_uuid() == guest.uuid:
                return True
        return False

    def _cleanup_cancelled_install(self, guest):
        if self._vm_exists(guest):
            return
        try:
            virtinst.Installer.cleanup_created_disks(guest, virtinst.progress.ensure_meter(None))
        except Exception:
            log.debug("Could not clean up disks after cancelled install", exc_info=True)
        for path in (self._windows_unattend_iso,):
            if path and os.path.exists(path):
                try:
                    os.unlink(path)
                except OSError:
                    log.debug("Could not remove cancelled answer ISO %s", path, exc_info=True)

    def _start_install(self, guest, installer):
        self._install_cancel.clear()
        progWin = vmmAsyncJob(
            self._do_async_install,
            [guest, installer],
            self._install_finished_cb,
            [guest],
            _("Creating Virtual Machine"),
            _(
                "The virtual machine is now being created. "
                "Creating the disk may take a few minutes."
            ),
            self.topwin,
            cancel_cb=(self._cancel_install,),
        )
        progWin.run()

    def _cleanup_customize_window(self):
        if not self._customize_window:
            return

        # We can re-enter this: cleanup() -> close() -> "details-closed"
        window = self._customize_window
        virtinst_domain = self._customize_window.vm
        self._customize_window = None
        window.cleanup()
        virtinst_domain.cleanup()
        virtinst_domain = None

    def _show_customize_dialog(self, origguest, installer):
        from .object.domain import vmmDomainVirtinst

        orig_vdomain = vmmDomainVirtinst(self.conn, origguest, origguest.uuid, installer)
        self._customize_installer = installer

        def customize_finished_cb(src, vdomain):
            if not self.is_visible():
                return
            log.debug("User finished Easy Mode customize dialog, starting install")
            self._start_install(vdomain.get_backend(), self._customize_installer)

        def config_canceled_cb(src):
            log.debug("User closed Easy Mode customize window, closing wizard")
            self._close_requested()

        # We specifically don't use vmmVMWindow.get_instance here since
        # it's not a top level VM window
        self._cleanup_customize_window()
        self._customize_window = vmmVMWindow(orig_vdomain, self.topwin)
        self._customize_window.connect("customize-finished", customize_finished_cb)
        self._customize_window.connect("closed", config_canceled_cb)
        self._customize_window.show()

    def _build_guest(self):
        osobj = self._os_list.get_selected_os()
        guest = virtinst.Guest(self.conn.get_backend())
        try:
            guest.set_capabilities_defaults(guest.lookup_capsinfo())
        except Exception:
            log.debug("Could not apply capability defaults", exc_info=True)
        guest.set_os_name(osobj.name)
        if os_is_easy_windows(osobj) or guest.prefers_uefi():
            try:
                guest.enable_uefi()
            except Exception as e:
                if guest.prefers_uefi() or guest.os.is_arm():
                    fw = firmware_package_hint(guest.os.arch)
                    msg = _("UEFI firmware is required to install this virtual machine.")
                    if fw:
                        msg += " " + _("Install %s.") % fw
                    raise RuntimeError("%s %s" % (msg, e)) from e
                log.debug("UEFI was not enabled", exc_info=True)

        name = self.widget("easy-name").get_text().strip()
        if not name:
            name = virtinst.Guest.generate_name(guest)
            self.widget("easy-name").set_text(name)
        virtinst.Guest.validate_name(self.conn.get_backend(), name)
        guest.name = name
        mem = int(self.widget("easy-mem").get_value()) * 1024
        guest.memory = mem
        guest.currentMemory = mem
        vcpus = int(self.widget("easy-cpus").get_value())
        guest.vcpus = vcpus
        guest.cpu.set_topology_defaults(vcpus, create=True)

        folder = os.path.abspath(self.widget("easy-folder").get_text().strip())
        self._ensure_folder_pool(folder)
        fmt = self.conn.get_default_storage_format()
        path = self._planned_disk_path()
        if not path or os.path.exists(path):
            raise RuntimeError(_("The disk file already exists. Choose a different VM name."))

        disk = virtinst.DeviceDisk(self.conn.get_backend())
        disk.set_source_path(path)
        disk.device = "disk"
        pool = disk.get_parent_pool()
        size = float(self.widget("easy-disk").get_value())
        # Keep Easy Mode disks sparse so a new image only consumes space as
        # the guest writes. allocation=0 is the libvirt sparse/thin request.
        vol = virtinst.DeviceDisk.build_vol_install(
            disk.conn, os.path.basename(path), pool, size, True
        )
        vol.allocation = 0
        disk.set_vol_install(vol)
        if disk.get_vol_install().supports_format():
            disk.get_vol_install().format = fmt
        guest.add_device(disk)
        self._add_default_network(guest)

        iso = self.widget("easy-iso").get_text().strip()
        install_later = self.widget("easy-install-later").get_active()
        if iso and not install_later:
            installer = virtinst.Installer(self.conn.get_backend(), cdrom=iso)
        else:
            installer = virtinst.Installer(self.conn.get_backend(), no_install=True)

        installer.set_install_defaults(guest)
        self._apply_easy_overrides(guest)
        if os_is_easy_windows(osobj):
            self._apply_windows_hardware(guest)
        return guest, installer

    def _add_default_network(self, guest):
        net = virtinst.DeviceInterface(guest.conn)
        net.set_default_source()
        net.set_defaults(guest)
        guest.add_device(net)
        self._start_network_if_needed(net)

    def _start_network_if_needed(self, net):
        if net.type != virtinst.DeviceInterface.TYPE_VIRTUAL or not net.source:
            return
        if not self.conn:
            return
        try:
            netobj = self.conn.get_net_by_name(net.source)
        except Exception:
            log.debug("Could not look up network '%s'", net.source, exc_info=True)
            return
        if not netobj or netobj.is_active():
            return
        try:
            netstart.prepare_virtual_network(self.conn, netobj, self.err.yes_no)
        except netstart.NetworkStartCancelled as e:
            raise RuntimeError(str(e)) from e
        except Exception as e:
            raise RuntimeError(
                _("Could not start virtual network '%(device)s': %(error)s")
                % {
                    "device": net.source,
                    "error": str(e),
                }
            ) from e

    def _apply_easy_overrides(self, guest):
        gfx = self._selected_gfx()
        video = None
        for dev in guest.devices.video:
            video = dev
            break
        if video is None:
            video = virtinst.DeviceVideo(guest.conn)
            video.set_defaults(guest)
            guest.add_device(video)

        linux_video = "virtio"
        if gfx == GFX_2D:
            video.model = linux_video
            gfxdriver.apply_video_3d(guest, video, accel3d=False, sync_graphics=True)
        else:
            video.model = linux_video
            driver = gfxdriver.DRIVER_VENUS if gfx == GFX_VENUS else gfxdriver.DRIVER_VIRGL
            gfxdriver.apply_video_3d(
                guest,
                video,
                accel3d=True,
                blob=(gfx == GFX_VENUS),
                gfxdriver=driver,
                sync_graphics=True,
            )

        if not self._windows_selected() and self.widget("easy-mouse-game").get_active():
            # Keep the USB tablet and one relative mouse. The desktop stays
            # in client mouse mode so the pointer remains smooth. Capture
            # Mouse on the VM window switches to relative server mode.
            has_tablet = False
            has_ps2_mouse = False
            for inp in list(guest.devices.input):
                if inp.type == "tablet":
                    has_tablet = True
                elif inp.type == "mouse":
                    if inp.bus == "ps2" and not has_ps2_mouse:
                        has_ps2_mouse = True
                    else:
                        guest.remove_device(inp)
            if not has_tablet:
                tablet = virtinst.DeviceInput(guest.conn)
                tablet.type = "tablet"
                tablet.bus = "usb"
                tablet.set_defaults(guest)
                guest.add_device(tablet)
            if not has_ps2_mouse and guest.os.is_x86():
                mouse = virtinst.DeviceInput(guest.conn)
                mouse.type = "mouse"
                mouse.bus = "ps2"
                mouse.set_defaults(guest)
                guest.add_device(mouse)
            for graphics in guest.devices.graphics:
                graphics.mouse_mode = "client"

        if self._games_share_wanted():
            self._add_games_share(guest)

    def _add_games_share(self, guest):
        folder = os.path.abspath(self.widget("easy-games-folder").get_text().strip())
        if not guest.cpu.cells:
            guest.memoryBacking.source_type = "memfd"
            guest.memoryBacking.access_mode = "shared"
        fs = virtinst.DeviceFilesystem(guest.conn)
        fs.type = virtinst.DeviceFilesystem.TYPE_MOUNT
        fs.driver_type = "virtiofs"
        fs.source = folder
        fs.target = GAMES_MOUNT_TAG
        fs.set_defaults(guest)
        guest.add_device(fs)

    def _windows_install_options(self, guest):
        osobj = self._os_list.get_selected_os()
        return {
            "os_name": osobj.name if osobj else "win10",
            "edition": self._windows_edition(),
            "product_key": self.widget("easy-win-key").get_text().strip(),
            "username": self.widget("easy-win-user").get_text().strip()
            or winunattend.default_windows_username(),
            "password": self.widget("easy-win-password").get_text(),
            "hostname": guest.name,
            "unattended": self.widget("easy-win-unattended").get_active(),
            "create_account_during_setup": self.widget("easy-win-account-later").get_active(),
            "arch": guest.os.arch,
        }

    def _prepare_windows_media(self, guest, meter):
        options = self._pending_windows
        if not options:
            return
        unattend_iso, virtio_iso = winunattend.prepare_windows_install_media(
            guest, options, meter=meter, cancel_check=self._install_cancel.is_set
        )
        self._windows_unattend_iso = unattend_iso
        self._windows_virtio_iso = virtio_iso

    def _do_async_install(self, asyncjob, guest, installer):
        meter = asyncjob.get_meter()
        self._prepare_windows_media(guest, meter)
        if self._install_cancel.is_set():
            raise winunattend.InstallCancelled(_("Virtual machine creation was cancelled."))
        installer.start_install(guest, meter=meter)
        self.conn.schedule_priority_tick(pollvm=True)
        foundvm = None
        for _count in range(200):
            for vm in self.conn.list_vms():
                if vm.get_uuid() == guest.uuid:
                    foundvm = vm
                    break
            if foundvm:
                break
            time.sleep(0.1)

        if not foundvm:
            return

        # virt-install sets on_reboot=destroy for the install boot, so the
        # first guest reboot powers the VM off. Restart it with the
        # post-install XML, matching Advanced Mode.
        if foundvm.is_shutoff():
            foundvm.startup()
        elif installer.requires_postboot_xml_changes():
            vm = foundvm

            def cb():
                vm.connect_opt_out("state-changed", self._check_install_status)
                return False

            self.idle_add(cb)

    def _check_install_status(self, vm):
        if vm.is_crashed():
            log.debug("VM crashed, cancelling install plans.")
            return True

        if not vm.is_shutoff():
            return

        if vm.get_install_abort():
            log.debug("User manually shutdown VM, not restarting guest after install.")
            return True

        try:
            log.debug("Install should be completed, starting VM.")
            vm.startup()
        except Exception as e:
            self.err.show_err(_("Error continuing install: %s") % str(e))

        return True

    def _install_finished_cb(self, error, details, guest):
        if self._install_cancel.is_set():
            self._cleanup_cancelled_install(guest)
            return
        if error:
            self.err.show_err(_("Unable to complete install: '%s'") % error, details=details)
            return

        foundvm = None
        for vm in self.conn.list_vms():
            if vm.get_uuid() == guest.uuid:
                foundvm = vm
                break
        if foundvm and self._pending_console:
            scaling, resizeguest = easy_console_display_settings(
                self._pending_console.get("gfx"),
                self._pending_console.get("follow"),
            )
            if scaling is not None:
                foundvm.set_console_scaling(scaling)
            if resizeguest is not None:
                foundvm.set_console_resizeguest(resizeguest)
            foundvm.set_easy_game_mouse(self._pending_console.get("game_mouse"))

        self._close()
        if foundvm:
            window = vmmVMWindow.get_instance(self, foundvm)
            window.show()
            window.topwin.maximize()


def _pretty_memory(mem_kib):
    gib = mem_kib / (1024.0 * 1024.0)
    if gib >= 1:
        return _("%.0f GiB") % gib
    return _("%d MiB") % int(mem_kib / 1024.0)


def _folder_free_gib(folder):
    if not folder:
        return None
    path = folder
    while path and not os.path.exists(path):
        parent = os.path.dirname(path)
        if parent == path:
            break
        path = parent
    if not path or not os.path.exists(path):
        return None
    try:
        usage = shutil.disk_usage(path)
        return usage.free / (1024.0**3)
    except Exception:
        return None
