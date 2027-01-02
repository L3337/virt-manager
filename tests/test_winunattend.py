# Copyright (C) 2026
#
# This work is licensed under the GNU GPLv2 or later.
# See the COPYING file in the top-level directory.

import builtins
import os
import subprocess
import tempfile

from virtinst import DeviceDisk
from virtinst import DeviceInterface
from virtinst import Guest
from virtinst import OSDB

from tests import utils
from virtManager import winunattend


if not hasattr(builtins, "_"):
    builtins._ = lambda message: message


def _options(**kwargs):
    data = {
        "os_name": "win11",
        "edition": "pro",
        "product_key": "VK7JG-NPHTM-C97JM-9MPGT-3V66T",
        "username": "alice",
        "password": "secret",
        "hostname": "win11-vm",
        "unattended": True,
        "create_account_during_setup": False,
        "locale": "en-US",
        "arch": "amd64",
    }
    data.update(kwargs)
    return data


def test_easy_mode_os_gating():
    assert winunattend.os_supports_easy_mode(OSDB.lookup_os("win10"))
    assert winunattend.os_supports_easy_mode(OSDB.lookup_os("win11"))
    assert winunattend.os_supports_easy_mode(OSDB.lookup_os("fedora40"))
    assert winunattend.os_is_easy_windows(OSDB.lookup_os("win10"))
    assert winunattend.os_is_easy_windows(OSDB.lookup_os("win11"))
    assert not winunattend.os_supports_easy_mode(OSDB.lookup_os("win7"))
    assert not winunattend.os_supports_easy_mode(OSDB.lookup_os("win8.1"))
    assert not winunattend.os_supports_easy_mode(OSDB.lookup_os("win2k22"))
    freebsd = OSDB.lookup_os("freebsd13.0")
    if freebsd:
        assert not winunattend.os_supports_easy_mode(freebsd)


def test_generic_keys_and_product_key_format():
    assert winunattend.generic_product_key("home") == "YTMG3-N6DKC-DKB77-7M9GH-8HVX7"
    assert winunattend.generic_product_key("pro") == "VK7JG-NPHTM-C97JM-9MPGT-3V66T"
    assert winunattend.product_key_is_valid("vk7jg-nphtm-c97jm-9mpgt-3v66t")
    assert not winunattend.product_key_is_valid("not-a-key")


def test_unattended_xml_gpt_local_account_and_drivers():
    xml = winunattend.generate_autounattend_xml(_options())
    assert "<Type>EFI</Type>" in xml
    assert "<Type>MSR</Type>" in xml
    assert "<Type>Primary</Type>" in xml
    assert "<PartitionID>3</PartitionID>" in xml
    assert "VK7JG-NPHTM-C97JM-9MPGT-3V66T" in xml
    assert "<Name>alice</Name>" in xml
    assert "<HideOnlineAccountScreens>true</HideOnlineAccountScreens>" in xml
    assert "Windows 11 Pro" in xml
    assert "viostor\\w11\\amd64" in xml
    assert "NetKVM\\w11\\amd64" in xml
    assert "BypassTPMCheck" in xml
    assert xml.count('component name="Microsoft-Windows-Setup"') == 1
    assert "install-guest-tools.cmd" in xml
    assert "BypassNRO" in xml
    specialize = xml.split('pass="specialize"', 1)[1].split('pass="oobeSystem"', 1)[0]
    assert "virtio-win-guest-tools" not in specialize
    assert "install-guest-tools.ps1" not in specialize
    oobe = xml.split('pass="oobeSystem"', 1)[1]
    assert "install-guest-tools.cmd" in oobe
    command = winunattend.guest_tools_install_command()
    assert "install-guest-tools.cmd" in command
    assert "for %d in (" in command
    assert "%%d" not in command
    assert len(command) <= winunattend.FIRST_LOGON_COMMAND_MAX
    script = winunattend.generate_first_logon_script()
    assert "virtio-win-guest-tools.exe" in script
    assert "for %%d in (" in script
    assert "if exist %%d:\\virtio-win-guest-tools.exe" in script
    assert "if exist %%d:\\install-guest-tools.ps1" in script
    assert "ACCEPTEULA=1" in script
    ps1 = winunattend.generate_guest_tools_script()
    assert "virtio-win-guest-tools.exe" in ps1
    assert "spice-agent" in ps1
    assert "VioGpuSrv" in ps1
    assert "FE_viogpudo_service" in ps1
    assert "REBOOT=ReallySuppress" in ps1
    assert "vgpusrv.exe" in ps1
    assert "viogpuap.exe" in ps1
    assert "ACCEPTEULA=1" in ps1
    assert "Register-ScheduledTask" in ps1
    assert "IsSystem" in ps1
    assert winunattend.GUEST_TOOLS_TASK in ps1


