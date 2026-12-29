# Copyright (C) 2026
#
# This work is licensed under the GNU GPLv2 or later.
# See the COPYING file in the top-level directory.

import os
import shutil

from virtinst import log

from .lib import flatpak


DRIVER_VIRGL = "virgl"
DRIVER_VENUS = "venus"
DRIVER_DRM = "drm"

STATUS_AVAILABLE = "available"
STATUS_EXPERIMENTAL = "experimental"
STATUS_UNAVAILABLE = "unavailable"
STATUS_UNKNOWN = "unknown"

DEFAULT_HOSTMEM_MIB = 256
DEFAULT_VENUS_HOSTMEM_MIB = 4096

_DRM_NATIVE_DRIVERS = {
    "amdgpu",
    "i915",
    "xe",
    "msm",
    "asahi",
    "panfrost",
    "panthor",
}

_OVERRIDE_PROPS = ("hostmem", "venus", "drm_native_context")

_RENDER_SERVER_PATHS = (
    "/usr/libexec/virgl_render_server",
    "/usr/lib/virglrenderer/virgl_render_server",
    "/usr/lib64/virglrenderer/virgl_render_server",
)


def _libvirt_version(conn):
    try:
        return conn.get_backend().daemon_version() or 0
    except Exception:  # pragma: no cover
        log.debug("Could not read libvirt version", exc_info=True)
        return 0


def supports_qemu_override(conn):
    return _libvirt_version(conn) >= 8002000 or conn.is_test()


def supports_video_blob(conn):
    return _libvirt_version(conn) >= 9002000 or conn.is_test()


def video_alias(video):
    if video.alias and video.alias.name:
        return video.alias.name
    return None


def _used_aliases(guest):
    used = set()
    for dev in guest.devices.get_all():
        name = getattr(getattr(dev, "alias", None), "name", None)
        if name:
            used.add(name)
    return used


def ensure_user_alias(guest, video):
    current = video_alias(video)
    if current and current.startswith("ua-"):
        return current

    used = _used_aliases(guest)
    for idx in range(0, 128):
        name = "ua-video%d" % idx
        if name not in used:
            video.alias.name = name
            return name
    raise RuntimeError(_("Could not allocate a user alias for the video device."))


def _override_value(guest, alias, name):
    if not alias:
        return None
    prop = guest.xmlns_qemu_override.get_property(alias, name)
    if not prop:
        return None
    return prop.value


def _bool_override(guest, alias, name):
    val = _override_value(guest, alias, name)
    if val is None:
        return False
    return str(val).lower() in ["true", "yes", "on", "1"]


def video_gfx_driver(guest, video):
    alias = video_alias(video)
    if _bool_override(guest, alias, "venus"):
        return DRIVER_VENUS
    if _bool_override(guest, alias, "drm_native_context"):
        return DRIVER_DRM
    return DRIVER_VIRGL


def video_hostmem_mib(guest, video):
    alias = video_alias(video)
    val = _override_value(guest, alias, "hostmem")
    if not val:
        return None
    try:
        return int(val) // (1024 * 1024)
    except Exception:
        return None


def guest_uses_experimental_3d(guest):
    for video in guest.devices.video:
        if video.model != "virtio" or not video.accel3d:
            continue
        driver = video_gfx_driver(guest, video)
        if driver in [DRIVER_VENUS, DRIVER_DRM]:
            return driver
    return None


def console_spice_graphics(guest):
    for gfx in guest.devices.graphics:
        if gfx.type == "spice":
            return gfx
    return None


def _set_override_bool(guest, alias, name, enabled):
    if enabled:
        guest.xmlns_qemu_override.set_property(alias, name, "bool", "true")
    else:
        guest.xmlns_qemu_override.set_property(alias, name, "bool", None)


def _set_override_hostmem(guest, alias, hostmem_mib):
    if hostmem_mib:
        guest.xmlns_qemu_override.set_property(
            alias, "hostmem", "unsigned", int(hostmem_mib) * 1024 * 1024
        )
    else:
        guest.xmlns_qemu_override.set_property(alias, "hostmem", "unsigned", None)


