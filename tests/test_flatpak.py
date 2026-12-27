# This work is licensed under the GNU GPLv2 or later.
# See the COPYING file in the top-level directory.

from virtManager.lib import flatpak


def test_host_paths_are_unchanged_outside_flatpak(monkeypatch):
    monkeypatch.setattr(flatpak, "in_flatpak", lambda: False)
    assert flatpak.host_fs_path("/usr/bin/qemu-kvm") == "/usr/bin/qemu-kvm"
    assert flatpak.host_fs_path("/etc/libvirt/qemu.conf") == "/etc/libvirt/qemu.conf"


def test_host_paths_are_remapped_inside_flatpak(monkeypatch):
    monkeypatch.setattr(flatpak, "in_flatpak", lambda: True)
    assert flatpak.host_fs_path("/usr/bin/qemu-kvm") == "/run/host/usr/bin/qemu-kvm"
    assert flatpak.host_fs_path("/etc/libvirt/qemu.conf") == (
        "/run/host/etc/libvirt/qemu.conf"
    )
    assert flatpak.host_fs_path("/home/fd/disk.qcow2") == "/home/fd/disk.qcow2"
