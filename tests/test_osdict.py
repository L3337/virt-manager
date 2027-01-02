# Copyright (C) 2013 Red Hat, Inc.
#
# This work is licensed under the GNU GPLv2 or later.
# See the COPYING file in the top-level directory.

import pytest

from virtinst import Guest
from virtinst import OSDB
from virtinst import xmlutil
from virtinst.install import urldetect
from virtinst.osdict import canonical_arch
from virtinst.osdict import firmware_package_hint
from virtinst.osdict import guess_arch_from_filename
from virtinst.osdict import map_media_arch_to_guest
from virtinst.osdict import resolve_media_arch

from tests import utils


##################
# Test osdict.py #
##################


def test_list_os():
    OSDB.list_os()


def test_recommended_resources():
    conn = utils.URIs.open_testdefault_cached()
    guest = Guest(conn)
    res = OSDB.lookup_os("generic").get_recommended_resources()
    assert res.get_recommended_ram(guest.os.arch) is None

    res = OSDB.lookup_os("fedora21").get_recommended_resources()
    assert res.get_recommended_ncpus(guest.os.arch) == 2


def test_urldetct_matching_distros():
    # pylint: disable=protected-access
    allstores = urldetect._build_distro_list(OSDB.lookup_os("generic"))

    seen_distro = []
    for store in allstores:
        for distro in store.matching_distros:
            if distro in seen_distro:
                raise xmlutil.DevError(
                    "store=%s has conflicting matching_distro=%s " % (store.PRETTY_NAME, distro)
                )
            seen_distro.append(distro)


def test_tree_url():
    f26 = OSDB.lookup_os("fedora26")
    f29 = OSDB.lookup_os("fedora29")
    winxp = OSDB.lookup_os("winxp")

    # Valid tree URL
    assert "fedoraproject.org" in f26.get_location("x86_64")

    # Most generic tree URL
    assert "Everything" in f29.get_location("x86_64")

    # Specific tree
    assert "Server" in f29.get_location("x86_64", "jeos")
    assert "Workstation" in f29.get_location("x86_64", "desktop")

    # Has tree URLs, but none for arch
    with pytest.raises(RuntimeError, match="ia64"):
        f26.get_location("ia64")

    # Has no tree URLs
    with pytest.raises(RuntimeError, match=".*URL location$"):
        winxp.get_location("x86_64")

    # Trigger an error path for code coverage
    assert OSDB.guess_os_by_tree(utils.TESTDIR) is None


def test_kernel_url():
    def _c(name):
        osobj = OSDB.lookup_os(name)
        if not osobj:
            pytest.skip("osinfo-db doesn't have '%s'" % name)
        return osobj.get_kernel_url_arg()

    assert _c("rhel7-unknown") == "inst.repo"
    assert _c("rhel6-unknown") == "method"
    assert _c("fedora-rawhide") == "inst.repo"
    assert _c("fedora20") == "inst.repo"
    assert _c("generic") is None
    assert _c("win10") is None
    assert _c("sle15") == "install"


def test_related_to():
    # pylint: disable=protected-access
    win10 = OSDB.lookup_os("win10")
    assert win10._is_related_to("winxp") is True
    assert win10._is_related_to("win10") is True
    assert win10._is_related_to("fedora26") is False


def test_canonical_arch_and_filename_hints():
    assert canonical_arch(None) is None
    assert canonical_arch("") is None
    assert canonical_arch("all") is None
    assert canonical_arch("ALL") is None
    assert canonical_arch("amd64") == "x86_64"
    assert canonical_arch("ARM64") == "aarch64"
    assert canonical_arch("i386") == "i686"
    assert canonical_arch("x86_64") == "x86_64"

    assert guess_arch_from_filename("Fedora-Server-dvd-aarch64-42.iso") == "aarch64"
    assert guess_arch_from_filename("/tmp/Win11_English_Arm64.iso") == "aarch64"
    assert guess_arch_from_filename("ubuntu-24.04-desktop-amd64.iso") == "x86_64"
    assert guess_arch_from_filename("debian-12.0.0-ppc64el.iso") is None
    assert guess_arch_from_filename("debian-12.0.0-ppc64le.iso") == "ppc64le"
    assert guess_arch_from_filename("plain.iso") is None
    assert guess_arch_from_filename(None) is None
    assert guess_arch_from_filename("Fedora-Workstation-Live-45-1.4.aarch64.iso") == "aarch64"
    assert guess_arch_from_filename("Fedora-Workstation-Disk-45-1.4.aarch64.raw.xz") == "aarch64"
    assert resolve_media_arch("Fedora-Workstation-Live-45-1.4.aarch64.iso", "x86_64") == ("aarch64")
    assert resolve_media_arch("plain.iso", "x86_64") == "x86_64"
    assert resolve_media_arch("plain.iso", None) is None


def test_map_media_arch_to_guest():
    available = ["x86_64", "aarch64", "ppc64"]
    assert map_media_arch_to_guest("all", "x86_64", available) is None
    assert map_media_arch_to_guest(None, "x86_64", available) is None
    assert map_media_arch_to_guest("i686", "x86_64", available) == "x86_64"
    assert map_media_arch_to_guest("i386", "x86_64", available) == "x86_64"
    assert map_media_arch_to_guest("aarch64", "x86_64", available) == "aarch64"
    assert map_media_arch_to_guest("arm64", "x86_64", available) == "aarch64"
    assert map_media_arch_to_guest("s390x", "x86_64", available) is None
    assert map_media_arch_to_guest("aarch64", "aarch64", ["aarch64"]) == "aarch64"
    assert map_media_arch_to_guest("x86_64", "aarch64", ["aarch64"]) is None


def test_detect_media_arch_unknown_and_filename_fallback():
    assert OSDB.detect_media_arch("/no/such/media.iso") is None
    assert OSDB.detect_media_arch("/tmp/Fedora-Server-dvd-aarch64-42.iso") == "aarch64"
    assert OSDB.detect_media_arch("/tmp/Fedora-Workstation-Live-45-1.4.aarch64.iso") == "aarch64"
    assert OSDB.guess_os_by_iso("/no/such/media.iso") is None
    assert firmware_package_hint("aarch64") == "edk2-aarch64"
    assert firmware_package_hint("x86_64") == "edk2-ovmf"


def test_drivers():
    win7 = OSDB.lookup_os("win7")
    generic = OSDB.lookup_os("generic")
    assert generic.supports_unattended_drivers("x86_64") is False
    assert win7.supports_unattended_drivers("x86_64") is True
    assert win7.supports_unattended_drivers("fakearch") is False
    assert win7.get_pre_installable_drivers_location("x86_64")