def _clear_video_override(guest, video):
    alias = video_alias(video)
    if not alias:
        return
    for name in _OVERRIDE_PROPS:
        guest.xmlns_qemu_override.set_property(alias, name, "bool", None)
    if alias.startswith("ua-video"):
        still_used = False
        for other in guest.devices.video:
            if other is video:
                continue
            if video_alias(other) == alias:
                still_used = True
        if not still_used and not guest.xmlns_qemu_override.get_device(alias):
            video.alias.name = None


def apply_video_3d(
    guest,
    video,
    accel3d=None,
    blob=None,
    gfxdriver=None,
    hostmem_mib=None,
    rendernode=None,
    sync_graphics=False,
):
    if accel3d is not None:
        video.accel3d = bool(accel3d)

    driver = gfxdriver or video_gfx_driver(guest, video)
    want_3d = bool(video.accel3d)

    if blob is None:
        blob = video.blob
    if driver in [DRIVER_VENUS, DRIVER_DRM]:
        blob = True
    if not want_3d:
        blob = False
        driver = DRIVER_VIRGL

    if blob:
        video.blob = True
    else:
        video.blob = None

    needs_override = bool(want_3d and (blob or driver in [DRIVER_VENUS, DRIVER_DRM]))
    if needs_override:
        alias = ensure_user_alias(guest, video)
        if hostmem_mib is None:
            hostmem_mib = video_hostmem_mib(guest, video)
        if not hostmem_mib:
            if driver in [DRIVER_VENUS, DRIVER_DRM]:
                hostmem_mib = DEFAULT_VENUS_HOSTMEM_MIB
            elif blob:
                hostmem_mib = DEFAULT_HOSTMEM_MIB
        _set_override_hostmem(guest, alias, hostmem_mib if blob or driver != DRIVER_VIRGL else None)
        _set_override_bool(guest, alias, "venus", driver == DRIVER_VENUS)
        _set_override_bool(guest, alias, "drm_native_context", driver == DRIVER_DRM)
    else:
        _clear_video_override(guest, video)

    if not sync_graphics:
        return

    spice = console_spice_graphics(guest)
    if want_3d:
        if not guest.cpu.cells:
            guest.memoryBacking.source_type = "memfd"
            guest.memoryBacking.access_mode = "shared"
        if spice:
            spice.gl = True
            listen = spice.get_first_listen_type()
            if listen not in ["none", "socket"]:
                spice.listen = "none"
            if rendernode is not None:
                spice.rendernode = rendernode or None
    else:
        remaining_3d = any(v.model == "virtio" and v.accel3d for v in guest.devices.video)
        if spice and not remaining_3d:
            spice.gl = False
            spice.rendernode = None


def apply_fallback(guest, mode):
    """
    mode: 'virgl' or 'disable'
    """
    for video in guest.devices.video:
        if video.model != "virtio":
            continue
        if mode == "disable":
            apply_video_3d(
                guest,
                video,
                accel3d=False,
                blob=False,
                gfxdriver=DRIVER_VIRGL,
                hostmem_mib=None,
                sync_graphics=True,
            )
        else:
            apply_video_3d(
                guest,
                video,
                accel3d=True,
                blob=video.blob,
                gfxdriver=DRIVER_VIRGL,
                hostmem_mib=video_hostmem_mib(guest, video),
                sync_graphics=True,
            )


def find_render_server():
    found = shutil.which("virgl_render_server")
    if found:
        return found
    found = flatpak.host_which("virgl_render_server")
    if found:
        return found
    for path in _RENDER_SERVER_PATHS:
        mapped = flatpak.host_fs_path(path)
        if os.path.isfile(mapped) and os.access(mapped, os.X_OK):
            return path
    return None


