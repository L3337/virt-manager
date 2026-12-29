# This work is licensed under the GNU GPLv2 or later.
# See the COPYING file in the top-level directory.

import builtins
import os

from virtinst.connection import VirtinstConnection
from virtManager.lib import flatpak


if not hasattr(builtins, "_"):
    builtins._ = lambda message: message


def _connectauth():
    import gi

    gi.require_version("Gtk", "3.0")
    gi.require_version("Gdk", "3.0")
    from virtManager import config as _config
    from virtManager.lib import connectauth

    ignore = _config
    return connectauth


def test_host_paths_are_unchanged_outside_flatpak(monkeypatch):
    monkeypatch.setattr(flatpak, "in_flatpak", lambda: False)
    assert flatpak.host_fs_path("/usr/bin/qemu-kvm") == "/usr/bin/qemu-kvm"
    assert flatpak.host_fs_path("/etc/libvirt/qemu.conf") == "/etc/libvirt/qemu.conf"


def test_host_paths_are_remapped_inside_flatpak(monkeypatch):
    monkeypatch.setattr(flatpak, "in_flatpak", lambda: True)
    assert flatpak.host_fs_path("/usr/bin/qemu-kvm") == "/run/host/usr/bin/qemu-kvm"
    assert flatpak.host_fs_path("/etc/libvirt/qemu.conf") == ("/run/host/etc/libvirt/qemu.conf")
    assert flatpak.host_fs_path("/home/fd/disk.qcow2") == "/home/fd/disk.qcow2"


def test_flatpak_cache_dir_uses_host_home(monkeypatch):
    monkeypatch.setattr(os.path, "exists", lambda path: path == "/.flatpak-info")
    monkeypatch.setenv("XDG_CACHE_HOME", "/home/fd/.var/app/io.github.l3337.virt-manager/cache")
    monkeypatch.setenv("HOME", "/home/fd")
    assert VirtinstConnection.get_app_cache_dir() == "/home/fd/.cache/virt-manager"


def test_native_cache_dir_uses_xdg_cache_home(monkeypatch):
    monkeypatch.setattr(os.path, "exists", lambda path: False)
    monkeypatch.setenv("XDG_CACHE_HOME", "/tmp/xdg-cache")
    assert VirtinstConnection.get_app_cache_dir() == "/tmp/xdg-cache/virt-manager"


def test_portal_paths_are_unchanged_outside_flatpak(monkeypatch):
    monkeypatch.setattr(flatpak, "in_flatpak", lambda: False)
    path = "/run/user/1000/doc/abc123/disk.iso"
    assert flatpak.host_visible_path(path) == path


def test_portal_paths_are_rewritten_inside_flatpak(monkeypatch):
    monkeypatch.setattr(flatpak, "in_flatpak", lambda: True)
    monkeypatch.setattr(flatpak, "_document_host_path", lambda doc_id: "/home/fd/disk.iso")
    path = "/run/user/1000/doc/abc123/disk.iso"
    assert flatpak.host_visible_path(path) == "/home/fd/disk.iso"


def test_flatpak_first_run_points_to_guide(monkeypatch):
    connectauth = _connectauth()
    monkeypatch.setattr(flatpak, "in_flatpak", lambda: True)
    monkeypatch.setattr(flatpak, "system_libvirt_socket_present", lambda: False)
    msg = connectauth.setup_first_uri(None, None)
    assert "Flatpak guide" in msg
    assert flatpak.FLATPAK_GUIDE_URL in msg
    assert "detect a default hypervisor" not in msg


def test_flatpak_first_run_missing_socket_points_to_guide(monkeypatch):
    connectauth = _connectauth()
    monkeypatch.setattr(flatpak, "in_flatpak", lambda: True)
    monkeypatch.setattr(flatpak, "host_qemu_present", lambda: True)
    monkeypatch.setattr(flatpak, "system_libvirt_socket_present", lambda: False)
    msg = connectauth.setup_first_uri(None, "qemu:///system")
    assert flatpak.FLATPAK_GUIDE_URL in msg
    assert "permission" in msg