def test_unattended_xml_deferred_account():
    xml = winunattend.generate_autounattend_xml(
        _options(create_account_during_setup=True, os_name="win10", edition="home")
    )
    assert "<AcceptEula>true</AcceptEula>" in xml
    assert "YTMG3-N6DKC-DKB77-7M9GH-8HVX7" not in xml
    assert "Windows 10 Home" in xml
    assert "<LocalAccount" not in xml
    assert "<HideOnlineAccountScreens>" not in xml
    assert "viostor\\w10\\amd64" in xml
    assert "install-guest-tools.cmd" in xml
    specialize = xml.split('pass="specialize"', 1)[1].split('pass="oobeSystem"', 1)[0]
    assert "virtio-win-guest-tools" not in specialize
    assert "install-guest-tools.cmd" in xml.split('pass="oobeSystem"', 1)[1]


def test_unattended_xml_arm64_driver_paths():
    xml = winunattend.generate_autounattend_xml(_options(arch="aarch64"))
    assert 'processorArchitecture="arm64"' in xml
    assert "viostor\\w11\\ARM64" in xml
    assert "NetKVM\\w11\\ARM64" in xml
    assert "amd64" not in xml
    ps1 = winunattend.generate_guest_tools_script("aarch64")
    assert "viogpudo\\" in ps1
    assert "ARM64" in ps1
    assert "virtio-win-gt-x64.msi" not in ps1
    assert winunattend.windows_unattend_arch("aarch64") == "arm64"
    assert winunattend.windows_driver_folder("arm64") == "ARM64"
    win11 = OSDB.lookup_os("win11")
    win10 = OSDB.lookup_os("win10")
    assert winunattend.windows_easy_mode_supported(win11, "aarch64")
    assert not winunattend.windows_easy_mode_supported(win10, "aarch64")
    assert not winunattend.windows_easy_mode_supported(win11, "ppc64le")
    assert winunattend.windows_easy_mode_supported(win10, "x86_64")


def test_driver_only_xml_skips_disk_and_account():
    xml = winunattend.generate_autounattend_xml(_options(unattended=False, product_key=""))
    assert "<DriverPaths>" in xml
    assert "<DiskConfiguration>" not in xml
    assert "<LocalAccount" not in xml
    assert "install-guest-tools.cmd" in xml
    assert 'pass="specialize"' not in xml
    assert "install-guest-tools.cmd" in xml.split('pass="oobeSystem"', 1)[1]


def test_password_is_xml_escaped():
    xml = winunattend.generate_autounattend_xml(_options(password='a&b<c>"'))
    assert "a&amp;b&lt;c&gt;&quot;" in xml
    assert 'a&b<c>"' not in xml


def test_build_unattended_iso_contains_answer_file():
    xml = winunattend.generate_autounattend_xml(_options())
    with tempfile.TemporaryDirectory() as scratch:
        xml_path = os.path.join(scratch, "autounattend.xml")
        script_path = os.path.join(scratch, winunattend.FIRST_LOGON_SCRIPT)
        ps1_path = os.path.join(scratch, winunattend.FIRST_LOGON_PS1)
        with open(xml_path, "w", encoding="utf-8") as fh:
            fh.write(xml)
        with open(script_path, "w", encoding="utf-8") as fh:
            fh.write(winunattend.generate_first_logon_script())
        with open(ps1_path, "w", encoding="utf-8") as fh:
            fh.write(winunattend.generate_guest_tools_script())
        from virtinst.install.installerinject import perform_cdrom_injections

        iso = perform_cdrom_injections([xml_path, script_path, ps1_path], scratch)
        assert os.path.isfile(iso)
        assert os.path.getsize(iso) > 0
        assert winunattend.is_unattended_iso_path(iso)
        listing = subprocess.check_output(
            ["xorriso", "-indev", iso, "-find", "/", "-maxdepth", "1"],
            stderr=subprocess.STDOUT,
            text=True,
        )
        assert "autounattend.xml" in listing.lower()
        assert winunattend.FIRST_LOGON_SCRIPT in listing
        assert winunattend.FIRST_LOGON_PS1 in listing