def qemu_conf_path(conn):
    try:
        uri_path = conn.get_backend().get_uri_path()
    except Exception:
        uri_path = None
    if uri_path == "/session":
        config_home = os.environ.get("XDG_CONFIG_HOME") or os.path.expanduser("~/.config")
        return os.path.join(config_home, "libvirt", "qemu.conf")
    return "/etc/libvirt/qemu.conf"


def _parse_qemu_conf_flag(text, key, default):
    value = default
    for raw in text.splitlines():
        line = raw.split("#", 1)[0].strip()
        if not line or "=" not in line:
            continue
        name, raw_val = line.split("=", 1)
        if name.strip() != key:
            continue
        val = raw_val.strip().strip("\"'").lower()
        if val in ["0", "false", "no", "off"]:
            value = False
        elif val in ["1", "true", "yes", "on"]:
            value = True
    return value


def read_seccomp_sandbox(conn):
    """
    Return True if the QEMU seccomp sandbox is enabled, False if disabled,
    or None if the setting cannot be confirmed.
    """
    if conn.is_remote() or conn.is_test():
        return None

    conf = qemu_conf_path(conn)
    try:
        with open(flatpak.host_fs_path(conf), "r") as handle:
            text = handle.read()
    except FileNotFoundError:
        return True
    except Exception:
        log.debug("Could not read %s", conf, exc_info=True)
        return None
    return _parse_qemu_conf_flag(text, "seccomp_sandbox", True)


def venus_host_problem(vm, caps=None):
    caps = caps or probe_graphics(vm)
    problems = []
    if caps.get("render_server") is False:
        problems.append(
            _("virgl_render_server was not found on this host. Venus needs that helper.")
        )
    if caps.get("seccomp_sandbox") is True:
        problems.append(
            _(
                "The libvirt QEMU sandbox is enabled, so QEMU cannot start "
                "virgl_render_server. The guest may show early boot and then "
                "a black screen."
            )
        )
        problems.append(venus_sandbox_instructions(vm.conn))
    return "\n\n".join(problems)


def venus_sandbox_instructions(conn):
    conf = qemu_conf_path(conn)
    return _(
        "To allow Venus, set seccomp_sandbox = 0 in %(conf)s and restart "
        "virtqemud. This weakens confinement for every VM on that "
        "connection. virt-manager will not edit qemu.conf."
    ) % {"conf": conf}


def _status_line(label, status, detail):
    names = {
        STATUS_AVAILABLE: _("Available"),
        STATUS_EXPERIMENTAL: _("Experimental"),
        STATUS_UNAVAILABLE: _("Unavailable"),
        STATUS_UNKNOWN: _("Unknown"),
    }
    return "%s: %s. %s" % (label, names.get(status, status), detail)


def _kernel_version():
    try:
        rel = os.uname().release
        major = int(rel.split(".")[0])
        minor = int(rel.split(".")[1].split("-")[0])
        return (major, minor, rel)
    except Exception:
        return None


def _drm_driver_for_node(rendernode):
    if not rendernode:
        return None
    node = os.path.basename(os.path.realpath(rendernode))
    path = "/sys/class/drm/%s/device/driver" % node
    try:
        return os.path.basename(os.path.realpath(path))
    except Exception:
        return None


def _drm_path_aliases(path):
    aliases = set()
    if not path:
        return aliases
    aliases.add(path)
    aliases.add(os.path.basename(path))
    try:
        if os.path.exists(path):
            real = os.path.realpath(path)
            aliases.add(real)
            aliases.add(os.path.basename(real))
    except Exception:
        pass
    return aliases


def drm_render_nodes(conn):
    """
    Return host DRM render nodes as (combo key, pretty name, alias paths).
    """
    rows = []
    try:
        nodedevs = conn.filter_nodedevs("drm")
    except Exception:
        log.debug("Could not list DRM render nodes", exc_info=True)
        return rows

    for nodedev in nodedevs:
        try:
            drm = nodedev.xmlobj
            if not drm.is_drm_render():
                continue
            devnode = drm.get_devnode()
            if not devnode or not devnode.path:
                continue
            aliases = set()
            for node in drm.devnodes:
                aliases.update(_drm_path_aliases(node.path))
            aliases.update(_drm_path_aliases(devnode.path))
            rows.append((devnode.path, nodedev.pretty_name(), aliases))
        except Exception:
            log.debug("Could not read DRM render node", exc_info=True)
    return rows


