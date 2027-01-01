# Copyright (C) 2006-2008, 2013, 2014 Red Hat, Inc.
# Copyright (C) 2006 Daniel P. Berrange <berrange@redhat.com>
#
# This work is licensed under the GNU GPLv2 or later.
# See the COPYING file in the top-level directory.

from gi.repository import Gdk
from gi.repository import GLib
from gi.repository import Gtk
from gi.repository import Pango

from virtinst import log

from . import vmmenu
from .baseclass import vmmGObjectUI
from .engine import vmmEngine
from .details.console import vmmConsolePages
from .details.details import vmmDetails
from .details.snapshots import vmmSnapshotPage
from .details.viewers import grab_modifiers_held
from .lib import uiutil
from .lib.activitymonitor import vmmActivityMonitor
from .lib.activitysampler import IDLE_STATE
from .lib.activitywidgets import VMMActivityMeter


# Main tab pages
(DETAILS_PAGE_DETAILS, DETAILS_PAGE_CONSOLE, DETAILS_PAGE_SNAPSHOTS) = range(3)


class _ToolbarHolder(Gtk.Bin):
    """
    Holds the VM toolbar and can report a smaller minimum height than its
    contents. This lets the window shrink below the height of a labeled side
    toolbar, so the labels can be dropped once they no longer fit.
    """

    def __init__(self):
        Gtk.Bin.__init__(self)
        self.set_has_window(False)
        self._min_height = None

    def set_min_height(self, value):
        if value != self._min_height:
            self._min_height = value
            self.queue_resize()

    def _relax(self, minimum, natural):
        if self._min_height is not None and self._min_height < minimum:
            minimum = self._min_height
        return minimum, natural

    def do_get_preferred_height(self):
        child = self.get_child()
        if child is None:
            return 0, 0  # pragma: no cover
        return self._relax(*child.get_preferred_height())

    def do_get_preferred_height_for_width(self, width):
        child = self.get_child()
        if child is None:
            return 0, 0  # pragma: no cover
        return self._relax(*child.get_preferred_height_for_width(width))

    def do_size_allocate(self, allocation):
        self.set_allocation(allocation)
        child = self.get_child()
        if child is None:
            return  # pragma: no cover
        child_alloc = Gdk.Rectangle()
        child_alloc.x = allocation.x
        child_alloc.y = allocation.y
        child_alloc.width = allocation.width
        child_alloc.height = max(allocation.height, child.get_preferred_height()[0])
        child.size_allocate(child_alloc)


class _ToolbarMenuButton(Gtk.MenuButton):
    """
    Toolbar button that owns a popup menu. GtkMenuButton exposes the menu
    items inside the window's accessibility tree, while the popup itself
    is still placed by vmmVMWindow.
    """

    __gtype_name__ = "VMMToolbarMenuButton"

    def do_toggled(self):
        # Keep the button from latching. The clicked handler opens the menu.
        if self.get_active():
            self.set_active(False)


