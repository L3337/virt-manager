# Copyright (C) 2006-2008, 2013, 2014 Red Hat, Inc.
# Copyright (C) 2006 Daniel P. Berrange <berrange@redhat.com>
#
# This work is licensed under the GNU GPLv2 or later.
# See the COPYING file in the top-level directory.

from gi.repository import Gdk
from gi.repository import Gtk

from virtinst import log

from . import vmmenu
from .baseclass import vmmGObjectUI
from .engine import vmmEngine
from .details.console import vmmConsolePages
from .details.details import vmmDetails
from .details.snapshots import vmmSnapshotPage


# Main tab pages
(DETAILS_PAGE_DETAILS, DETAILS_PAGE_CONSOLE, DETAILS_PAGE_SNAPSHOTS) = range(3)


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
        self._vmmenu = None
        self._hamburger_menu = None
        self._runpause_action = None
        self._fullscreen_pinned = False
        self._fullscreen_pause_pinned = False
        self._fullscreen_pause_pin_dismissed = False
        self._ignore_pin_toggle = False
        self._fullscreen_hide_id = None
        self._fs_overlay_active = False
        self._fs_overlay_mode = None
        self._fs_chrome_revealed = False
        self._init_fullscreen_overlay()
        self.init_menus()

        self.builder.connect_signals(
            {
                "on_close_details_clicked": self.close,
                "on_details_menu_close_activate": self.close,
                "on_vmm_details_delete_event": self._window_delete_event,
                "on_vmm_details_configure_event": self.window_resized,
                "on_details_menu_quit_activate": self.exit_app,
                "on_control_vm_details_toggled": self.details_console_changed,
                "on_control_vm_console_toggled": self.details_console_changed,
                "on_control_snapshots_toggled": self.details_console_changed,
                "on_control_run_clicked": self.control_vm_runpause,
                "on_control_shutdown_clicked": self.control_vm_power_menu,
                "on_control_send_key_clicked": self.control_vm_send_key,
                "on_control_fullscreen_toggled": self.control_fullscreen,
                "on_control_fullscreen_pin_toggled": self.control_fullscreen_pin,
                "on_control_minimize_clicked": self.control_minimize,
                "on_details_customize_finish_clicked": self.customize_finish,
                "on_details_cancel_customize_clicked": self._customize_cancel_clicked,
                "on_details_menu_virtual_manager_activate": self._on_menu_virtual_machine_activate_cb,  # noqa: E501
                "on_details_menu_screenshot_activate": self.control_vm_screenshot,
                "on_details_menu_usb_redirection": self.control_vm_usb_redirection,
                "on_details_menu_view_toolbar_activate": self.toggle_toolbar,
                "on_details_menu_view_manager_activate": self.view_manager,
                "on_details_menu_view_details_toggled": self.details_console_changed,
                "on_details_menu_view_console_toggled": self.details_console_changed,
                "on_details_menu_view_snapshots_toggled": self.details_console_changed,
                "on_details_pages_switch_page": self._details_page_switch_cb,
                "on_details_menu_view_fullscreen_activate": self._fullscreen_changed_cb,
                "on_details_menu_view_size_to_vm_activate": self._size_to_vm_cb,
                "on_details_menu_view_scale_always_toggled": self._scaling_ui_changed_cb,
                "on_details_menu_view_scale_fullscreen_toggled": self._scaling_ui_changed_cb,
                "on_details_menu_view_scale_never_toggled": self._scaling_ui_changed_cb,
                "on_details_menu_view_resizeguest_toggled": self._resizeguest_ui_changed_cb,
                "on_details_menu_view_autoconnect_activate": self._autoconnect_ui_changed_cb,
            }
        )

        # Deliberately keep all this after signal connection
        self.vm.connect("state-changed", self._vm_state_changed_cb)
        self.vm.connect("resources-sampled", self._resources_sampled_cb)

        self._sync_console_page_menu_state()
        self._console_refresh_scaling_from_settings()

        self.add_gsettings_handle(
            self.vm.on_console_scaling_changed(self._console_refresh_scaling_from_settings)
        )

        self._console_refresh_resizeguest_from_settings()
        self.add_gsettings_handle(
            self.vm.on_console_resizeguest_changed(self._console_refresh_resizeguest_from_settings)
        )

        self._console_refresh_autoconnect_from_settings()
        self.add_gsettings_handle(
            self.vm.on_console_autoconnect_changed(self._console_refresh_autoconnect_from_settings)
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
        self._vmmenu.destroy()
        self._vmmenu = None
        if self._hamburger_menu:
            self._hamburger_menu.destroy()
            self._hamburger_menu = None
        self._cancel_fullscreen_hide()

        if self._window_size:
            self.vm.set_details_window_size(*self._window_size)

        self.conn.disconnect_by_obj(self)
        self.vm = None

    def show(self):
        log.debug("Showing VM details: %s", self.vm)
        vis = self.is_visible()
        self.topwin.present()
        if vis:
            return

        vmmEngine.get_instance().increment_window_counter()
        self._refresh_vm_state()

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
        fs = self.widget("details-menu-view-fullscreen")
        if fs.get_active():
            fs.set_active(False)  # pragma: no cover

        if not self.is_visible():
            return

        self.topwin.hide()
        self._console.vmwindow_close()
        self._details.vmwindow_close()

        self.emit("closed")
        vmmEngine.get_instance().decrement_window_counter()
        return 1

    ##########################
    # Initialization helpers #
    ##########################

    def init_menus(self):
        # Virtual Machine menu
        self._shutdownmenu = vmmenu.VMShutdownMenu(self, lambda: self.vm)
        self.widget("control-shutdown").set_icon_name("system-shutdown")

        topmenu = self.widget("details-vm-menu")
        submenu = topmenu.get_submenu()
        self._vmmenu = vmmenu.VMActionMenu(self, lambda: self.vm, show_open=False)
        for child in submenu.get_children():
            submenu.remove(child)
            self._vmmenu.add(child)
        topmenu.set_submenu(self._vmmenu)
        topmenu.show_all()

        self.widget("details-pages").set_show_tabs(False)
        self.widget("details-menu-view-toolbar").set_active(self.config.get_details_show_toolbar())

        # Keycombo menu (ctrl+alt+del etc.)
        keymenu = self._console.vmwindow_get_keycombo_menu()
        self._sendkeymenu = keymenu
        keymenu.get_accessible().set_name("send-key-menu")

        self._hamburger_menu = Gtk.Menu()
        self._hamburger_menu.get_accessible().set_name("window-menu-popup")
        self.widget("control-window-menu").set_popup(self._hamburger_menu)
        self._apply_chrome_layout()

        # Serial list menu
        self.widget("details-menu-view-console-list").set_submenu(
            self._console.vmwindow_get_console_list_menu()
        )

    ##########################
    # Window state listeners #
    ##########################

    def window_resized(self, ignore, ignore2):
        if not self.is_visible():
            return  # pragma: no cover
        self._window_size = self.topwin.get_size()

    def control_fullscreen(self, src):
        menu = self.widget("details-menu-view-fullscreen")
        if src.get_active() != menu.get_active():
            menu.set_active(src.get_active())

    def toggle_toolbar(self, src):
        if self.is_customize_dialog:
            return

        active = src.get_active()
        self.config.set_details_show_toolbar(active)
        self._apply_chrome_layout()

    def _window_menu_items(self):
        return [
            self.widget("file1"),
            self.widget("details-vm-menu"),
            self.widget("view2"),
        ]

    def _place_window_menus(self, classic):
        menubar = self.widget("details-menubar")
        target = menubar if classic else self._hamburger_menu
        for item in self._window_menu_items():
            parent = item.get_parent()
            if parent is target:
                continue
            if parent is not None:
                parent.remove(item)
            target.append(item)
            item.show()
        target.show_all()

    def _apply_chrome_layout(self, *args, **kwargs):
        ignore = args
        ignore = kwargs
        if self.is_customize_dialog or not self.vm:
            return

        classic = self.config.get_details_menu_style() == "classic"
        left = self.config.get_details_toolbar_position() == "left"
        fsactive = self.widget("details-menu-view-fullscreen").get_active()
        show_toolbar = self.config.get_details_show_toolbar() and not fsactive

        self._place_window_menus(classic)

        chrome = self.widget("chrome-box")
        toolbar_box = self.widget("toolbar-box")
        toolbar = self.widget("details-toolbar")
        if left:
            chrome.set_orientation(Gtk.Orientation.HORIZONTAL)
            toolbar_box.set_orientation(Gtk.Orientation.VERTICAL)
            toolbar.set_orientation(Gtk.Orientation.VERTICAL)
            toolbar.set_style(Gtk.ToolbarStyle.ICONS)
        else:
            chrome.set_orientation(Gtk.Orientation.VERTICAL)
            toolbar_box.set_orientation(Gtk.Orientation.HORIZONTAL)
            toolbar.set_orientation(Gtk.Orientation.HORIZONTAL)
            toolbar.set_style(Gtk.ToolbarStyle.BOTH_HORIZ)

        self._place_chrome_controls(left, fsactive)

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
            self.widget("details-menubar").set_visible(classic)
            self.widget("control-window-menu").set_visible(not classic)
            fullscreen.set_visible(True)
            toolbar.set_visible(self.config.get_details_show_toolbar())
            toolbar_box.set_visible(True)
            self._sync_fullscreen_overlay(classic, left)
            self._sync_pause_presentation()
            return

        if self._fs_overlay_active:
            self._leave_fullscreen_overlay()
        self._fullscreen_pause_pinned = False
        self._fullscreen_pause_pin_dismissed = False
        self._fullscreen_pinned = False

        self.widget("details-menubar").set_visible(classic)
        self.widget("control-window-menu").set_visible(not classic)
        fullscreen.set_visible(show_toolbar)
        toolbar.set_visible(show_toolbar)
        # Keep the hamburger reachable when the action toolbar is hidden.
        toolbar_box.set_visible(show_toolbar or not classic)
        self._sync_pause_presentation()

    def _place_chrome_controls(self, left, fsactive=False):
        toolbar_box = self.widget("toolbar-box")
        fullscreen = self.widget("control-fullscreen")
        hamburger = self.widget("control-window-menu")
        toolbar = self.widget("details-toolbar")
        customize = self.widget("customize-toolbar")
        spacer = self._fs_toolbar_spacer
        pin = self.widget("control-fullscreen-pin")
        minimize = self.widget("control-minimize")
        if left:
            order = [fullscreen, hamburger, toolbar, customize, spacer, pin, minimize]
        else:
            order = [hamburger, toolbar, customize, spacer, pin, minimize, fullscreen]
        for index, widget in enumerate(order):
            toolbar_box.reorder_child(widget, index)
        spacer.set_visible(bool(left and fsactive))

    def _init_fullscreen_overlay(self):
        vbox = self.widget("vbox2")
        self.topwin.remove(vbox)

        self._window_overlay = Gtk.Overlay()
        self._window_overlay.add(vbox)
        self.topwin.add(self._window_overlay)
        self._window_overlay.show()

        self._fs_top_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        self._fs_left_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        self._fs_top_ebox = self._make_fullscreen_chrome_ebox(self._fs_top_box)
        self._fs_left_ebox = self._make_fullscreen_chrome_ebox(self._fs_left_box)
        self._fs_top_ebox.set_halign(Gtk.Align.FILL)
        self._fs_top_ebox.set_valign(Gtk.Align.START)
        self._fs_left_ebox.set_halign(Gtk.Align.START)
        self._fs_left_ebox.set_valign(Gtk.Align.FILL)

        self._fs_hover_top = self._make_fullscreen_hover_strip(True)
        self._fs_hover_left = self._make_fullscreen_hover_strip(False)

        self._fs_toolbar_spacer = Gtk.Box()
        self._fs_toolbar_spacer.set_no_show_all(True)
        self.widget("toolbar-box").pack_start(self._fs_toolbar_spacer, True, True, 0)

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

    def _make_fullscreen_hover_strip(self, top):
        ebox = Gtk.EventBox()
        ebox.set_visible_window(True)
        ebox.override_background_color(
            Gtk.StateFlags.NORMAL, Gdk.RGBA(0, 0, 0, 0)
        )
        if top:
            ebox.set_size_request(-1, 12)
            ebox.set_halign(Gtk.Align.FILL)
            ebox.set_valign(Gtk.Align.START)
        else:
            ebox.set_size_request(12, -1)
            ebox.set_halign(Gtk.Align.START)
            ebox.set_valign(Gtk.Align.FILL)
        ebox.connect("enter-notify-event", self._fs_hover_enter_cb)
        ebox.connect("motion-notify-event", self._fs_hover_enter_cb)
        ebox.add_events(Gdk.EventMask.POINTER_MOTION_MASK)
        self._window_overlay.add_overlay(ebox)
        ebox.hide()
        return ebox

    def _sync_fullscreen_overlay(self, classic, left):
        mode = (classic, left)
        if self._fs_overlay_active and self._fs_overlay_mode == mode:
            self._update_fullscreen_hover_strips()
            return

        if self._fs_overlay_active:
            self._detach_fullscreen_chrome()

        menubar = self.widget("details-menubar")
        toolbar_box = self.widget("toolbar-box")
        if classic:
            menubar.get_parent().remove(menubar)
            self._fs_top_box.pack_start(menubar, False, True, 0)
            menubar.show()

        toolbar_box.get_parent().remove(toolbar_box)
        if left:
            self._fs_left_box.pack_start(toolbar_box, True, True, 0)
        else:
            self._fs_top_box.pack_start(toolbar_box, False, True, 0)
        toolbar_box.show_all()
        self.widget("customize-toolbar").hide()
        self.widget("details-toolbar").set_visible(self.config.get_details_show_toolbar())
        self.widget("control-fullscreen-pin").set_visible(True)
        self.widget("control-minimize").set_visible(True)
        self.widget("control-fullscreen").set_visible(True)
        self._fs_toolbar_spacer.set_visible(left)

        self._fs_overlay_active = True
        self._fs_overlay_mode = mode
        self._set_fullscreen_chrome_revealed(True)
        self._schedule_fullscreen_hide(2000)

    def _detach_fullscreen_chrome(self):
        menubar = self.widget("details-menubar")
        toolbar_box = self.widget("toolbar-box")
        if menubar.get_parent() == self._fs_top_box:
            self._fs_top_box.remove(menubar)
            vbox = self.widget("vbox2")
            vbox.pack_start(menubar, False, False, 0)
            vbox.reorder_child(menubar, 0)
        if toolbar_box.get_parent() in (self._fs_top_box, self._fs_left_box):
            toolbar_box.get_parent().remove(toolbar_box)
            chrome = self.widget("chrome-box")
            chrome.pack_start(toolbar_box, False, True, 0)
            chrome.reorder_child(toolbar_box, 0)
        self._fs_top_ebox.hide()
        self._fs_left_ebox.hide()
        self._fs_hover_top.hide()
        self._fs_hover_left.hide()
        self._fs_toolbar_spacer.hide()
        self._fs_overlay_active = False
        self._fs_overlay_mode = None
        self._fs_chrome_revealed = False

    def _leave_fullscreen_overlay(self):
        self._cancel_fullscreen_hide()
        self._detach_fullscreen_chrome()
        self._fullscreen_pinned = False
        self._set_fullscreen_pin_button(False)

    def _set_fullscreen_chrome_revealed(self, revealed):
        self._fs_chrome_revealed = revealed
        classic, left = self._fs_overlay_mode or (False, False)
        show_top = revealed and (classic or not left)
        show_left = revealed and left
        if show_top:
            self._fs_top_ebox.show_all()
            self.widget("details-menubar").set_visible(classic)
        else:
            self._fs_top_ebox.hide()
        if show_left:
            self._fs_left_ebox.show_all()
            self.widget("toolbar-box").set_visible(True)
            self.widget("customize-toolbar").hide()
            self.widget("details-toolbar").set_visible(self.config.get_details_show_toolbar())
            self.widget("control-fullscreen-pin").set_visible(True)
            self.widget("control-minimize").set_visible(True)
            self.widget("control-fullscreen").set_visible(True)
            self._fs_toolbar_spacer.set_visible(True)
        else:
            self._fs_left_ebox.hide()
        if show_top and not left:
            self.widget("toolbar-box").set_visible(True)
            self.widget("customize-toolbar").hide()
            self.widget("details-toolbar").set_visible(self.config.get_details_show_toolbar())
            self.widget("control-window-menu").set_visible(not classic)
            self.widget("control-fullscreen-pin").set_visible(True)
            self.widget("control-minimize").set_visible(True)
            self.widget("control-fullscreen").set_visible(True)
            self._fs_toolbar_spacer.hide()
        self._update_fullscreen_hover_strips()
        if self.vm and self.vm.is_paused():
            self._sync_paused_console()

    def _update_fullscreen_hover_strips(self):
        fsactive = self.widget("details-menu-view-fullscreen").get_active()
        classic = self.config.get_details_menu_style() == "classic"
        left = self.config.get_details_toolbar_position() == "left"
        show = fsactive and not self._fs_chrome_revealed and not self._fullscreen_pinned
        self._fs_hover_top.set_visible(show and (classic or not left))
        self._fs_hover_left.set_visible(show and left)

    def _fs_hover_enter_cb(self, src, event):
        ignore = src
        ignore = event
        if not self.widget("details-menu-view-fullscreen").get_active():
            return
        self._set_fullscreen_chrome_revealed(True)
        self._schedule_fullscreen_hide(1000)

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
        if not self.widget("details-menu-view-fullscreen").get_active():
            return False
        if (
            self._fullscreen_pinned
            or self._fullscreen_popup_open()
            or self._pointer_over_fullscreen_chrome()
        ):
            self._schedule_fullscreen_hide(1000)
            return False
        self._set_fullscreen_chrome_revealed(False)
        return False

    def _fs_chrome_size_allocate_cb(self, src, allocation):
        ignore = src
        ignore = allocation
        if self.vm and self.vm.is_paused():
            self._sync_paused_console()

    def _fullscreen_chrome_insets(self):
        left = 0
        top = 0
        if self._fs_overlay_active and self._fs_chrome_revealed:
            if self._fs_left_ebox.get_visible():
                left = self._fs_left_ebox.get_allocation().width
            if self._fs_top_ebox.get_visible():
                top = self._fs_top_ebox.get_allocation().height
        return left, top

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
        if not self.widget("details-menu-view-fullscreen").get_active():
            return
        if self._fullscreen_pinned:
            self._cancel_fullscreen_hide()
            self._set_fullscreen_chrome_revealed(True)
        else:
            self._schedule_fullscreen_hide(1000)

    def _sync_paused_console(self):
        if not self._console or not self.vm:
            return
        left, top = self._fullscreen_chrome_insets()
        self._console.vmwindow_sync_paused_display(self.vm.is_paused(), left, top)

    def _sync_pause_presentation(self):
        if not self.vm or self.is_customize_dialog:
            return

        paused = self.vm.is_paused()
        fsactive = self.widget("details-menu-view-fullscreen").get_active()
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
        for item in self.widget("details-menubar").get_children():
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

    def _pointer_over_fullscreen_chrome(self):
        for ebox in (self._fs_top_ebox, self._fs_left_ebox):
            if not ebox.get_visible():
                continue
            x, y = ebox.get_pointer()
            alloc = ebox.get_allocation()
            if x >= 0 and y >= 0 and x < alloc.width and y < alloc.height:
                return True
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

        is_details = src == self.widget("control-vm-details") or src == self.widget(
            "details-menu-view-details"
        )
        is_snapshot = src == self.widget("control-snapshots") or src == self.widget(
            "details-menu-view-snapshots"
        )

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
        details_menu = self.widget("details-menu-view-details")
        console = self.widget("control-vm-console")
        console_menu = self.widget("details-menu-view-console")
        snapshot = self.widget("control-snapshots")
        snapshot_menu = self.widget("details-menu-view-snapshots")

        is_details = newpage == DETAILS_PAGE_DETAILS
        is_snapshot = newpage == DETAILS_PAGE_SNAPSHOTS
        is_console = not is_details and not is_snapshot

        try:
            self.ignoreDetails = True

            details.set_active(is_details)
            details_menu.set_active(is_details)
            snapshot.set_active(is_snapshot)
            snapshot_menu.set_active(is_snapshot)
            console.set_active(is_console)
            console_menu.set_active(is_console)
        finally:
            self.ignoreDetails = False

    def _details_page_switch_cb(self, notebook, pagewidget, newpage):
        for i in range(notebook.get_n_pages()):
            w = notebook.get_nth_page(i)
            w.set_visible(i == newpage)

        self._refresh_current_page(newpage)
        self._sync_toolbar_page_buttons(newpage)
        self._sync_console_page_menu_state()

    def change_run_text(self, can_restore):
        if can_restore:
            text = _("_Restore")
        else:
            text = _("_Run")

        self.widget("details-vm-menu").get_submenu().change_run_text(text)
        self._refresh_runpause_button()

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

        self.widget("details-menu-view-toolbar").set_active(self.config.get_details_show_toolbar())
        self._apply_chrome_layout()

        stop = vm.is_stoppable()

        if vm.managedsave_supported:
            self.change_run_text(vm.has_managed_save())
        else:
            self._refresh_runpause_button()

        self.widget("control-shutdown").set_sensitive(stop)
        self._shutdownmenu.update_widget_states(vm)
        self._sync_pause_presentation()

        self.widget("details-vm-menu").get_submenu().update_widget_states(vm)

        errmsg = self.vm.snapshots_supported()
        cansnap = not bool(errmsg)
        self.widget("control-snapshots").set_sensitive(cansnap)
        self.widget("details-menu-view-snapshots").set_sensitive(cansnap)
        tooltip = _("Manage VM snapshots")
        if not cansnap:
            tooltip += "\n" + errmsg
        self.widget("control-snapshots").set_tooltip_text(tooltip)

        self._refresh_current_page()

    #############################
    # External action listeners #
    #############################

    def view_manager(self, _src):
        from .manager import vmmManager

        vmmManager.get_instance(self).show()

    def exit_app(self, _src):
        vmmEngine.get_instance().exit_app()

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

        if vm.is_runable():
            restore = vm.managedsave_supported and vm.has_managed_save()
            self._runpause_action = "run"
            btn.set_label(_("_Restore") if restore else _("_Run"))
            btn.set_icon_name("media-playback-start")
            if restore:
                btn.set_tooltip_text(_("Restore the virtual machine"))
            else:
                btn.set_tooltip_text(_("Power on the virtual machine"))
            btn.set_sensitive(True)
        elif vm.is_paused():
            self._runpause_action = "resume"
            btn.set_label(_("_Run"))
            btn.set_icon_name("media-playback-start")
            btn.set_tooltip_text(_("Resume the virtual machine"))
            btn.set_sensitive(True)
        elif vm.is_pauseable():
            self._runpause_action = "pause"
            btn.set_label(_("_Pause"))
            btn.set_icon_name("media-playback-pause")
            btn.set_tooltip_text(_("Pause the virtual machine"))
            btn.set_sensitive(True)
        else:
            self._runpause_action = None
            btn.set_label(_("_Pause"))
            btn.set_icon_name("media-playback-pause")
            btn.set_tooltip_text(_("Pause the virtual machine"))
            btn.set_sensitive(False)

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
        left = self.config.get_details_toolbar_position() == "left"
        if left:
            coords = button.translate_coordinates(toplevel, alloc.width, 0)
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
        if left:
            rect.width = 1
            rect.height = max(alloc.height, 1)
            menu_gravity = Gdk.Gravity.NORTH_WEST
            rect_gravity = Gdk.Gravity.NORTH_EAST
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

        start_folder = self.config.get_default_directory("screenshot")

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
        self.widget("details-menu-view-fullscreen").set_sensitive(allow_fullscreen)
        self.widget("detains-menu-view-size-to-vm").set_sensitive(allow_fullscreen)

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
        self.widget("control-fullscreen").set_active(do_fullscreen)
        self._console.vmwindow_set_fullscreen(do_fullscreen)

        self._apply_chrome_layout()
        if do_fullscreen:
            self._set_fullscreen_chrome_revealed(True)
            self._schedule_fullscreen_hide(2000)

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

    def _autoconnect_ui_changed_cb(self, src):
        val = int(self.widget("details-menu-view-autoconnect").get_active())
        self.vm.set_console_autoconnect(val)

    def _console_refresh_autoconnect_from_settings(self):
        val = self.vm.get_console_autoconnect()
        self.widget("details-menu-view-autoconnect").set_active(val)

    def _size_to_vm_cb(self, src):
        self._console.vmwindow_set_size_to_vm()

    def _console_leave_fullscreen_cb(self, src):
        # This will trigger de-fullscreening in a roundabout way
        self.widget("control-fullscreen").set_active(False)

    def _console_change_title_cb(self, src):
        self._refresh_title()

    def _vm_state_changed_cb(self, src):
        if self.is_visible():
            self._refresh_vm_state()

    def _resources_sampled_cb(self, src):
        if self.is_visible():
            self._refresh_resources()

    def _console_page_changed_cb(self, src):
        self._sync_console_page_menu_state()
        self._sync_paused_console()