def match_drm_render_path(conn, rendernode):
    """
    Map a stored rendernode path onto the combo key for the same GPU.
    libvirt XML often stores /dev/dri/renderD128 while the combo key is
    the matching /dev/dri/by-path name.
    """
    if not rendernode:
        return None
    wanted = _drm_path_aliases(rendernode)
    for key, _pretty, aliases in drm_render_nodes(conn):
        if wanted & aliases:
            return key
    return None


def _emulator_available(emulator):
    if not emulator:
        return False
    if flatpak.in_flatpak():
        return flatpak.host_exists(emulator)
    return os.path.exists(emulator)


def _libvirt_qemu_graphics(vm):
    """
    Infer virtio-gpu features from libvirt and host files.

    Domain capabilities report virtio video support. Blob and QEMU
    overrides come from the libvirt version. That avoids running the
    host emulator through flatpak-spawn.
    """
    emulator = vm.xmlobj.emulator
    if not _emulator_available(emulator):
        return None

    result = {
        "virgl": STATUS_UNKNOWN,
        "venus": STATUS_UNKNOWN,
        "drm": STATUS_UNKNOWN,
        "blob": STATUS_UNKNOWN,
    }
    try:
        domcaps = vm.xmlobj.lookup_domcaps()
        if domcaps.supports_video_virtio():
            result["virgl"] = STATUS_AVAILABLE
    except Exception:
        log.debug("Could not read domain capabilities for graphics probe", exc_info=True)

    if supports_video_blob(vm.conn):
        result["blob"] = STATUS_AVAILABLE
        if result["virgl"] == STATUS_UNKNOWN:
            result["virgl"] = STATUS_AVAILABLE
    elif _libvirt_version(vm.conn):
        result["blob"] = STATUS_UNAVAILABLE

    if supports_qemu_override(vm.conn):
        result["venus"] = STATUS_EXPERIMENTAL
        result["drm"] = STATUS_EXPERIMENTAL
    elif _libvirt_version(vm.conn):
        result["venus"] = STATUS_UNAVAILABLE
        result["drm"] = STATUS_UNAVAILABLE
    return result