def test_windows_hardware_layout_uses_default_cd_on_aarch64():
    conn = utils.URIs.openconn(utils.URIs.kvm_aarch64)
    guest = Guest(conn)
    guest.set_capabilities_defaults(guest.lookup_capsinfo())
    guest.set_os_name("win11")
    disk = DeviceDisk(conn)
    disk.device = "disk"
    guest.add_device(disk)
    cdrom = DeviceDisk(conn)
    cdrom.device = "cdrom"
    guest.add_device(cdrom)
    guest.set_defaults(None)

    winunattend.force_windows_storage_layout(guest)

    disks = [dev for dev in guest.devices.disk if dev.device == "disk"]
    cdroms = [dev for dev in guest.devices.disk if dev.is_cdrom()]
    expected_cd_bus = "scsi" if guest.supports_virtioscsi() else "usb"
    assert disks
    assert all(dev.bus == "virtio" for dev in disks)
    assert cdroms
    assert all(dev.bus == expected_cd_bus for dev in cdroms)
    assert winunattend.windows_cdrom_bus(guest) == expected_cd_bus


def test_linux_aarch64_default_cdrom_uses_scsi():
    conn = utils.URIs.openconn(utils.URIs.kvm_aarch64)
    guest = Guest(conn)
    guest.set_capabilities_defaults(guest.lookup_capsinfo())
    guest.set_os_name("debian13")
    cdrom = DeviceDisk(conn)
    cdrom.device = "cdrom"
    guest.add_device(cdrom)
    guest.set_defaults(None)
    assert cdrom.bus == "scsi"


def test_windows_hardware_layout_uses_virtio_disk_and_sata_cd():
    conn = utils.URIs.open_testdefault_cached()
    guest = Guest(conn)
    guest.set_os_name("win11")
    disk = DeviceDisk(conn)
    disk.device = "disk"
    guest.add_device(disk)
    net = DeviceInterface(conn)
    net.set_default_source()
    guest.add_device(net)
    cdrom = DeviceDisk(conn)
    cdrom.device = "cdrom"
    guest.add_device(cdrom)
    guest.set_defaults(None)

    winunattend.force_windows_storage_layout(guest)
    winunattend.force_windows_nic(guest)

    disks = [dev for dev in guest.devices.disk if dev.device == "disk"]
    cdroms = [dev for dev in guest.devices.disk if dev.is_cdrom()]
    assert disks
    assert all(dev.bus == "virtio" for dev in disks)
    assert cdroms
    assert all(dev.bus == "sata" for dev in cdroms)
    assert all(nic.model == "virtio" for nic in guest.devices.interface)


def test_virtio_win_download_ends_meter_without_arguments(monkeypatch, tmp_path):
    class FakeMeter:
        def __init__(self):
            self.ended = False

        def start(self, text, size):
            pass

        def update(self, read):
            pass

        def end(self):
            self.ended = True

    class FakeResponse:
        headers = {"Content-Length": str(winunattend.MIN_VIRTIO_WIN_BYTES)}

        def raise_for_status(self):
            pass

        def iter_content(self, chunk_size):
            yield b"x" * winunattend.MIN_VIRTIO_WIN_BYTES

        def close(self):
            pass

    dest = tmp_path / "virtio-win.iso"
    monkeypatch.setattr(winunattend, "virtio_win_cache_path", lambda guest: str(dest))
    monkeypatch.setattr(winunattend.requests, "get", lambda *args, **kwargs: FakeResponse())
    meter = FakeMeter()

    path = winunattend.download_virtio_win(object(), meter=meter)

    assert path == str(dest)
    assert meter.ended
    assert dest.stat().st_size >= winunattend.MIN_VIRTIO_WIN_BYTES


def test_virtio_win_download_can_be_cancelled(monkeypatch, tmp_path):
    class FakeMeter:
        def start(self, text, size):
            pass

        def update(self, read):
            pass

        def end(self):
            pass

    class FakeResponse:
        headers = {"Content-Length": str(winunattend.MIN_VIRTIO_WIN_BYTES)}
        closed = False

        def raise_for_status(self):
            pass

        def iter_content(self, chunk_size):
            yield b"x" * 1024

        def close(self):
            self.closed = True

    dest = tmp_path / "virtio-win.iso"
    response = FakeResponse()
    cancelled = {"value": False}

    def cancel_check():
        return cancelled["value"]

    def iter_content(chunk_size):
        yield b"x" * 1024
        cancelled["value"] = True
        yield b"y" * 1024

    response.iter_content = iter_content
    monkeypatch.setattr(winunattend, "virtio_win_cache_path", lambda guest: str(dest))
    monkeypatch.setattr(winunattend.requests, "get", lambda *args, **kwargs: response)

    try:
        winunattend.download_virtio_win(object(), meter=FakeMeter(), cancel_check=cancel_check)
        raise AssertionError("download should have been cancelled")
    except winunattend.InstallCancelled:
        pass

    assert response.closed
    assert not dest.exists()
