# Copyright (C) 2026
#
# This work is licensed under the GNU GPLv2 or later.
# See the COPYING file in the top-level directory.

import glob
import os
import subprocess


_FLATPAK_INFO = "/.flatpak-info"
_HOST_PREFIXES = (
    "/usr",
    "/etc",
    "/bin",
    "/sbin",
    "/lib",
    "/lib64",
)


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
        "/usr/lib/virglrenderer",
        "/usr/lib64/virglrenderer",
    ):
        candidate = os.path.join(directory, command)
        mapped = host_fs_path(candidate)
        if os.path.isfile(mapped) and os.access(mapped, os.X_OK):
            return candidate
    return None


def run_host_command(args, **kwargs):
    """
    Run a host command. Inside Flatpak this uses flatpak-spawn --host
    so QEMU property probes execute the host emulator.
    """
    if in_flatpak():
        args = ["flatpak-spawn", "--host"] + list(args)
    return subprocess.check_output(args, **kwargs)