def probe_graphics(vm, rendernode=None):
    conn = vm.conn
    guest = vm.xmlobj
    remote = conn.is_remote()
    local = not remote

    result = {
        "virgl": STATUS_UNKNOWN,
        "venus": STATUS_UNKNOWN,
        "drm": STATUS_UNKNOWN,
        "blob": STATUS_UNKNOWN,
        "override": STATUS_UNKNOWN,
        "lines": [],
        "warnings": [],
        "render_server": None,
        "seccomp_sandbox": None,
        "qemu_conf": None,
    }

    if supports_video_blob(conn):
        result["blob"] = STATUS_AVAILABLE
    elif _libvirt_version(conn):
        result["blob"] = STATUS_UNAVAILABLE

    if supports_qemu_override(conn):
        result["override"] = STATUS_AVAILABLE
    elif _libvirt_version(conn):
        result["override"] = STATUS_UNAVAILABLE

    qemu_caps = None
    if local and not conn.is_test():
        qemu_caps = _libvirt_qemu_graphics(vm)

    if qemu_caps:
        result["virgl"] = qemu_caps["virgl"]
        result["venus"] = qemu_caps["venus"]
        result["drm"] = qemu_caps["drm"]
        if qemu_caps["blob"] != STATUS_UNKNOWN:
            result["blob"] = qemu_caps["blob"]
    elif local and conn.is_test():
        result["virgl"] = STATUS_UNKNOWN
        result["venus"] = STATUS_UNKNOWN
        result["drm"] = STATUS_UNKNOWN

    if result["override"] == STATUS_UNAVAILABLE:
        result["venus"] = STATUS_UNAVAILABLE
        result["drm"] = STATUS_UNAVAILABLE

    kernel = _kernel_version() if local else None
    gpu_driver = _drm_driver_for_node(rendernode) if local else None
    if local and not rendernode:
        try:
            for nodedev in conn.filter_nodedevs("drm"):
                drm = nodedev.xmlobj
                if drm.is_drm_render():
                    gpu_driver = _drm_driver_for_node(drm.get_devnode().path)
                    if gpu_driver:
                        break
        except Exception:
            log.debug("Could not inspect DRM render nodes", exc_info=True)

    if result["drm"] != STATUS_UNAVAILABLE and gpu_driver:
        if gpu_driver not in _DRM_NATIVE_DRIVERS:
            result["drm"] = STATUS_UNAVAILABLE

    render_server = None
    udmabuf = None
    if local:
        render_server = bool(find_render_server())
        udmabuf = os.path.exists("/dev/udmabuf")
        result["render_server"] = render_server
        result["qemu_conf"] = qemu_conf_path(conn)
        result["seccomp_sandbox"] = read_seccomp_sandbox(conn)

    guest_family = None
    try:
        guest_family = guest.osinfo.family
    except Exception:
        guest_family = None

    lines = []
    if kernel:
        lines.append(_("Host kernel %s") % kernel[2])
    elif remote:
        lines.append(_("Remote host: kernel and GPU details are unknown"))
    else:
        lines.append(_("Host kernel version is unknown"))

    if gpu_driver:
        lines.append(_("Host GPU driver: %s") % gpu_driver)
    elif remote:
        lines.append(_("Host GPU driver: unknown on remote connections"))
    else:
        lines.append(_("Host GPU driver: unknown"))

    if qemu_caps:
        lines.append(_("QEMU virtio-gpu support was read from libvirt"))
    elif remote:
        lines.append(_("QEMU device properties: unknown on remote connections"))
    else:
        lines.append(_("QEMU device properties: unknown"))

    if render_server is True:
        lines.append(_("virgl_render_server is installed"))
    elif render_server is False:
        lines.append(_("virgl_render_server was not found on this host"))
    elif remote:
        lines.append(_("virgl_render_server: unknown on remote connections"))

    sandbox = result.get("seccomp_sandbox")
    if sandbox is True:
        lines.append(_("libvirt QEMU sandbox is enabled"))
    elif sandbox is False:
        lines.append(_("libvirt QEMU sandbox is disabled"))
    elif remote:
        lines.append(_("libvirt QEMU sandbox: unknown on remote connections"))
    else:
        lines.append(_("libvirt QEMU sandbox setting could not be confirmed"))

    if udmabuf is True:
        lines.append(_("/dev/udmabuf is present"))
    elif udmabuf is False:
        lines.append(_("/dev/udmabuf is missing"))

    if guest_family:
        lines.append(_("Guest OS family: %s") % guest_family)
    else:
        lines.append(_("Guest OS family: unknown"))
    lines.append(
        _("Guest Mesa and kernel versions stay unknown until the guest agent reports them")
    )

    lines.append(_status_line(_("VirGL"), result["virgl"], _("Stable OpenGL path")))
    lines.append(
        _status_line(
            _("Venus"),
            result["venus"],
            _("Vulkan path; needs blob, host memory, and often virgl_render_server"),
        )
    )
    lines.append(
        _status_line(
            _("DRM native context"),
            result["drm"],
            _("Driver-specific path for AMD, Intel, Freedreno, Asahi, and Panfrost"),
        )
    )

    warnings = []
    if result["override"] == STATUS_AVAILABLE:
        warnings.append(
            _(
                "Venus, DRM native context, and the host memory window use "
                "libvirt qemu:override. That marks the VM as tainted."
            )
        )
    warnings.append(
        _("If this VM fails to start, virt-manager will offer VirGL or 2D as a fallback.")
    )

    result["lines"] = lines
    result["warnings"] = warnings
    return result