class vmmVMWindow(vmmGObjectUI):
    __gsignals__ = {
        "customize-finished": (vmmGObjectUI.RUN_FIRST, None, [object]),
        "closed": (vmmGObjectUI.RUN_FIRST, None, []),
    }

    @classmethod
    def get_instance(cls, parentobj, vm):
        try:
            # Maintain one dialog per VM
            key = "%s+%s" % (vm.conn.get_uri(), vm.get_uuid())
            if cls._instances is None:
                cls._instances = {}
            if key not in cls._instances:
                cls._instances[key] = vmmVMWindow(vm)
            return cls._instances[key]
        except Exception as e:  # pragma: no cover
            if not parentobj:
                raise
            parentobj.err.show_err(_("Error launching details: %s") % str(e))

    def __init__(self, vm, parent=None):
        vmmGObjectUI.__init__(self, "vmwindow.ui", "vmm-vmwindow")
        self.vm = vm

        self.is_customize_dialog = False
        if parent:
            # Details window is being abused as a 'configure before install'
            # dialog, set things as appropriate
            self.is_customize_dialog = True
            self.topwin.set_type_hint(Gdk.WindowTypeHint.DIALOG)
            self.topwin.set_transient_for(parent)
            self.topwin.set_deletable(False)

            self.widget("toolbar-box").show()
            self.widget("customize-toolbar").show()
            self.widget("details-toolbar").hide()
            self.widget("control-window-menu").hide()
            self.widget("control-fullscreen").hide()
            self.widget("control-fullscreen-pin").hide()
            self.widget("control-minimize").hide()
            self.widget("activity-lights").hide()
            self.widget("details-menubar").hide()
            pages = self.widget("details-pages")
            pages.set_current_page(DETAILS_PAGE_DETAILS)
        else:
            self.conn.connect("vm-removed", self._vm_removed_cb)

        self.ignoreDetails = False

        self._console = vmmConsolePages(self.vm, self.builder, self.topwin)
        self.widget("console-placeholder").add(self._console.top_box)
        self._console.connect("page-changed", self._console_page_changed_cb)
        self._console.connect("leave-fullscreen", self._console_leave_fullscreen_cb)
        self._console.connect("change-title", self._console_change_title_cb)

        self._snapshots = vmmSnapshotPage(self.vm, self.builder, self.topwin)
        self.widget("snapshot-placeholder").add(self._snapshots.top_box)

        self._details = vmmDetails(self.vm, self.builder, self.topwin, self.is_customize_dialog)
        self.widget("details-placeholder").add(self._details.top_box)

        # Set default window size
        w, h = self.vm.get_details_window_size()
        if w <= 0 or h <= 0:
            self._set_initial_window_size()
        else:
            self.topwin.set_default_size(w, h)
        self._window_size = None

        self._shutdownmenu = None
        self._sendkeymenu = None
        self._hamburger_menu = None
        self._syncing_global_menu = False
        self._runpause_action = None
        self._fullscreen_pinned = False
        self._fullscreen_pause_pinned = False
        self._fullscreen_pause_pin_dismissed = False
        self._ignore_pin_toggle = False
        self._fullscreen_hide_id = None
        self._fs_hover_rearm_id = None
        self._fs_hover_ignore_until = 0
        self._fs_overlay_active = False
        self._fs_overlay_mode = None
        self._fs_chrome_revealed = False
        self._fs_hover_armed = True
        self._fs_hover_poll_id = None
        self._fs_hover_hold_id = None
        self._fs_hover_holding = False
        self._capture_release_poll_id = None
        self._capture_release_rearm_id = None
        self._capture_release_armed = True
        self._syncing_fullscreen_state = False
        self._toolbar_label_mode = "all"
        self._fitting_toolbar = False
        self._toolbar_fit_id = None
        self._toolbar_fit_size = None
        self._activity_state = IDLE_STATE
        self._disk_activity = None
        self._net_activity = None
        self._init_toolbar_holder()
        self._init_fullscreen_overlay()
        self._init_activity_lights()
        self.init_menus()

        self.builder.connect_signals(
            {
                "on_close_details_clicked": self.close,
                "on_vmm_details_delete_event": self._window_delete_event,
                "on_vmm_details_configure_event": self.window_resized,
                "on_control_vm_details_toggled": self.details_console_changed,
                "on_control_vm_console_toggled": self.details_console_changed,
                "on_control_snapshots_toggled": self.details_console_changed,
                "on_control_run_clicked": self.control_vm_runpause,
                "on_control_shutdown_clicked": self.control_vm_power_menu,
                "on_control_send_key_clicked": self.control_vm_send_key,
                "on_control_capture_mouse_clicked": self.control_vm_capture_mouse,
                "on_control_fullscreen_toggled": self.control_fullscreen,
                "on_control_fullscreen_pin_toggled": self.control_fullscreen_pin,
                "on_control_minimize_clicked": self.control_minimize,
                "on_details_customize_finish_clicked": self.customize_finish,
                "on_details_cancel_customize_clicked": self._customize_cancel_clicked,
                "on_details_menu_virtual_manager_activate": self._on_menu_virtual_machine_activate_cb,  # noqa: E501
                "on_details_menu_screenshot_activate": self.control_vm_screenshot,
                "on_details_menu_clone_activate": self.control_vm_clone,
                "on_details_menu_migrate_activate": self.control_vm_migrate,
                "on_details_menu_usb_redirection": self.control_vm_usb_redirection,
                "on_details_menu_view_manager_activate": self.view_manager,
                "on_details_pages_switch_page": self._details_page_switch_cb,
                "on_details_menu_view_size_to_vm_activate": self._size_to_vm_cb,
                "on_details_menu_view_reset_viewer_activate": self._reset_viewer_cb,
                "on_details_menu_view_scale_always_toggled": self._scaling_ui_changed_cb,
                "on_details_menu_view_scale_fullscreen_toggled": self._scaling_ui_changed_cb,
                "on_details_menu_view_scale_never_toggled": self._scaling_ui_changed_cb,
                "on_details_menu_view_resizeguest_toggled": self._resizeguest_ui_changed_cb,
                "on_details_menu_global_toolbar_top_toggled": self._global_toolbar_position_cb,
                "on_details_menu_global_toolbar_left_toggled": self._global_toolbar_position_cb,
                "on_details_menu_global_toolbar_right_toggled": self._global_toolbar_position_cb,
                "on_details_menu_global_toolbar_bottom_toggled": self._global_toolbar_position_cb,
                "on_details_menu_global_side_labels_toggled": self._global_side_labels_cb,
                "on_details_menu_global_contrast_toolbar_toggled": (
                    self._global_contrast_toolbar_cb
                ),
                "on_details_menu_global_guest_display_border_toggled": (
                    self._global_guest_display_border_cb
                ),
                "on_details_menu_global_disk_activity_light_toggled": (
                    self._global_disk_activity_light_cb
                ),
                "on_details_menu_global_network_activity_light_toggled": (
                    self._global_network_activity_light_cb
                ),
            }
        )

        # Deliberately keep all this after signal connection
        self.vm.connect("state-changed", self._vm_state_changed_cb)
        self.vm.connect("resources-sampled", self._resources_sampled_cb)

        self._set_toolbar_icon_size("control-capture-mouse", "vm_input_mouse-symbolic")
        self._disable_toolbar_click_focus()
        self._bind_toolbar_hover_release()
        self.topwin.connect("key-press-event", self._window_key_press_cb)
        self.topwin.connect("key-release-event", self._window_key_release_cb)
        self.topwin.connect("window-state-event", self._window_state_event_cb)
        self._sync_console_page_menu_state()
        self._console_refresh_scaling_from_settings()

        self.add_gsettings_handle(
            self.vm.on_console_scaling_changed(self._console_refresh_scaling_from_settings)
        )

        self._console_refresh_resizeguest_from_settings()
        self.add_gsettings_handle(
            self.vm.on_console_resizeguest_changed(self._console_refresh_resizeguest_from_settings)
        )

        for handle in self.config.on_details_layout_changed(self._apply_chrome_layout):
            self.add_gsettings_handle(handle)

        self._refresh_vm_state()
        self.activate_default_page()

    @property
    def conn(self):
        return self.vm.conn

    def _cleanup(self):
        self._console.cleanup()
        self._console = None
        self._snapshots.cleanup()
        self._snapshots = None
        self._details.cleanup()
        self._details = None
        self._shutdownmenu.destroy()
        self._shutdownmenu = None
        if self._hamburger_menu:
            self._hamburger_menu.destroy()
            self._hamburger_menu = None
        if self._toolbar_fit_id is not None:
            GLib.source_remove(self._toolbar_fit_id)
            self._toolbar_fit_id = None
        self._cancel_fullscreen_hide()
        self._cancel_fullscreen_hover_rearm()
        self._cancel_fullscreen_hover_hold()
        self._stop_fullscreen_hover_poll()
        self._cancel_capture_release_poll()
        self._cancel_capture_release_rearm()
        vmmActivityMonitor.get_instance().window_hidden(self)

        if self._window_size:
            self.vm.set_details_window_size(*self._window_size)

        self.conn.disconnect_by_obj(self)
        self.vm = None

    def show(self):
        log.debug("Showing VM details: %s", self.vm)
        vis = self.is_visible()
        if not vis:
            self.topwin.maximize()
        self.topwin.present()
        self._fit_toolbar_labels()
        self._queue_toolbar_fit()
        if vis:
            return
        # Default focus can land on the window menu and draw the same outline
        # used for the active view. Leave the toolbar unfocused on first show.
        GLib.idle_add(self._drop_initial_toolbar_focus)

        vmmEngine.get_instance().increment_window_counter()
        self._refresh_vm_state()
        if not self.is_customize_dialog:
            vmmActivityMonitor.get_instance().window_shown(self)

    def customize_finish(self, src):
        ignore = src
        if self._details.vmwindow_has_unapplied_changes():
            return
        self.emit("customize-finished", self.vm)

    def _set_initial_window_size(self):
        """
        We want the window size for new windows to be 1280x800 viewer
        size, plus whatever it takes to fit the toolbar+menubar, etc.
        To achieve this, we force the display box to the desired size
        with set_size_request, wait for the window to report it has
        been resized, and then unset the hardcoded size request so
        the user can manually resize the window however they want.
        """
        w = 1280
        h = 800
        hid = []

        def win_cb(src, event):
            self.widget("details-pages").set_size_request(-1, -1)
            self.topwin.disconnect(hid[0])

        self.widget("details-pages").set_size_request(w, h)
        hid.append(self.topwin.connect("configure-event", win_cb))

    def _vm_removed_cb(self, _conn, vm):
        if self.vm == vm:
            self.cleanup()

    def _customize_cancel(self):
        log.debug("Asking to cancel customization")

        result = self.err.yes_no(_("This will abort the installation. Are you sure?"))
        if not result:
            log.debug("Customize cancel aborted")
            return

        log.debug("Canceling customization")
        return self._close()

    def _customize_cancel_clicked(self, src):
        ignore = src
        return self._customize_cancel()

    def _window_delete_event(self, ignore1=None, ignore2=None):
        return self.close()

    def close(self, ignore1=None, ignore2=None):
        if self.is_visible():
            log.debug("Closing VM details: %s", self.vm)
        return self._close()

    def _close(self):
        fs = self.widget("control-fullscreen")
        if fs.get_active():
            fs.set_active(False)  # pragma: no cover

        if not self.is_visible():
            return

        self.topwin.hide()
        vmmActivityMonitor.get_instance().window_hidden(self)
        self._console.vmwindow_close()
        self._details.vmwindow_close()

        self.emit("closed")
        vmmEngine.get_instance().decrement_window_counter()
        return 1

    ##########################
    # Initialization helpers #
    ##########################

    def init_menus(self):
        # Power menu stays on the toolbar. The Virtual Machine menu keeps
        # clone, migrate, and USB redirection.
        self._shutdownmenu = vmmenu.VMShutdownMenu(self, lambda: self.vm)
        self._style_system_menu(self._shutdownmenu)
        self._attach_tool_menu("control-shutdown", self._shutdownmenu)

        self.widget("details-pages").set_show_tabs(False)
        self._sync_global_menu()

        # Keycombo menu (ctrl+alt+del etc.)
        keymenu = self._console.vmwindow_get_keycombo_menu()
        self._sendkeymenu = keymenu
        keymenu.get_accessible().set_name("send-key-menu")
        self._style_system_menu(keymenu)
        self._attach_tool_menu("control-send-key", keymenu)

        self._hamburger_menu = Gtk.Menu()
        self._hamburger_menu.get_accessible().set_name("window-menu-popup")
        self._style_system_menu(self._hamburger_menu)
        self.widget("control-window-menu").set_popup(self._hamburger_menu)
        self._apply_chrome_layout()

        # Serial list menu
        console_list = self._console.vmwindow_get_console_list_menu()
        self._style_system_menu(console_list)
        self.widget("details-menu-view-console-list").set_submenu(console_list)

    def _attach_tool_menu(self, button_id, menu):
        button = self.widget(button_id)
        button.set_popup(menu)
        # These buttons behave like the other push buttons on the toolbar.
        button.get_accessible().set_role(self.widget("control-run").get_accessible().get_role())

    def _set_button_icon(self, button, icon_name, pixel_size=16):
        image = button.get_image()
        if image is None:
            image = Gtk.Image.new_from_icon_name(icon_name, Gtk.IconSize.BUTTON)
            image.show()
            button.set_always_show_image(True)
            button.set_image(image)
        else:
            image.set_from_icon_name(icon_name, Gtk.IconSize.BUTTON)
        image.set_pixel_size(pixel_size)

    def _set_toolbar_icon_size(self, widget_id, icon_name, pixel_size=16):
        self._set_button_icon(self.widget(widget_id), icon_name, pixel_size)

    def _toolbar_position(self):
        return self.config.get_details_toolbar_position()

    def _toolbar_is_side(self):
        return self._toolbar_position() in ("left", "right")

    def _toolbar_buttons(self):
        return (
            "control-vm-console",
            "control-vm-details",
            "control-snapshots",
            "control-run",
            "control-shutdown",
            "control-send-key",
            "control-capture-mouse",
        )

    def _disable_toolbar_click_focus(self):
        # Mouse clicks leave keyboard focus where it was, so the theme focus ring
        # goes away. Tab can still focus these controls for keyboard use.
        for widget_id in self._toolbar_focus_widgets():
            widget = self.widget(widget_id)
            if widget is not None:
                widget.set_focus_on_click(False)

    def _toolbar_focus_widgets(self):
        return self._toolbar_buttons() + (
            "control-window-menu",
            "control-fullscreen",
            "control-fullscreen-pin",
            "control-minimize",
            "details-finish-customize",
            "details-cancel-customize",
        )

    def _drop_initial_toolbar_focus(self):
        if not self.is_visible():
            return False
        focus = self.topwin.get_focus()
        if focus is None:
            return False
        for widget_id in self._toolbar_focus_widgets():
            if focus is self.widget(widget_id):
                self.topwin.set_focus(None)
                break
        return False

    def _bind_toolbar_hover_release(self):
        # Menus and clicks can leave a toolbar button in the hover state after
        # the pointer has moved away. Clear that state once the pointer is gone.
        for widget_id in self._toolbar_focus_widgets():
            widget = self.widget(widget_id)
            if widget is None:
                continue
            widget.connect("button-release-event", self._toolbar_button_released)
            widget.connect("leave-notify-event", self._toolbar_button_left)
        for menu, button_id in (
            (self._shutdownmenu, "control-shutdown"),
            (self._sendkeymenu, "control-send-key"),
            (self._hamburger_menu, "control-window-menu"),
        ):
            if menu is not None:
                menu.connect("deactivate", self._toolbar_menu_deactivated, button_id)

    def _toolbar_button_released(self, widget, event):
        ignore = event
        GLib.idle_add(self._release_toolbar_hover, widget)
        return False

    def _toolbar_button_left(self, widget, event):
        ignore = event
        widget.unset_state_flags(Gtk.StateFlags.PRELIGHT)
        return False

    def _toolbar_menu_deactivated(self, menu, button_id):
        ignore = menu
        widget = self.widget(button_id)
        GLib.idle_add(self._release_toolbar_hover, widget)

    def _release_toolbar_hover(self, widget):
        if self.vm is None or widget is None:
            return False
        return uiutil.release_widget_hover(widget, self.topwin, drop_focus=True)

    def _button_label(self, button):
        label = getattr(button, "_vmm_label", None)
        if label is None:
            label = button.get_label() or ""
            button._vmm_label = label
        return label

    def _set_action_label(self, button, text):
        button._vmm_label = text
        button.set_always_show_image(True)
        self._sync_action_labels()

    def _sync_capture_button(self):
        button = self.widget("control-capture-mouse")
        button._vmm_label = _("_Capture")
        style = button.get_style_context()
        if self._mouse_capture_active():
            style.add_class("vmm-latched")
            button.set_tooltip_text(_("Mouse captured. Press left-CTRL+left-ALT to release."))
        else:
            style.remove_class("vmm-latched")
            button.set_tooltip_text(
                _("Capture the mouse for games. Press left-CTRL+left-ALT to release.")
            )

    def _label_visible(self, widget_id, mode):
        if mode == "all":
            return True
        if mode == "views":
            return widget_id in (
                "control-vm-console",
                "control-vm-details",
                "control-snapshots",
            )
        return False

    def _button_label_widget(self, button):
        found = []

        def walk(widget):
            if isinstance(widget, Gtk.Label):
                found.append(widget)
            if isinstance(widget, Gtk.Container):
                for child in widget.get_children():
                    walk(child)

        walk(button)
        return found[0] if found else None

    def _set_label_shrink(self, button, shrink):
        # Horizontal bars must be allowed to become narrower than their labels,
        # otherwise the window minimum width never drops and labels never hide.
        label = self._button_label_widget(button)
        if label is None:
            return
        if shrink:
            label.set_ellipsize(Pango.EllipsizeMode.END)
            label.set_width_chars(1)
        else:
            label.set_ellipsize(Pango.EllipsizeMode.NONE)
            label.set_width_chars(-1)

    def _set_label_mode(self, mode):
        self._toolbar_label_mode = mode
        side = self._toolbar_is_side()
        show_any = mode != "none"
        image_pos = Gtk.PositionType.TOP if side and show_any else Gtk.PositionType.LEFT
        for widget_id in self._toolbar_buttons():
            button = self.widget(widget_id)
            label = self._button_label(button)
            show = self._label_visible(widget_id, mode)
            button.set_always_show_image(True)
            button.set_image_position(image_pos)
            button.set_label(label if show else "")
            # Keep the button findable and announced after its label is hidden.
            button.get_accessible().set_name(label.replace("_", ""))
            self._set_label_shrink(button, (not side) and show)
        send_key = self.widget("control-send-key")
        send_key.get_accessible().set_name(_("Send Key"))
        capture = self.widget("control-capture-mouse")
        capture.get_accessible().set_name(_("Capture Mouse"))

        style = self.widget("toolbar-box").get_style_context()
        if side and show_any:
            style.add_class("vmm-actionbar-labels")
        else:
            style.remove_class("vmm-actionbar-labels")

    def _sync_action_labels(self):
        self._sync_capture_button()
        if self._toolbar_is_side():
            mode = "all" if self.config.get_details_toolbar_side_labels() else "none"
        else:
            mode = "all"
        self._set_label_mode(mode)
        self._fit_toolbar_labels()

    def _init_toolbar_holder(self):
        chrome = self.widget("chrome-box")
        toolbar_box = self.widget("toolbar-box")
        chrome.remove(toolbar_box)
        self._toolbar_holder = _ToolbarHolder()
        self._toolbar_holder.add(toolbar_box)
        chrome.pack_start(self._toolbar_holder, False, True, 0)
        chrome.reorder_child(self._toolbar_holder, 0)
        self._toolbar_holder.show()
        # configure-event arrives before the new allocation, so refit the
        # labels once the chrome area has its updated size.
        chrome.connect("size-allocate", self._chrome_size_allocate_cb)

    def _chrome_size_allocate_cb(self, _widget, allocation):
        size = (allocation.width, allocation.height)
        if size == self._toolbar_fit_size:
            return
        self._toolbar_fit_size = size
        self._queue_toolbar_fit()

    def _queue_toolbar_fit(self):
        if self._toolbar_fit_id is None:
            self._toolbar_fit_id = GLib.idle_add(self._idle_fit_toolbar)

    def _idle_fit_toolbar(self):
        self._toolbar_fit_id = None
        self._fit_toolbar_labels()
        return False

    def _fit_toolbar_labels(self):
        if self._fitting_toolbar or self.is_customize_dialog or not self.vm:
            return
        if not self.is_visible():
            return
        toolbar = self.widget("details-toolbar")
        if not toolbar.get_visible():
            return

        self._fitting_toolbar = True
        try:
            toolbar_box = self.widget("toolbar-box")
            chrome = self.widget("chrome-box")
            if self._toolbar_is_side():
                if not self.config.get_details_toolbar_side_labels():
                    self._toolbar_holder.set_min_height(None)
                    self._set_label_mode("none")
                    return
                self._set_label_mode("none")
                self._toolbar_holder.set_min_height(toolbar_box.get_preferred_height()[0])
                self._set_label_mode("all")
                avail = chrome.get_allocated_height()
                needed = toolbar_box.get_preferred_height()[1]
                if avail > 1 and needed > avail:
                    self._set_label_mode("none")
                return

            self._toolbar_holder.set_min_height(None)
            avail = chrome.get_allocated_width()
            if avail <= 1:
                self._set_label_mode("all")
                return
            for mode in ("all", "views", "none"):
                self._set_label_mode(mode)
                needed = toolbar_box.get_preferred_width()[1]
                if needed <= avail:
                    return
        finally:
            self._fitting_toolbar = False

    ##########################
    # Window state listeners #
    ##########################

    def window_resized(self, ignore, ignore2):
        if not self.is_visible():
            return  # pragma: no cover
        self._window_size = self.topwin.get_size()

    def _fullscreen_active(self):
        return bool(self.widget("control-fullscreen").get_active())

    def control_fullscreen(self, src):
        if self._syncing_fullscreen_state:
            return
        self._fullscreen_changed_cb(src)

    def _window_menu_items(self):
        return [
            self.widget("view_manager"),
            self.widget("details-menu-vm-screenshot"),
            self.widget("details-vm-menu"),
            self.widget("view2"),
            self.widget("details-menu-global"),
        ]

    def _place_window_menus(self):
        target = self._hamburger_menu
        for item in self._window_menu_items():
            parent = item.get_parent()
            if parent is target:
                continue
            if parent is not None:
                parent.remove(item)
            target.append(item)
            item.show()
        target.show_all()
        self._style_system_menu(target)
        self.widget("details-menubar").hide()

    def _style_system_menu(self, menu):
        if menu is None:
            return
        menu.get_style_context().add_class("vmm-system-menu")
        for item in menu.get_children():
            submenu = item.get_submenu() if hasattr(item, "get_submenu") else None
            if submenu is not None:
                self._style_system_menu(submenu)

    def _apply_contrast(self):
        contrast = self.config.get_details_contrast_toolbar()
        toolbar = self.widget("toolbar-box").get_style_context()
        if contrast:
            toolbar.add_class("vmm-vm-contrast")
        else:
            toolbar.remove_class("vmm-vm-contrast")

        # The console placeholder frames the guest display on every side.
        # Fullscreen keeps the guest flush with the screen edge.
        border = self.config.get_details_guest_display_border() and not self._fullscreen_active()
        console = self.widget("console-placeholder").get_style_context()
        if border:
            console.add_class("vmm-console-contrast")
        else:
            console.remove_class("vmm-console-contrast")

        lights = self.widget("activity-lights")
        lights.queue_draw()
        for child in lights.get_children():
            child.queue_draw()

    def _apply_chrome_layout(self, *args, **kwargs):
        ignore = args
        ignore = kwargs
        self._apply_contrast()
        if self.is_customize_dialog or not self.vm:
            return

        position = self._toolbar_position()
        side = position in ("left", "right")
        fsactive = self._fullscreen_active()
        show_toolbar = not fsactive

        self._place_window_menus()
        self._sync_global_menu()

        chrome = self.widget("chrome-box")
        toolbar_box = self.widget("toolbar-box")
        toolbar = self.widget("details-toolbar")
        side_class = "vmm-actionbar-side"
        orient = Gtk.Orientation.VERTICAL if side else Gtk.Orientation.HORIZONTAL
        chrome.set_orientation(Gtk.Orientation.HORIZONTAL if side else Gtk.Orientation.VERTICAL)
        toolbar_box.set_orientation(orient)
        toolbar.set_orientation(orient)
        self.widget("view-switcher").set_orientation(orient)
        self.widget("power-actions").set_orientation(orient)
        if side:
            toolbar_box.get_style_context().add_class(side_class)
        else:
            toolbar_box.get_style_context().remove_class(side_class)
        self._place_toolbar_box(position)
        self._place_chrome_controls(side, fsactive)
        self._sync_activity_lights()

        pin = self.widget("control-fullscreen-pin")
        minimize = self.widget("control-minimize")
        fullscreen = self.widget("control-fullscreen")
        pin.set_visible(fsactive)
        minimize.set_visible(fsactive)
        fullscreen.set_tooltip_text(
            _("Leave fullscreen") if fsactive else _("Switch to fullscreen view")
        )
        self.widget("control-fullscreen-image").set_from_icon_name(
            "vm_view_restore-symbolic" if fsactive else "vm_view_fullscreen-symbolic",
            Gtk.IconSize.BUTTON,
        )

        if fsactive:
            self.widget("details-menubar").hide()
            self.widget("control-window-menu").set_visible(True)
            fullscreen.set_visible(True)
            toolbar.set_visible(True)
            toolbar_box.set_visible(True)
            self._sync_fullscreen_overlay(position)
            self._sync_activity_lights()
            self._sync_action_labels()
            self._sync_pause_presentation()
            return

        if self._fs_overlay_active:
            self._leave_fullscreen_overlay()
        else:
            self._restore_windowed_toolbar_parent()
        self._hide_fullscreen_overlay_widgets()
        self._fullscreen_pause_pinned = False
        self._fullscreen_pause_pin_dismissed = False
        self._fullscreen_pinned = False

        self.widget("details-menubar").hide()
        self.widget("control-window-menu").set_visible(True)
        fullscreen.set_visible(show_toolbar)
        toolbar.set_visible(show_toolbar)
        toolbar_box.set_visible(True)
        self._place_toolbar_box(position)
        self._sync_activity_lights()
        self._sync_action_labels()
        self._sync_pause_presentation()

    def _place_toolbar_box(self, position):
        chrome = self.widget("chrome-box")
        holder = self._toolbar_holder
        if holder.get_parent() != chrome:
            return
        # Left and top keep the toolbar on the leading edge. Right and bottom
        # put it after the console.
        index = 0 if position in ("left", "top") else 1
        chrome.reorder_child(holder, index)

    def _place_chrome_controls(self, side, fsactive=False):
        toolbar_box = self.widget("toolbar-box")
        fullscreen = self.widget("control-fullscreen")
        hamburger = self.widget("control-window-menu")
        toolbar = self.widget("details-toolbar")
        customize = self.widget("customize-toolbar")
        spacer = self._fs_toolbar_spacer
        pin = self.widget("control-fullscreen-pin")
        minimize = self.widget("control-minimize")
        lights = self.widget("activity-lights")
        lights.set_orientation(Gtk.Orientation.VERTICAL if side else Gtk.Orientation.HORIZONTAL)
        order = [hamburger, toolbar, customize, spacer, lights, pin, minimize, fullscreen]
        for index, widget in enumerate(order):
            toolbar_box.reorder_child(widget, index)
        spacer.set_visible(bool(side and fsactive))

    def _init_fullscreen_overlay(self):
        vbox = self.widget("vbox2")
        self.topwin.remove(vbox)

        self._window_overlay = Gtk.Overlay()
        self._window_overlay.add(vbox)
        self.topwin.add(self._window_overlay)
        self._window_overlay.show()

        self._fs_top_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        self._fs_left_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        self._fs_right_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        self._fs_bottom_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        self._fs_top_ebox = self._make_fullscreen_chrome_ebox(self._fs_top_box)
        self._fs_left_ebox = self._make_fullscreen_chrome_ebox(self._fs_left_box)
        self._fs_right_ebox = self._make_fullscreen_chrome_ebox(self._fs_right_box)
        self._fs_bottom_ebox = self._make_fullscreen_chrome_ebox(self._fs_bottom_box)
        self._fs_top_ebox.set_halign(Gtk.Align.FILL)
        self._fs_top_ebox.set_valign(Gtk.Align.START)
        self._fs_left_ebox.set_halign(Gtk.Align.START)
        self._fs_left_ebox.set_valign(Gtk.Align.FILL)
        self._fs_right_ebox.set_halign(Gtk.Align.END)
        self._fs_right_ebox.set_valign(Gtk.Align.FILL)
        self._fs_bottom_ebox.set_halign(Gtk.Align.FILL)
        self._fs_bottom_ebox.set_valign(Gtk.Align.END)

        self._fs_hover_top = self._make_fullscreen_hover_strip("top")
        self._fs_hover_left = self._make_fullscreen_hover_strip("left")
        self._fs_hover_right = self._make_fullscreen_hover_strip("right")
        self._fs_hover_bottom = self._make_fullscreen_hover_strip("bottom")

        self._fs_toolbar_spacer = Gtk.Box()
        self._fs_toolbar_spacer.set_no_show_all(True)
        # details-toolbar already expands and keeps the power buttons above
        # the activity lights. An expanding spacer would split that leftover
        # height and leave those buttons in the middle of a side rail.
        self.widget("toolbar-box").pack_start(self._fs_toolbar_spacer, False, True, 0)

    def _make_fullscreen_chrome_ebox(self, child):
        ebox = Gtk.EventBox()
        ebox.get_style_context().add_class(Gtk.STYLE_CLASS_BACKGROUND)
        ebox.add(child)
        ebox.connect("enter-notify-event", self._fs_chrome_enter_cb)
        ebox.connect("leave-notify-event", self._fs_chrome_leave_cb)
        ebox.connect("size-allocate", self._fs_chrome_size_allocate_cb)
        self._window_overlay.add_overlay(ebox)
        ebox.hide()
        return ebox

    def _make_fullscreen_hover_strip(self, edge):
        ebox = Gtk.EventBox()
        ebox.set_visible_window(True)
        ebox.override_background_color(Gtk.StateFlags.NORMAL, Gdk.RGBA(0, 0, 0, 0))
        ebox.vmm_hover_edge = edge
        if edge in ("top", "bottom"):
            ebox.set_size_request(-1, 3)
            ebox.set_halign(Gtk.Align.FILL)
            ebox.set_valign(Gtk.Align.START if edge == "top" else Gtk.Align.END)
        else:
            ebox.set_size_request(3, -1)
            ebox.set_halign(Gtk.Align.START if edge == "left" else Gtk.Align.END)
            ebox.set_valign(Gtk.Align.FILL)
        ebox.add_events(
            Gdk.EventMask.ENTER_NOTIFY_MASK
            | Gdk.EventMask.LEAVE_NOTIFY_MASK
            | Gdk.EventMask.POINTER_MOTION_MASK
        )
        ebox.connect("enter-notify-event", self._fs_hover_enter_cb)
        ebox.connect("leave-notify-event", self._fs_hover_leave_cb)
        ebox.connect("motion-notify-event", self._fs_hover_enter_cb)
        ebox.connect("draw", self._fs_hover_draw_cb)
        self._window_overlay.add_overlay(ebox)
        ebox.hide()
        return ebox

    def _fs_edge_box(self, position):
        return {
            "top": self._fs_top_box,
            "left": self._fs_left_box,
            "right": self._fs_right_box,
            "bottom": self._fs_bottom_box,
        }[position]

    def _fs_edge_boxes(self):
        return (
            self._fs_top_box,
            self._fs_left_box,
            self._fs_right_box,
            self._fs_bottom_box,
        )

    def _sync_fullscreen_overlay(self, position):
        if self._fs_overlay_active and self._fs_overlay_mode == position:
            self._update_fullscreen_hover_strips()
            self._start_fullscreen_hover_poll()
            return

        if self._fs_overlay_active:
            self._detach_fullscreen_chrome()

        toolbar_box = self.widget("toolbar-box")
        holder = self._toolbar_holder
        holder.get_parent().remove(holder)
        side = position in ("left", "right")
        self._fs_edge_box(position).pack_start(holder, side, True, 0)
        toolbar_box.show_all()
        self.widget("customize-toolbar").hide()
        self.widget("details-toolbar").set_visible(True)
        self.widget("control-fullscreen-pin").set_visible(True)
        self.widget("control-minimize").set_visible(True)
        self.widget("control-fullscreen").set_visible(True)
        self._fs_toolbar_spacer.set_visible(side)

        self._fs_overlay_active = True
        self._fs_overlay_mode = position
        self._set_fullscreen_chrome_revealed(True)
        self._schedule_fullscreen_hide(2000)
        self._start_fullscreen_hover_poll()

    def _detach_fullscreen_chrome(self):
        holder = self._toolbar_holder
        self.widget("details-menubar").hide()
        if holder.get_parent() in self._fs_edge_boxes():
            holder.get_parent().remove(holder)
            chrome = self.widget("chrome-box")
            chrome.pack_start(holder, False, True, 0)
            chrome.reorder_child(holder, 0)
            holder.show()
            self.widget("toolbar-box").show()
        self._hide_fullscreen_overlay_widgets()
        self._fs_toolbar_spacer.hide()
        self._fs_overlay_active = False
        self._fs_overlay_mode = None
        self._fs_chrome_revealed = False
        self._fs_hover_armed = True
        self._cancel_fullscreen_hover_hold()
        self._cancel_fullscreen_hover_rearm()

    def _leave_fullscreen_overlay(self):
        self._cancel_fullscreen_hide()
        self._cancel_fullscreen_hover_rearm()
        self._stop_fullscreen_hover_poll()
        self._detach_fullscreen_chrome()
        self._fullscreen_pinned = False
        self._set_fullscreen_pin_button(False)

    def _hide_fullscreen_overlay_widgets(self):
        for ebox in (
            self._fs_top_ebox,
            self._fs_left_ebox,
            self._fs_right_ebox,
            self._fs_bottom_ebox,
            self._fs_hover_top,
            self._fs_hover_left,
            self._fs_hover_right,
            self._fs_hover_bottom,
        ):
            ebox.hide()

    def _restore_windowed_toolbar_parent(self):
        holder = self._toolbar_holder
        chrome = self.widget("chrome-box")
        parent = holder.get_parent()
        if parent is not chrome:
            if parent is not None:
                parent.remove(holder)
            chrome.pack_start(holder, False, True, 0)
            chrome.reorder_child(holder, 0)
        holder.show()
        self.widget("toolbar-box").show()

    def _window_is_fullscreen(self):
        gdkwin = self.topwin.get_window()
        if gdkwin is None:
            return False
        return bool(gdkwin.get_state() & Gdk.WindowState.FULLSCREEN)

    def _leave_fullscreen_from_window(self):
        if self._syncing_fullscreen_state or self.is_customize_dialog:
            return
        self._syncing_fullscreen_state = True
        try:
            button = self.widget("control-fullscreen")
            if button.get_active():
                button.set_active(False)
            if self._console:
                self._console.vmwindow_set_fullscreen(False)
            self._apply_chrome_layout()
        finally:
            self._syncing_fullscreen_state = False

    def _sync_fullscreen_window_state(self):
        if self.is_customize_dialog or not self.vm:
            return
        menu_fs = self._fullscreen_active()
        if (menu_fs or self._fs_overlay_active) and not self._window_is_fullscreen():
            self._leave_fullscreen_from_window()

    def _window_state_event_cb(self, src, event):
        ignore = src
        if self.is_customize_dialog:
            return False
        # Only react when the window actually leaves fullscreen. Other state
        # changes, including the moment before fullscreen is applied, must not
        # tear down the overlay.
        if not (event.changed_mask & Gdk.WindowState.FULLSCREEN):
            return False
        if event.new_window_state & Gdk.WindowState.FULLSCREEN:
            return False
        if self._fullscreen_active() or self._fs_overlay_active:
            self._leave_fullscreen_from_window()
        return False

    def _show_fullscreen_toolbar_widgets(self, side):
        self.widget("toolbar-box").set_visible(True)
        self.widget("customize-toolbar").hide()
        self.widget("details-toolbar").set_visible(True)
        self.widget("control-window-menu").set_visible(True)
        self.widget("control-fullscreen-pin").set_visible(True)
        self.widget("control-minimize").set_visible(True)
        self.widget("control-fullscreen").set_visible(True)
        self._fs_toolbar_spacer.set_visible(side)

    def _set_fullscreen_chrome_revealed(self, revealed):
        self._fs_chrome_revealed = revealed
        position = self._fs_overlay_mode or "left"
        show_top = revealed and position == "top"
        show_left = revealed and position == "left"
        show_right = revealed and position == "right"
        show_bottom = revealed and position == "bottom"
        if show_top:
            self._fs_top_ebox.show_all()
        else:
            self._fs_top_ebox.hide()
        if show_left:
            self._fs_left_ebox.show_all()
            self._show_fullscreen_toolbar_widgets(True)
        else:
            self._fs_left_ebox.hide()
        if show_right:
            self._fs_right_ebox.show_all()
            self._show_fullscreen_toolbar_widgets(True)
        else:
            self._fs_right_ebox.hide()
        if show_bottom:
            self._fs_bottom_ebox.show_all()
            self._show_fullscreen_toolbar_widgets(False)
        else:
            self._fs_bottom_ebox.hide()
        if show_top:
            self._show_fullscreen_toolbar_widgets(False)
        self._update_fullscreen_hover_strips()
        if self.vm and self.vm.is_paused():
            self._sync_paused_console()

    def _console_pointer_grabbed(self):
        return bool(self._console and self._console.vmwindow_pointer_is_grabbed())

    def _update_fullscreen_hover_strips(self):
        fsactive = self._fullscreen_active()
        position = self._toolbar_position()
        show = (
            fsactive
            and not self._fs_chrome_revealed
            and not self._fullscreen_pinned
            and not self._console_pointer_grabbed()
        )
        self._fs_hover_top.set_visible(show and position == "top")
        self._fs_hover_left.set_visible(show and position == "left")
        self._fs_hover_right.set_visible(show and position == "right")
        self._fs_hover_bottom.set_visible(show and position == "bottom")

    def _fullscreen_hover_ready(self):
        if not self._fullscreen_active():
            return False
        if self._fullscreen_pinned or self._fs_chrome_revealed:
            return False
        if self._console_pointer_grabbed() or not self._fs_hover_armed:
            return False
        if GLib.get_monotonic_time() < self._fs_hover_ignore_until:
            return False
        return True

    def _reveal_fullscreen_chrome_from_hover(self):
        if not self._fullscreen_hover_ready():
            return False
        self._cancel_fullscreen_hover_hold()
        self._set_fullscreen_chrome_revealed(True)
        self._schedule_fullscreen_hide(1000)
        return True

    def _begin_fullscreen_hover_hold(self):
        if not self._fullscreen_hover_ready():
            return False
        if self._fs_hover_hold_id is not None:
            return True
        self._fs_hover_holding = True
        self._queue_fullscreen_hover_draw()
        self._fs_hover_hold_id = self.timeout_add(300, self._fullscreen_hover_hold_cb)
        return True

    def _fullscreen_hover_hold_cb(self):
        self._fs_hover_hold_id = None
        self._fs_hover_holding = False
        self._queue_fullscreen_hover_draw()
        if self._pointer_on_fullscreen_hover_edge():
            self._reveal_fullscreen_chrome_from_hover()
        return False

    def _cancel_fullscreen_hover_hold(self):
        if self._fs_hover_hold_id:
            self.remove_gobject_timeout(self._fs_hover_hold_id)
            self._fs_hover_hold_id = None
        if self._fs_hover_holding:
            self._fs_hover_holding = False
            self._queue_fullscreen_hover_draw()

    def _queue_fullscreen_hover_draw(self):
        for ebox in (
            self._fs_hover_top,
            self._fs_hover_left,
            self._fs_hover_right,
            self._fs_hover_bottom,
        ):
            ebox.queue_draw()

    def _fs_hover_draw_cb(self, src, cr):
        if not self._fs_hover_holding:
            return False
        found, color = src.get_style_context().lookup_color("theme_selected_bg_color")
        if not found:
            return False
        alloc = src.get_allocation()
        edge = getattr(src, "vmm_hover_edge", None)
        cr.set_source_rgba(color.red, color.green, color.blue, 0.95)
        if edge == "top":
            cr.rectangle(0, 0, alloc.width, 2)
        elif edge == "bottom":
            cr.rectangle(0, max(alloc.height - 2, 0), alloc.width, 2)
        elif edge == "left":
            cr.rectangle(0, 0, 2, alloc.height)
        elif edge == "right":
            cr.rectangle(max(alloc.width - 2, 0), 0, 2, alloc.height)
        else:
            return False
        cr.fill()
        return False

    def _fs_hover_enter_cb(self, src, event):
        ignore = src
        ignore = event
        self._begin_fullscreen_hover_hold()
        return False

    def _fs_hover_leave_cb(self, src, event):
        ignore = src
        ignore = event
        if not self._pointer_on_fullscreen_hover_edge():
            self._cancel_fullscreen_hover_hold()
        self._fs_hover_armed = True

    def _fs_chrome_enter_cb(self, src, event):
        ignore = src
        ignore = event
        if not self._fullscreen_pinned:
            self._schedule_fullscreen_hide(1000)

    def _fs_chrome_leave_cb(self, src, event):
        ignore = src
        ignore = event
        if self._fullscreen_pinned:
            return
        if self._pointer_over_fullscreen_chrome() or self._fullscreen_popup_open():
            return
        self._schedule_fullscreen_hide(1000)

    def _schedule_fullscreen_hide(self, delay):
        if self._fullscreen_pinned:
            return
        self._cancel_fullscreen_hide()
        self._fullscreen_hide_id = self.timeout_add(delay, self._hide_fullscreen_chrome_cb)

    def _cancel_fullscreen_hide(self):
        if self._fullscreen_hide_id:
            self.remove_gobject_timeout(self._fullscreen_hide_id)
            self._fullscreen_hide_id = None

    def _hide_fullscreen_chrome_cb(self):
        self._fullscreen_hide_id = None
        self._sync_fullscreen_window_state()
        if not self._fullscreen_active():
            return False
        if (
            self._fullscreen_pinned
            or self._fullscreen_popup_open()
            or self._pointer_over_fullscreen_chrome()
        ):
            self._schedule_fullscreen_hide(1000)
            return False
        # Disarm before the hover strip is shown again. Re-arm only after the
        # pointer has left the edge, or after a delayed check shows it is not
        # sitting on the strip. An immediate get_pointer() check can re-arm
        # too early and make the toolbar flash.
        self._fs_hover_armed = False
        self._fs_hover_ignore_until = GLib.get_monotonic_time() + 180000
        self._cancel_fullscreen_hover_hold()
        self._set_fullscreen_chrome_revealed(False)
        self._schedule_fullscreen_hover_rearm()
        return False

    def _fs_chrome_size_allocate_cb(self, src, allocation):
        ignore = src
        ignore = allocation
        if self.vm and self.vm.is_paused():
            self._sync_paused_console()

    def _fullscreen_chrome_insets(self):
        left = top = right = bottom = 0
        if self._fs_overlay_active and self._fs_chrome_revealed:
            if self._fs_left_ebox.get_visible():
                left = self._fs_left_ebox.get_allocation().width
            if self._fs_right_ebox.get_visible():
                right = self._fs_right_ebox.get_allocation().width
            if self._fs_top_ebox.get_visible():
                top = self._fs_top_ebox.get_allocation().height
            if self._fs_bottom_ebox.get_visible():
                bottom = self._fs_bottom_ebox.get_allocation().height
        return left, top, right, bottom

    def _set_fullscreen_pin_button(self, active):
        pin = self.widget("control-fullscreen-pin")
        if pin.get_active() == bool(active):
            return
        self._ignore_pin_toggle = True
        try:
            pin.set_active(bool(active))
        finally:
            self._ignore_pin_toggle = False

    def _set_fullscreen_pinned(self, pinned):
        self._fullscreen_pinned = bool(pinned)
        self._set_fullscreen_pin_button(self._fullscreen_pinned)
        if not self._fullscreen_active():
            return
        if self._fullscreen_pinned:
            self._cancel_fullscreen_hide()
            self._set_fullscreen_chrome_revealed(True)
        else:
            self._schedule_fullscreen_hide(1000)

    def _sync_paused_console(self):
        if not self._console or not self.vm:
            return
        left, top, right, bottom = self._fullscreen_chrome_insets()
        self._console.vmwindow_sync_paused_display(self.vm.is_paused(), left, top, right, bottom)

    def _sync_pause_presentation(self):
        if not self.vm or self.is_customize_dialog:
            return

        paused = self.vm.is_paused()
        fsactive = self._fullscreen_active()
        if not paused:
            self._fullscreen_pause_pin_dismissed = False
            if self._fullscreen_pause_pinned:
                self._fullscreen_pause_pinned = False
                self._set_fullscreen_pinned(False)
        elif fsactive and not self._fullscreen_pause_pin_dismissed:
            if not self._fullscreen_pinned:
                self._fullscreen_pause_pinned = True
                self._set_fullscreen_pinned(True)
            elif not self.widget("control-fullscreen-pin").get_active():
                self._set_fullscreen_pin_button(True)

        if not fsactive:
            self._fullscreen_pause_pin_dismissed = False

        self._sync_paused_console()

    def _fullscreen_popup_open(self):
        menus = [self._hamburger_menu, self._shutdownmenu, self._sendkeymenu]
        for menu in menus:
            if menu is not None and menu.get_mapped():
                return True
        if self._hamburger_menu is None:
            return False
        for item in self._hamburger_menu.get_children():
            submenu = item.get_submenu() if hasattr(item, "get_submenu") else None
            if submenu is not None and submenu.get_mapped():
                return True
            if submenu is None:
                continue
            for child in submenu.get_children():
                nested = child.get_submenu() if hasattr(child, "get_submenu") else None
                if nested is not None and nested.get_mapped():
                    return True
        return False

    def _pointer_root_position(self):
        return uiutil.pointer_root_position(self.topwin)

    def _window_origin(self, window):
        return uiutil.window_origin(window)

    def _pointer_over_widget(self, widget):
        if widget is None or not widget.get_visible() or not widget.get_mapped():
            return False
        window = widget.get_window()
        root = self._pointer_root_position()
        if window is None or root is None:
            return False
        origin_x, origin_y = self._window_origin(window)
        alloc = widget.get_allocation()
        x, y = root
        return origin_x <= x < origin_x + alloc.width and origin_y <= y < origin_y + alloc.height

    def _pointer_over_fullscreen_chrome(self):
        for ebox in (
            self._fs_top_ebox,
            self._fs_left_ebox,
            self._fs_right_ebox,
            self._fs_bottom_ebox,
        ):
            if self._pointer_over_widget(ebox):
                return True
        return False

    def _pointer_over_fullscreen_hover_strip(self):
        for ebox in (
            self._fs_hover_top,
            self._fs_hover_left,
            self._fs_hover_right,
            self._fs_hover_bottom,
        ):
            if self._pointer_over_widget(ebox):
                return True
        return self._pointer_on_fullscreen_hover_edge()

    def _pointer_on_fullscreen_hover_edge(self):
        root = self._pointer_root_position()
        gdkwin = self.topwin.get_window()
        if root is None or gdkwin is None:
            return False
        origin_x, origin_y = self._window_origin(gdkwin)
        alloc = self.topwin.get_allocation()
        x, y = root
        if not (origin_x <= x < origin_x + alloc.width and origin_y <= y < origin_y + alloc.height):
            return False
        position = self._toolbar_position()
        margin = 3
        if position == "left" and origin_x <= x < origin_x + margin:
            return True
        if position == "right" and x >= origin_x + alloc.width - margin:
            return True
        if position == "top" and origin_y <= y < origin_y + margin:
            return True
        if position == "bottom" and y >= origin_y + alloc.height - margin:
            return True
        return False

    def _start_fullscreen_hover_poll(self):
        if self._fs_hover_poll_id is None:
            self._fs_hover_poll_id = self.timeout_add(50, self._fullscreen_hover_poll_cb)

    def _stop_fullscreen_hover_poll(self):
        if self._fs_hover_poll_id:
            self.remove_gobject_timeout(self._fs_hover_poll_id)
            self._fs_hover_poll_id = None

    def _fullscreen_hover_poll_cb(self):
        if not self._fullscreen_active():
            self._fs_hover_poll_id = None
            return False
        if self._fullscreen_pinned or self._console_pointer_grabbed() or self._fs_chrome_revealed:
            return True
        # The edge strip can miss enter events after the guest releases the
        # pointer. Use the pointer position so the left or top edge still
        # brings the toolbar back, without revealing it while the pointer
        # stays parked on the edge after the toolbar hides.
        if not self._pointer_on_fullscreen_hover_edge():
            self._cancel_fullscreen_hover_hold()
            self._fs_hover_armed = True
            return True
        self._begin_fullscreen_hover_hold()
        return True

    def _cancel_fullscreen_hover_rearm(self):
        if self._fs_hover_rearm_id:
            self.remove_gobject_timeout(self._fs_hover_rearm_id)
            self._fs_hover_rearm_id = None

    def _schedule_fullscreen_hover_rearm(self):
        self._cancel_fullscreen_hover_rearm()
        self._fs_hover_rearm_id = self.timeout_add(120, self._rearm_fullscreen_hover_cb)

    def _rearm_fullscreen_hover_cb(self):
        self._fs_hover_rearm_id = None
        if not self._fullscreen_active():
            return False
        if self._fs_chrome_revealed or self._fullscreen_pinned or self._console_pointer_grabbed():
            self._fs_hover_rearm_id = self.timeout_add(120, self._rearm_fullscreen_hover_cb)
            return False
        if not self._pointer_over_fullscreen_hover_strip():
            self._fs_hover_armed = True
        return False

    def control_fullscreen_pin(self, src):
        if self._ignore_pin_toggle:
            return
        self._fullscreen_pause_pinned = False
        if self.vm and self.vm.is_paused() and not src.get_active():
            self._fullscreen_pause_pin_dismissed = True
        self._set_fullscreen_pinned(src.get_active())

    def control_minimize(self, src):
        ignore = src
        self.topwin.iconify()

    def details_console_changed(self, src):
        if self.ignoreDetails:
            return

        if not src.get_active():
            return

        is_details = src == self.widget("control-vm-details")
        is_snapshot = src == self.widget("control-snapshots")

        pages = self.widget("details-pages")
        if pages.get_current_page() == DETAILS_PAGE_DETAILS:
            if self._details.vmwindow_has_unapplied_changes():
                self._sync_toolbar_page_buttons(pages.get_current_page())
                return

        if is_details:
            pages.set_current_page(DETAILS_PAGE_DETAILS)
        elif is_snapshot:
            pages.set_current_page(DETAILS_PAGE_SNAPSHOTS)
        else:
            pages.set_current_page(DETAILS_PAGE_CONSOLE)

    def _sync_toolbar_page_buttons(self, newpage):
        details = self.widget("control-vm-details")
        console = self.widget("control-vm-console")
        snapshot = self.widget("control-snapshots")

        is_details = newpage == DETAILS_PAGE_DETAILS
        is_snapshot = newpage == DETAILS_PAGE_SNAPSHOTS
        is_console = not is_details and not is_snapshot

        try:
            self.ignoreDetails = True

            details.set_active(is_details)
            snapshot.set_active(is_snapshot)
            console.set_active(is_console)
        finally:
            self.ignoreDetails = False

    def _details_page_switch_cb(self, notebook, pagewidget, newpage):
        for i in range(notebook.get_n_pages()):
            w = notebook.get_nth_page(i)
            w.set_visible(i == newpage)

        self._refresh_current_page(newpage)
        self._sync_toolbar_page_buttons(newpage)
        self._sync_console_page_menu_state()

    def _refresh_title(self):
        title = _("%(vm-name)s on %(connection-name)s") % {
            "vm-name": self.vm.get_name_or_title(),
            "connection-name": self.vm.conn.get_pretty_desc(),
        }

        grabmsg = self._console.vmwindow_get_title_message()
        if grabmsg:
            title = grabmsg + " " + title

        self.topwin.set_title(title)

    def _refresh_vm_state(self):
        vm = self.vm
        self._refresh_title()

        self._apply_chrome_layout()

        stop = vm.is_stoppable()

        self._refresh_runpause_button()

        self.widget("control-shutdown").set_sensitive(stop)
        self._shutdownmenu.update_widget_states(vm)
        self._sync_pause_presentation()

        self.widget("details-menu-vm-clone").set_sensitive(bool(vm and vm.is_cloneable()))
        self.widget("details-menu-vm-migrate").set_sensitive(bool(vm and vm.is_stoppable()))

        errmsg = self.vm.snapshots_supported()
        cansnap = not bool(errmsg)
        self.widget("control-snapshots").set_sensitive(cansnap)
        tooltip = _("Manage VM snapshots")
        if not cansnap:
            tooltip += "\n" + errmsg
        self.widget("control-snapshots").set_tooltip_text(tooltip)

        if not vm.is_active():
            self.vmwindow_set_activity(IDLE_STATE)

        self._refresh_current_page()

    #############################
    # External action listeners #
    #############################

    def view_manager(self, _src):
        from .manager import vmmManager

        vmmManager.get_instance(self).show()

    def control_vm_clone(self, _src):
        vmmenu.VMActionUI.clone(self, self.vm)

    def control_vm_migrate(self, _src):
        vmmenu.VMActionUI.migrate(self, self.vm)

    def _sync_global_menu(self):
        self._syncing_global_menu = True
        try:
            position = self.config.get_details_toolbar_position()
            self.widget("details-menu-global-toolbar-top").set_active(position == "top")
            self.widget("details-menu-global-toolbar-left").set_active(position == "left")
            self.widget("details-menu-global-toolbar-right").set_active(position == "right")
            self.widget("details-menu-global-toolbar-bottom").set_active(position == "bottom")
            labels = self.widget("details-menu-global-side-labels")
            labels.set_visible(True)
            labels.set_active(self.config.get_details_toolbar_side_labels())
            self.widget("details-menu-global-contrast-toolbar").set_active(
                self.config.get_details_contrast_toolbar()
            )
            self.widget("details-menu-global-guest-display-border").set_active(
                self.config.get_details_guest_display_border()
            )
            self.widget("details-menu-global-disk-activity-light").set_active(
                self.config.get_details_show_disk_activity_light()
            )
            self.widget("details-menu-global-network-activity-light").set_active(
                self.config.get_details_show_network_activity_light()
            )
        finally:
            self._syncing_global_menu = False

    def _global_toolbar_position_cb(self, src):
        if self._syncing_global_menu or not src.get_active():
            return
        positions = {
            "details-menu-global-toolbar-top": "top",
            "details-menu-global-toolbar-left": "left",
            "details-menu-global-toolbar-right": "right",
            "details-menu-global-toolbar-bottom": "bottom",
        }
        for widget_id, position in positions.items():
            if src == self.widget(widget_id):
                self.config.set_details_toolbar_position(position)
                return

    def _global_side_labels_cb(self, src):
        if self._syncing_global_menu:
            return
        self.config.set_details_toolbar_side_labels(src.get_active())

    def _global_contrast_toolbar_cb(self, src):
        if self._syncing_global_menu:
            return
        self.config.set_details_contrast_toolbar(src.get_active())

    def _global_guest_display_border_cb(self, src):
        if self._syncing_global_menu:
            return
        self.config.set_details_guest_display_border(src.get_active())

    def _global_disk_activity_light_cb(self, src):
        if self._syncing_global_menu:
            return
        self.config.set_details_show_disk_activity_light(src.get_active())

    def _global_network_activity_light_cb(self, src):
        if self._syncing_global_menu:
            return
        self.config.set_details_show_network_activity_light(src.get_active())

    def activate_default_console_page(self):
        self._console.vmwindow_activate_default_console_page()

    # activate_* are called from engine.py via CLI options
    def activate_default_page(self):
        if self.is_customize_dialog:
            return
        pages = self.widget("details-pages")
        pages.set_current_page(DETAILS_PAGE_CONSOLE)
        self.activate_default_console_page()

    def activate_console_page(self):
        pages = self.widget("details-pages")
        pages.set_current_page(DETAILS_PAGE_CONSOLE)

    def activate_performance_page(self):
        self.widget("details-pages").set_current_page(DETAILS_PAGE_DETAILS)
        self._details.vmwindow_activate_performance_page()

    def activate_config_page(self):
        self.widget("details-pages").set_current_page(DETAILS_PAGE_DETAILS)

    def _refresh_runpause_button(self):
        vm = self.vm
        btn = self.widget("control-run")

        context = btn.get_style_context()
        if vm.is_runable():
            restore = vm.managedsave_supported and vm.has_managed_save()
            self._runpause_action = "run"
            self._set_action_label(btn, _("_Restore") if restore else _("S_tart"))
            self._set_button_icon(btn, "vm_run-symbolic")
            if restore:
                btn.set_tooltip_text(_("Restore the virtual machine"))
            else:
                btn.set_tooltip_text(_("Start the virtual machine"))
            btn.set_sensitive(True)
            context.add_class("suggested-action")
        elif vm.is_paused():
            self._runpause_action = "resume"
            self._set_action_label(btn, _("_Resume"))
            self._set_button_icon(btn, "vm_run-symbolic")
            btn.set_tooltip_text(_("Resume the virtual machine"))
            btn.set_sensitive(True)
            context.add_class("suggested-action")
        elif vm.is_pauseable():
            self._runpause_action = "pause"
            self._set_action_label(btn, _("_Pause"))
            self._set_button_icon(btn, "vm_pause-symbolic")
            btn.set_tooltip_text(_("Pause the virtual machine"))
            btn.set_sensitive(True)
            context.remove_class("suggested-action")
        else:
            self._runpause_action = None
            self._set_action_label(btn, _("_Pause"))
            self._set_button_icon(btn, "vm_pause-symbolic")
            btn.set_tooltip_text(_("Pause the virtual machine"))
            btn.set_sensitive(False)
            context.remove_class("suggested-action")

    def _on_menu_virtual_machine_activate_cb(self, src):
        self._console_refresh_can_usbredir()

    def control_vm_runpause(self, src_ignore):
        action = self._runpause_action
        if action == "run":
            if self._details.vmwindow_has_unapplied_changes():
                return
            vmmenu.VMActionUI.run(self, self.vm)
        elif action == "pause":
            vmmenu.VMActionUI.suspend(self, self.vm)
        elif action == "resume":
            vmmenu.VMActionUI.resume(self, self.vm)

    def _popup_tool_menu(self, button, menu):
        if not menu:
            return

        toplevel = button.get_toplevel()
        gdkwin = toplevel.get_window() if toplevel is not None else None
        if gdkwin is None:
            return

        alloc = button.get_allocation()
        position = self._toolbar_position()
        if position == "left":
            coords = button.translate_coordinates(toplevel, alloc.width, 0)
        elif position == "right":
            coords = button.translate_coordinates(toplevel, 0, 0)
        elif position == "bottom":
            coords = button.translate_coordinates(toplevel, 0, 0)
        else:
            coords = button.translate_coordinates(toplevel, 0, alloc.height)
        if coords is None:
            return
        if len(coords) == 3:
            x, y = coords[1], coords[2]
        else:
            x, y = coords

        rect = Gdk.Rectangle()
        rect.x = x
        rect.y = y
        if position == "left":
            rect.width = 1
            rect.height = max(alloc.height, 1)
            menu_gravity = Gdk.Gravity.NORTH_WEST
            rect_gravity = Gdk.Gravity.NORTH_EAST
        elif position == "right":
            rect.width = 1
            rect.height = max(alloc.height, 1)
            menu_gravity = Gdk.Gravity.NORTH_EAST
            rect_gravity = Gdk.Gravity.NORTH_WEST
        elif position == "bottom":
            rect.width = max(alloc.width, 1)
            rect.height = 1
            menu_gravity = Gdk.Gravity.SOUTH_WEST
            rect_gravity = Gdk.Gravity.NORTH_WEST
        else:
            rect.width = max(alloc.width, 1)
            rect.height = 1
            menu_gravity = Gdk.Gravity.NORTH_WEST
            rect_gravity = Gdk.Gravity.SOUTH_WEST
        menu.popup_at_rect(
            gdkwin,
            rect,
            rect_gravity,
            menu_gravity,
            Gtk.get_current_event(),
        )

    def control_vm_power_menu(self, src):
        self._popup_tool_menu(src, self._shutdownmenu)

    def control_vm_send_key(self, src):
        self._popup_tool_menu(src, self._sendkeymenu)

    def control_vm_capture_mouse(self, src):
        ignore = src
        if (
            self._console.vmwindow_pointer_is_grabbed()
            or self._console.vmwindow_mouse_capture_pending()
        ):
            self._console.vmwindow_release_mouse()
            return
        self._console.vmwindow_capture_mouse()
        self._sync_capture_release_watch()

    def _mouse_capture_active(self):
        return bool(
            self._console
            and (
                self._console.vmwindow_pointer_is_grabbed()
                or self._console.vmwindow_mouse_capture_pending()
            )
        )

    def _grab_modifiers_held(self):
        if self._console:
            return self._console.vmwindow_grab_modifiers_held()
        return grab_modifiers_held(self.config)

    def _restore_window_cursor(self):
        try:
            gdkwin = self.topwin.get_window()
            if gdkwin:
                gdkwin.set_cursor(None)
        except Exception:
            log.debug("Could not restore window cursor", exc_info=True)

    def _release_mouse_capture_from_keys(self):
        if not self._capture_release_armed or not self._mouse_capture_active():
            return False
        self._capture_release_armed = False
        log.debug("Release keys pressed, leaving mouse capture")
        self._console.vmwindow_release_mouse()
        self._restore_window_cursor()
        self._sync_capture_release_watch()
        return True

    def _rearm_capture_release_if_released(self):
        if not self._grab_modifiers_held():
            self._capture_release_armed = True

    def _cancel_capture_release_poll(self):
        if self._capture_release_poll_id:
            self.remove_gobject_timeout(self._capture_release_poll_id)
            self._capture_release_poll_id = None

    def _cancel_capture_release_rearm(self):
        if self._capture_release_rearm_id:
            self.remove_gobject_timeout(self._capture_release_rearm_id)
            self._capture_release_rearm_id = None

    def _capture_release_rearm_cb(self):
        if self._grab_modifiers_held():
            return True
        self._capture_release_rearm_id = None
        self._capture_release_armed = True
        return False

    def _sync_capture_release_watch(self):
        button = self.widget("control-capture-mouse")
        previous = getattr(button, "_vmm_label", None)
        self._sync_capture_button()
        if getattr(button, "_vmm_label", None) != previous:
            self._set_label_mode(self._toolbar_label_mode)
        if self._mouse_capture_active():
            self._cancel_capture_release_rearm()
            if self._capture_release_poll_id is None:
                self._capture_release_poll_id = self.timeout_add(50, self._capture_release_poll_cb)
        else:
            self._cancel_capture_release_poll()
            self._rearm_capture_release_if_released()
            # spice-gtk can consume the key release, so the window may never
            # see it. Keep checking until the modifiers are up, then rearm.
            if not self._capture_release_armed and self._capture_release_rearm_id is None:
                self._capture_release_rearm_id = self.timeout_add(
                    50, self._capture_release_rearm_cb
                )

    def _reveal_fullscreen_chrome_after_release(self):
        if not self._fullscreen_active():
            return
        if self._console_pointer_grabbed():
            return
        self._fs_hover_armed = True
        if not self._fullscreen_pinned:
            self._set_fullscreen_chrome_revealed(True)
            self._schedule_fullscreen_hide(2000)
        else:
            self._update_fullscreen_hover_strips()

    def _capture_release_poll_cb(self):
        if not self._mouse_capture_active():
            self._capture_release_poll_id = None
            return False
        if self.topwin.is_active() and self._grab_modifiers_held():
            self._release_mouse_capture_from_keys()
        else:
            self._rearm_capture_release_if_released()
        return True

    def _window_key_press_cb(self, src, event):
        ignore = src
        if self._console:
            # Handle the combo even after capture ends. A later Ctrl+Alt is the
            # GNOME prefix, and it must keep the pointer released and show the
            # fullscreen toolbar so Leave Fullscreen stays reachable.
            if self._console.vmwindow_handle_grab_key(event, True):
                self._reveal_fullscreen_chrome_after_release()
        return False

    def _window_key_release_cb(self, src, event):
        ignore = src
        if self._console:
            self._console.vmwindow_handle_grab_key(event, False)
        self._rearm_capture_release_if_released()
        return False

    def control_vm_screenshot(self, src):
        ignore = src
        try:
            return self._take_screenshot()
        except Exception as e:  # pragma: no cover
            self.err.show_err(_("Error taking screenshot: %s") % str(e))

    def control_vm_usb_redirection(self, src):
        ignore = src
        spice_usbdev_dialog = self.err

        spice_usbdev_widget = self._console.vmwindow_viewer_get_usb_widget()
        if not spice_usbdev_widget:  # pragma: no cover
            self.err.show_err(_("Error initializing spice USB device widget"))
            return

        spice_usbdev_widget.show()
        spice_usbdev_dialog.show_info(
            _("Select USB devices for redirection"),
            widget=spice_usbdev_widget,
            buttons=Gtk.ButtonsType.CLOSE,
        )

    def _take_screenshot(self):
        image = self._console.vmwindow_viewer_get_pixbuf()

        metadata = {
            "tEXt::Hypervisor URI": self.vm.conn.get_uri(),
            "tEXt::Domain Name": self.vm.get_name(),
            "tEXt::Domain UUID": self.vm.get_uuid(),
            "tEXt::Generator App": self.config.get_appname(),
            "tEXt::Generator Version": self.config.get_appversion(),
        }

        ret = image.save_to_bufferv("png", list(metadata.keys()), list(metadata.values()))
        # On Fedora 19, ret is (bool, str)
        # Someday the bindings might be fixed to just return the str, try
        # and future proof it a bit
        if isinstance(ret, tuple) and len(ret) >= 2:
            ret = ret[1]
        # F24 rawhide, ret[1] is a named tuple with a 'buffer' element...
        if hasattr(ret, "buffer"):
            ret = ret.buffer  # pragma: no cover

        import datetime
        import os

        now = str(datetime.datetime.now()).split(".")[0].replace(" ", "_")
        default = "Screenshot_%s_%s.png" % (self.vm.get_name(), now)

        start_folder = self.config.get_screenshot_directory()

        filename = self.err.browse_local(
            _("Save Virtual Machine Screenshot"),
            _type=("png", _("PNG files")),
            dialog_type=Gtk.FileChooserAction.SAVE,
            choose_label=_("_Save"),
            start_folder=start_folder,
            default_name=default,
            confirm_overwrite=True,
        )
        if not filename:  # pragma: no cover
            log.debug("No screenshot path given, skipping save.")
            return

        if not filename.endswith(".png"):
            filename += ".png"  # pragma: no cover
        open(filename, "wb").write(ret)

        self.config.set_default_directory("screenshot", os.path.dirname(filename))

    ########################
    # Details page refresh #
    ########################

    def _init_activity_lights(self):
        box = self.widget("activity-lights")
        self._disk_activity = VMMActivityMeter(VMMActivityMeter.KIND_DISK)
        self._net_activity = VMMActivityMeter(VMMActivityMeter.KIND_NETWORK)
        box.pack_start(self._disk_activity, False, False, 0)
        box.pack_start(self._net_activity, False, False, 0)
        self._disk_activity.set_tooltip_text(_("Hard drive activity"))
        self._net_activity.set_tooltip_text(_("Network activity"))
        self._disk_activity.get_accessible().set_name(_("Hard drive activity"))
        self._net_activity.get_accessible().set_name(_("Network activity"))
        self._sync_activity_lights()
        self.vmwindow_set_activity(IDLE_STATE)

    def _set_activity_meter_visible(self, meter, visible):
        meter.set_no_show_all(not visible)
        meter.set_visible(visible)

    def _sync_activity_lights(self):
        if self._disk_activity is None or self._net_activity is None:
            return
        box = self.widget("activity-lights")
        if self.is_customize_dialog:
            box.set_no_show_all(True)
            box.hide()
            return
        show_disk = self.config.get_details_show_disk_activity_light()
        show_net = self.config.get_details_show_network_activity_light()
        self._set_activity_meter_visible(self._disk_activity, show_disk)
        self._set_activity_meter_visible(self._net_activity, show_net)
        show_box = show_disk or show_net
        box.set_no_show_all(not show_box)
        box.set_visible(show_box)

    def vmwindow_set_activity(self, state):
        if self.is_customize_dialog or self._disk_activity is None:
            return
        if state == self._activity_state:
            return
        self._activity_state = state
        self._disk_activity.set_activity(state.disk_read, state.disk_write)
        self._net_activity.set_activity(state.net_rx, state.net_tx)
        self._disk_activity.get_accessible().set_description(self._disk_activity_tooltip(state))
        self._net_activity.get_accessible().set_description(self._net_activity_tooltip(state))

    def _disk_activity_tooltip(self, state):
        if state.disk_read and state.disk_write:
            return _("Disk: reading and writing")
        if state.disk_read:
            return _("Disk: reading")
        if state.disk_write:
            return _("Disk: writing")
        return _("Disk: idle")

    def _net_activity_tooltip(self, state):
        if state.net_rx and state.net_tx:
            return _("Network: receiving and transmitting")
        if state.net_rx:
            return _("Network: receiving")
        if state.net_tx:
            return _("Network: transmitting")
        return _("Network: idle")

    def _refresh_resources(self):
        details = self.widget("details-pages")
        page = details.get_current_page()

        if page == DETAILS_PAGE_DETAILS:
            self._details.vmwindow_resources_refreshed()

    def _refresh_current_page(self, newpage=None):
        newpage = newpage or self.widget("details-pages").get_current_page()

        is_details = newpage == DETAILS_PAGE_DETAILS
        self._details.vmwindow_refresh_vm_state(is_details)

        if newpage == DETAILS_PAGE_CONSOLE:
            self._console.vmwindow_refresh_vm_state()
        elif newpage == DETAILS_PAGE_SNAPSHOTS:
            self._snapshots.vmwindow_refresh_vm_state()

    #########################
    # Console page handling #
    #########################

    def _sync_console_page_menu_state(self):
        if not self.vm:
            # This is triggered via cleanup + idle_add, so vm might
            # disappear and spam the logs
            return  # pragma: no cover

        paused = self.vm.is_paused()
        is_viewer = self._console.vmwindow_get_viewer_is_visible()

        self.widget("details-menu-vm-screenshot").set_sensitive(is_viewer)
        keycombo_menu = self._console.vmwindow_get_keycombo_menu()

        can_sendkey = is_viewer and not paused
        self.widget("control-send-key").set_sensitive(can_sendkey)
        self.widget("control-capture-mouse").set_sensitive(can_sendkey)
        for c in keycombo_menu.get_children():
            c.set_sensitive(can_sendkey)

        self._console_refresh_can_usbredir()
        self._console_refresh_can_fullscreen()
        self._console_refresh_resizeguest_from_settings()

    def _console_refresh_can_usbredir(self):
        can_usb = self._console.vmwindow_viewer_can_usb_redirect()
        self.widget("details-menu-usb-redirection").set_sensitive(bool(can_usb))

    def _console_refresh_can_fullscreen(self):
        allow_fullscreen = self._console.vmwindow_get_viewer_is_visible()

        self.widget("control-fullscreen").set_sensitive(allow_fullscreen)
        self.widget("detains-menu-view-size-to-vm").set_sensitive(allow_fullscreen)
        self.widget("details-menu-view-reset-viewer").set_sensitive(allow_fullscreen)

    def _console_refresh_scaling_from_settings(self):
        scale_type = self.vm.get_console_scaling()
        self.widget("details-menu-view-scale-always").set_active(
            scale_type == self.config.CONSOLE_SCALE_ALWAYS
        )
        self.widget("details-menu-view-scale-never").set_active(
            scale_type == self.config.CONSOLE_SCALE_NEVER
        )
        self.widget("details-menu-view-scale-fullscreen").set_active(
            scale_type == self.config.CONSOLE_SCALE_FULLSCREEN
        )

        self._console.vmwindow_sync_scaling_with_display()

    def _scaling_ui_changed_cb(self, src):
        # Called from details.py
        if not src.get_active():
            return

        scale_type = 0
        if src == self.widget("details-menu-view-scale-always"):
            scale_type = self.config.CONSOLE_SCALE_ALWAYS
        elif src == self.widget("details-menu-view-scale-fullscreen"):
            scale_type = self.config.CONSOLE_SCALE_FULLSCREEN
        elif src == self.widget("details-menu-view-scale-never"):
            scale_type = self.config.CONSOLE_SCALE_NEVER

        self.vm.set_console_scaling(scale_type)

    def _fullscreen_changed_cb(self, src):
        do_fullscreen = src.get_active()
        self._console.vmwindow_set_fullscreen(do_fullscreen)

        self._apply_chrome_layout()
        if do_fullscreen:
            self._set_fullscreen_chrome_revealed(True)
            self._schedule_fullscreen_hide(2000)
            self._start_fullscreen_hover_poll()
        else:
            self._stop_fullscreen_hover_poll()

    def _resizeguest_ui_changed_cb(self, src):
        if not src.get_sensitive():
            return  # pragma: no cover

        val = int(self.widget("details-menu-view-resizeguest").get_active())
        self.vm.set_console_resizeguest(val)
        self._console.vmwindow_sync_resizeguest_with_display()

    def _console_refresh_resizeguest_from_settings(self):
        tooltip = self._console.vmwindow_get_resizeguest_tooltip()
        val = self.vm.get_console_resizeguest()
        widget = self.widget("details-menu-view-resizeguest")
        widget.set_tooltip_text(tooltip)
        self.widget("details-menu-view-resizeguest").set_active(bool(val))

        self._console.vmwindow_sync_resizeguest_with_display()

    def _size_to_vm_cb(self, src):
        self._console.vmwindow_set_size_to_vm()

    def _reset_viewer_cb(self, src):
        ignore = src
        self._console.vmwindow_reset_viewer()

    def _console_leave_fullscreen_cb(self, src):
        # This will trigger de-fullscreening in a roundabout way
        self.widget("control-fullscreen").set_active(False)

    def _console_change_title_cb(self, src):
        self._refresh_title()
        self._sync_capture_release_watch()
        if not self._fullscreen_active():
            return
        if self._console_pointer_grabbed():
            if not self._fullscreen_pinned:
                self._cancel_fullscreen_hide()
                self._set_fullscreen_chrome_revealed(False)
            else:
                self._update_fullscreen_hover_strips()
        else:
            self._fs_hover_armed = True
            self._start_fullscreen_hover_poll()
            if not self._fullscreen_pinned:
                self._set_fullscreen_chrome_revealed(True)
                self._schedule_fullscreen_hide(2000)
            else:
                self._update_fullscreen_hover_strips()

    def _vm_state_changed_cb(self, src):
        if self.is_visible():
            self._refresh_vm_state()

    def _resources_sampled_cb(self, src):
        if self.is_visible():
            self._refresh_resources()

    def _console_page_changed_cb(self, src):
        self._sync_console_page_menu_state()
        self._sync_paused_console()
