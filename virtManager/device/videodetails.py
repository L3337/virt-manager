# Copyright (C) 2026
#
# This work is licensed under the GNU GPLv2 or later.
# See the COPYING file in the top-level directory.

from gi.repository import Gtk

from ..lib import uiutil
from ..baseclass import vmmGObjectUI
from .. import gfxdriver


_EDIT_VIDEO_ENUM = range(1, 7)
(
    _EDIT_VIDEO_MODEL,
    _EDIT_VIDEO_3D,
    _EDIT_VIDEO_DRIVER,
    _EDIT_VIDEO_GPU,
    _EDIT_VIDEO_BLOB,
    _EDIT_VIDEO_HOSTMEM,
) = _EDIT_VIDEO_ENUM


class vmmVideoDetails(vmmGObjectUI):
    __gsignals__ = {"changed": (vmmGObjectUI.RUN_FIRST, None, [])}

    def __init__(self, vm, builder, topwin):
        vmmGObjectUI.__init__(self, "videodetails.ui", None, builder=builder, topwin=topwin)

        self.vm = vm
        self.conn = vm.conn
        self._active_edits = []
        self._caps = None
        self._syncing = False

        def _e(edittype):
            def signal_cb(*args):
                self._change_cb(edittype)

            return signal_cb

        self.builder.connect_signals(
            {
                "on_video_model_combo_changed": _e(_EDIT_VIDEO_MODEL),
                "on_video_3d_toggled": _e(_EDIT_VIDEO_3D),
                "on_video_driver_changed": _e(_EDIT_VIDEO_DRIVER),
                "on_video_gpu_changed": _e(_EDIT_VIDEO_GPU),
                "on_video_blob_toggled": _e(_EDIT_VIDEO_BLOB),
                "on_video_hostmem_changed": _e(_EDIT_VIDEO_HOSTMEM),
            }
        )

        self._init_ui()
        self.widget("video-advanced-expander").connect(
            "notify::expanded", self._advanced_expanded_cb
        )
        self.top_box = self.widget("vmm-video-details")

    def _cleanup(self):
        self.vm = None
        self.conn = None
        self._caps = None

    def _init_ui(self):
        from ..addhardware import vmmAddHardware

        vmmAddHardware.build_video_combo(self.vm, self.widget("video-model"))
        uiutil.build_simple_combo(
            self.widget("video-driver"),
            [
                [gfxdriver.DRIVER_VIRGL, _("VirGL (OpenGL)")],
                [gfxdriver.DRIVER_VENUS, _("Venus (Vulkan, experimental)")],
                [gfxdriver.DRIVER_DRM, _("DRM native context (experimental)")],
            ],
            sort=False,
        )

        combo = self.widget("video-gpu")
        model = Gtk.ListStore(str, str)
        combo.set_model(model)
        uiutil.init_combo_text_column(combo, 1)
        model.append([None, _("Auto")])
        for rendernode, pretty, _aliases in gfxdriver.drm_render_nodes(self.conn):
            model.append([rendernode, pretty])

        self._reserve_label_column()

    def _reserve_label_column(self):
        # Hidden labels report no width, so measure them while visible and
        # keep the Model column wide enough that unfolding Advanced does
        # not shift the controls above it.
        width = 0
        labels = []
        for name in [
            "video-model-label",
            "video-3d-label",
            "video-driver-label",
            "video-gpu-label",
            "video-blob-label",
            "video-hostmem-label",
        ]:
            label = self.widget(name)
            labels.append(label)
            visible = label.get_visible()
            label.set_visible(True)
            width = max(width, label.get_preferred_width()[1])
            label.set_visible(visible)

        for label in labels:
            label.set_size_request(width, -1)

    def _current_driver(self):
        return uiutil.get_list_selection(self.widget("video-driver")) or gfxdriver.DRIVER_VIRGL

    def _refresh_caps(self):
        rendernode = uiutil.get_list_selection(self.widget("video-gpu"))
        cache_key = rendernode or ""
        if not self._caps or self._caps.get("_key") != cache_key:
            self._caps = gfxdriver.probe_graphics(self.vm, rendernode=rendernode)
            self._caps["_key"] = cache_key

        blob_ok = self._caps.get("blob") != gfxdriver.STATUS_UNAVAILABLE
        self.widget("video-blob").set_sensitive(blob_ok)
        override_ok = self._caps.get("override") != gfxdriver.STATUS_UNAVAILABLE
        self.widget("video-hostmem").set_sensitive(override_ok)

        self.widget("video-caps-label").set_text("\n".join(self._caps.get("lines") or []))
        self.widget("video-warn-label").set_text(self._warning_text())

    def _driver_help(self, driver):
        if driver == gfxdriver.DRIVER_VENUS:
            return _(
                "Venus is experimental Vulkan acceleration. The guest needs "
                "Mesa Venus support. Confirm it with vulkaninfo --summary "
                "showing driverName = venus, or with vkcube selecting "
                "Virtio-GPU Venus. glxinfo showing virgl is expected and "
                "does not prove Venus is in use. Venus needs "
                "virgl_render_server. Libvirt's default QEMU sandbox blocks "
                "that helper, which can leave the guest showing firmware or "
                "early boot and then a black screen."
            )
        if driver == gfxdriver.DRIVER_DRM:
            return _(
                "DRM native context is experimental and specific to the "
                "host GPU vendor. The host virglrenderer and guest Mesa "
                "builds must both support that GPU. A missing piece can "
                "look like early boot followed by a black screen. Stock "
                "Fedora 45 x86_64 does not include the AMD path."
            )
        return _(
            "VirGL shares the host GPU for OpenGL. Confirm it in the guest "
            "with glxinfo showing virgl. If 3D is unstable, turn 3D off."
        )

    def _set_driver_tooltip(self, driver):
        text = self._driver_help(driver)
        for name in ["video-driver-label", "video-driver", "video-driver-text"]:
            self.widget(name).set_tooltip_text(text)

    def _advanced_expanded_cb(self, expander, param):
        if self._syncing:
            return
        self._sync_advanced_visible()

    def _sync_advanced_visible(self):
        model = uiutil.get_list_selection(self.widget("video-model"))
        show_opts = model == "virtio" and self.widget("video-3d").get_active()
        expanded = show_opts and self.widget("video-advanced-expander").get_expanded()
        for name in [
            "video-driver",
            "video-gpu",
            "video-blob",
            "video-restart-label",
            "video-caps-label",
            "video-warn-label",
            "video-recover-help",
        ]:
            uiutil.set_grid_row_visible(self.widget(name), expanded)

        show_hostmem = expanded and self.widget("video-blob").get_active()
        uiutil.set_grid_row_visible(self.widget("video-hostmem-box"), show_hostmem)

        has_spice = bool(gfxdriver.console_spice_graphics(self.vm.xmlobj))
        self.widget("video-spice-warn").set_visible(expanded and not has_spice)

    def _sync_windows_note(self):
        windows = False
        try:
            osinfo = self.vm.xmlobj.osinfo
            windows = bool(osinfo and osinfo.is_windows())
        except Exception:
            windows = False
        self.widget("video-windows-note").set_visible(windows)

    def _warning_text(self):
        warnings = list(self._caps.get("warnings") or [])
        driver = self._current_driver()
        if driver == gfxdriver.DRIVER_VENUS:
            problem = gfxdriver.venus_host_problem(self.vm, self._caps)
            if problem:
                warnings.insert(0, problem)
            elif self._caps.get("seccomp_sandbox") is None:
                warnings.insert(
                    0,
                    _(
                        "The libvirt QEMU sandbox setting could not be "
                        "confirmed. Venus needs that sandbox disabled, or "
                        "a later QEMU that can start virgl_render_server "
                        "without spawning it."
                    ),
                )
            elif self._caps.get("render_server") is None:
                warnings.insert(
                    0,
                    _(
                        "virt-manager could not confirm that "
                        "virgl_render_server is installed on this host."
                    ),
                )
        if driver == gfxdriver.DRIVER_DRM and self._caps.get("drm") in [
            gfxdriver.STATUS_UNAVAILABLE,
            gfxdriver.STATUS_UNKNOWN,
        ]:
            warnings.insert(
                0,
                _(
                    "DRM native context support could not be confirmed for "
                    "this host. If the guest display goes black, switch "
                    "back to VirGL."
                ),
            )
        return "\n\n".join(warnings)

    def _advanced_should_expand(self):
        return self._current_driver() in [
            gfxdriver.DRIVER_VENUS,
            gfxdriver.DRIVER_DRM,
        ]

    def _sync_ui(self):
        if self._syncing:
            return
        self._syncing = True
        try:
            self._sync_ui_contents()
        finally:
            self._syncing = False

    def _sync_ui_contents(self):
        model = uiutil.get_list_selection(self.widget("video-model"))
        is_virtio = model == "virtio"
        accel3d = self.widget("video-3d").get_active()
        show_3d = is_virtio
        show_opts = is_virtio and accel3d

        uiutil.set_grid_row_visible(self.widget("video-3d"), show_3d)
        uiutil.set_grid_row_visible(self.widget("video-advanced-expander"), show_opts)

        if show_opts:
            self._refresh_caps()

        driver = self._current_driver()
        if driver in [gfxdriver.DRIVER_VENUS, gfxdriver.DRIVER_DRM]:
            self.widget("video-blob").set_active(True)
            self.widget("video-blob").set_sensitive(False)
            if self.widget("video-hostmem").get_value() <= gfxdriver.DEFAULT_HOSTMEM_MIB:
                self.widget("video-hostmem").set_value(gfxdriver.DEFAULT_VENUS_HOSTMEM_MIB)
        elif show_opts and self._caps:
            self.widget("video-blob").set_sensitive(
                self._caps.get("blob") != gfxdriver.STATUS_UNAVAILABLE
            )

        self._set_driver_tooltip(driver)
        self._sync_advanced_visible()
        self._sync_windows_note()

    def reset_state(self):
        self.widget("video-model").set_active(0)
        self.widget("video-3d").set_active(False)
        self.widget("video-3d").set_inconsistent(False)
        uiutil.set_list_selection(self.widget("video-driver"), gfxdriver.DRIVER_VIRGL)
        uiutil.set_list_selection(self.widget("video-gpu"), None)
        self.widget("video-blob").set_active(False)
        self.widget("video-hostmem").set_value(gfxdriver.DEFAULT_HOSTMEM_MIB)
        self.widget("video-advanced-expander").set_expanded(False)
        self._sync_ui()
        self._active_edits = []

    def set_dev(self, vid):
        self.reset_state()
        uiutil.set_list_selection(self.widget("video-model"), vid.model)

        if vid.accel3d is None:
            self.widget("video-3d").set_inconsistent(True)
        else:
            self.widget("video-3d").set_active(bool(vid.accel3d))

        guest = self.vm.xmlobj
        uiutil.set_list_selection(
            self.widget("video-driver"), gfxdriver.video_gfx_driver(guest, vid)
        )
        spice = gfxdriver.console_spice_graphics(guest)
        if spice and spice.rendernode:
            rendernode = (
                gfxdriver.match_drm_render_path(self.conn, spice.rendernode) or spice.rendernode
            )
            uiutil.set_list_selection(self.widget("video-gpu"), rendernode)
        self.widget("video-blob").set_active(bool(vid.blob))
        hostmem = gfxdriver.video_hostmem_mib(guest, vid)
        if hostmem:
            self.widget("video-hostmem").set_value(hostmem)
        elif gfxdriver.video_gfx_driver(guest, vid) in [
            gfxdriver.DRIVER_VENUS,
            gfxdriver.DRIVER_DRM,
        ]:
            self.widget("video-hostmem").set_value(gfxdriver.DEFAULT_VENUS_HOSTMEM_MIB)

        self._sync_ui()
        self.widget("video-advanced-expander").set_expanded(
            bool(vid.accel3d) and self._advanced_should_expand()
        )
        self._sync_advanced_visible()
        self._active_edits = []

    def get_values(self):
        ret = {}
        if _EDIT_VIDEO_MODEL in self._active_edits:
            model = uiutil.get_list_selection(self.widget("video-model"))
            if model:
                ret["model"] = model

        accel3d = self.widget("video-3d").get_active()
        driver = self._current_driver()
        blob = self.widget("video-blob").get_active()
        hostmem = uiutil.spin_get_helper(self.widget("video-hostmem"))
        rendernode = uiutil.get_list_selection(self.widget("video-gpu"))

        opts_edited = any(
            edit in self._active_edits
            for edit in [
                _EDIT_VIDEO_3D,
                _EDIT_VIDEO_DRIVER,
                _EDIT_VIDEO_GPU,
                _EDIT_VIDEO_BLOB,
                _EDIT_VIDEO_HOSTMEM,
            ]
        )
        if opts_edited:
            ret["accel3d"] = accel3d
            ret["blob"] = blob
            ret["gfxdriver"] = driver
            ret["hostmem_mib"] = hostmem
            ret["rendernode"] = rendernode
            ret["sync_3d"] = True
        return ret

    def confirm_apply(self):
        if not self.widget("video-3d").get_active():
            return True
        if self._current_driver() != gfxdriver.DRIVER_VENUS:
            return True

        self._refresh_caps()
        problem = gfxdriver.venus_host_problem(self.vm, self._caps)
        if not problem:
            return True
        return self.err.yes_no(
            _("Venus is likely to fail on this host."),
            problem + "\n\n" + _("Apply Venus anyway?"),
        )

    def _change_cb(self, edittype):
        if self._syncing:
            return
        if edittype == _EDIT_VIDEO_3D:
            self.widget("video-3d").set_inconsistent(False)
        self._sync_ui()
        if edittype not in self._active_edits:
            self._active_edits.append(edittype)
        self.emit("changed")
