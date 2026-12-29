# Copyright (C) 2026
#
# This work is licensed under the GNU GPLv2 or later.
# See the COPYING file in the top-level directory.

import glob
import os
import re


_FLATPAK_INFO = "/.flatpak-info"
_HOST_PREFIXES = (
    "/usr",
    "/etc",
    "/bin",
    "/sbin",
    "/lib",
    "/lib64",
)
_DOC_PORTAL_RE = re.compile(r"^/run/user/\d+/doc/([^/]+)(?:/.*)?$")
_LIBVIRT_SYSTEM_SOCKETS = (
    "/run/libvirt/libvirt-sock",
    "/run/libvirt/virtqemud-sock",
)

FLATPAK_GUIDE_URL = "https://github.com/L3337/virt-manager/blob/main/docs/flatpak.md"


def in_flatpak():
    return os.path.exists(_FLATPAK_INFO)


def host_fs_path(path):
    """
    Map a host absolute path into the Flatpak sandbox view.

    Flatpak mounts host-os and host-etc under /run/host, so probes that
    look at /usr or /etc need this rewrite inside the sandbox.
    """
    if not path or not in_flatpak():
        return path
    for prefix in _HOST_PREFIXES:
        if path == prefix or path.startswith(prefix + "/"):
            return "/run/host" + path
    return path


def host_exists(path):
    return os.path.exists(host_fs_path(path))


def host_glob(pattern):
    return glob.glob(host_fs_path(pattern))


def host_which(command):
    if not in_flatpak():
        return None
    for directory in (
        "/usr/bin",
        "/usr/libexec",
        "/usr/lib/qemu",
        "/usr/lib/virtiofsd",
        "/usr/lib/virglrenderer",
        "/usr/lib64/virglrenderer",
    ):
        candidate = os.path.join(directory, command)
        mapped = host_fs_path(candidate)
        if os.path.isfile(mapped) and os.access(mapped, os.X_OK):
            return candidate
    return None


def host_qemu_present():
    """
    Return True if a host QEMU binary is visible.

    Inside Flatpak this looks through the host-os remap.
    """
    return bool(
        host_exists("/usr/bin/qemu")
        or host_exists("/usr/bin/qemu-kvm")
        or host_exists("/usr/bin/kvm")
        or host_exists("/usr/libexec/qemu-kvm")
        or host_glob("/usr/bin/qemu-system-*")
    )


def system_libvirt_socket_present():
    return any(os.path.exists(path) for path in _LIBVIRT_SYSTEM_SOCKETS)


def disable_gtk_portal():
    """
    Prefer real host paths from the file chooser. The Flatpak already has
    home access, and qemu:///system cannot open document-portal paths.
    """
    if in_flatpak():
        os.environ.setdefault("GTK_USE_PORTAL", "0")


def _document_host_path(doc_id):
    try:
        from gi.repository import Gio
        from gi.repository import GLib

        bus = Gio.bus_get_sync(Gio.BusType.SESSION, None)
        result = bus.call_sync(
            "org.freedesktop.portal.Documents",
            "/org/freedesktop/portal/documents",
            "org.freedesktop.portal.Documents",
            "GetHostPaths",
            GLib.Variant("(as)", ([doc_id],)),
            GLib.VariantType("(a{say})"),
            Gio.DBusCallFlags.NONE,
            -1,
            None,
        )
        mapping = result.unpack()[0]
        host = mapping.get(doc_id)
        if isinstance(host, (bytes, bytearray)):
            host = host.decode("utf-8", "replace")
        return host or None
    except Exception:
        return None


def host_visible_path(path):
    """
    Rewrite a document-portal path back to the host path QEMU can open.
    """
    if not path or not in_flatpak():
        return path
    match = _DOC_PORTAL_RE.match(path)
    if not match:
        return path
    host = _document_host_path(match.group(1))
    return host or path