def test_flatpak_first_run_missing_qemu_points_to_guide(monkeypatch):
    connectauth = _connectauth()
    monkeypatch.setattr(flatpak, "in_flatpak", lambda: True)
    monkeypatch.setattr(flatpak, "host_qemu_present", lambda: False)
    monkeypatch.setattr(flatpak, "system_libvirt_socket_present", lambda: True)
    msg = connectauth.setup_first_uri(None, "qemu:///system")
    assert flatpak.FLATPAK_GUIDE_URL in msg


def test_flatpak_later_launch_missing_socket_points_to_guide(monkeypatch):
    connectauth = _connectauth()
    monkeypatch.setattr(flatpak, "in_flatpak", lambda: True)
    monkeypatch.setattr(flatpak, "host_qemu_present", lambda: True)
    monkeypatch.setattr(flatpak, "system_libvirt_socket_present", lambda: False)
    msg = connectauth.flatpak_host_ready_error()
    assert flatpak.FLATPAK_GUIDE_URL in msg
    assert "permission" in msg


def test_flatpak_later_launch_ready_host_has_no_error(monkeypatch):
    connectauth = _connectauth()
    monkeypatch.setattr(flatpak, "in_flatpak", lambda: True)
    monkeypatch.setattr(flatpak, "host_qemu_present", lambda: True)
    monkeypatch.setattr(flatpak, "system_libvirt_socket_present", lambda: True)
    assert connectauth.flatpak_host_ready_error() is None


def test_native_later_launch_skips_flatpak_host_error(monkeypatch):
    connectauth = _connectauth()
    monkeypatch.setattr(flatpak, "in_flatpak", lambda: False)
    monkeypatch.setattr(flatpak, "host_qemu_present", lambda: False)
    monkeypatch.setattr(flatpak, "system_libvirt_socket_present", lambda: False)
    assert connectauth.flatpak_host_ready_error() is None


def test_host_qemu_present_uses_flatpak_host_paths(monkeypatch):
    monkeypatch.setattr(flatpak, "in_flatpak", lambda: True)
    monkeypatch.setattr(flatpak, "host_exists", lambda path: path == "/usr/libexec/qemu-kvm")
    monkeypatch.setattr(flatpak, "host_glob", lambda pattern: [])
    assert flatpak.host_qemu_present() is True


def test_native_first_run_keeps_generic_message(monkeypatch):
    connectauth = _connectauth()
    monkeypatch.setattr(flatpak, "in_flatpak", lambda: False)
    msg = connectauth.setup_first_uri(None, None)
    assert "detect a default hypervisor" in msg
    assert flatpak.FLATPAK_GUIDE_URL not in msg


class _FakeConn:
    def __init__(self, uri="qemu:///system"):
        self._uri = uri

    def get_uri(self):
        return self._uri

    def is_remote(self):
        return False

    def is_xen(self):
        return False

    def get_uri_transport(self):
        return "unix"


def test_flatpak_connect_error_points_to_guide(monkeypatch):
    connectauth = _connectauth()
    monkeypatch.setattr(flatpak, "in_flatpak", lambda: True)
    err = connectauth.connect_error(_FakeConn(), "permission denied", "trace", False)
    assert flatpak.FLATPAK_GUIDE_URL in err.msg
    assert "Could not detect a local session" not in err.msg


def test_native_connect_error_keeps_socket_hint(monkeypatch):
    connectauth = _connectauth()
    monkeypatch.setattr(flatpak, "in_flatpak", lambda: False)
    err = connectauth.connect_error(
        _FakeConn(), "failed", "Failed to connect socket to /run/libvirt/virtqemud-sock", False
    )
    assert "libvirt daemon is running" in err.msg
    assert flatpak.FLATPAK_GUIDE_URL not in err.msg
