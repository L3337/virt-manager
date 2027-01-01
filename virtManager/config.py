# Copyright (C) 2006, 2012-2015 Red Hat, Inc.
# Copyright (C) 2006 Daniel P. Berrange <berrange@redhat.com>
#
# This work is licensed under the GNU GPLv2 or later.
# See the COPYING file in the top-level directory.

import os
import re

from gi.repository import Gio
from gi.repository import GLib
from gi.repository import Gtk

from virtinst import DomainCpu
from virtinst import log

from .lib.inspection import vmmInspection


class _SettingsWrapper:
    """
    Wrapper class to simplify interacting with gsettings APIs.
    Basically it allows simple get/set of gconf style paths, and
    we internally convert it to the settings nested hierarchy. Makes
    client code much smaller.
    """

    def __init__(self, settings_id, gsettings_keyfile):
        self._root = settings_id

        if gsettings_keyfile:
            backend = Gio.keyfile_settings_backend_new(gsettings_keyfile, "/")
        else:
            backend = Gio.SettingsBackend.get_default()

        self._settings = Gio.Settings.new_with_backend(self._root, backend)

        self._settingsmap = {"": self._settings}
        self._handler_map = {}

        for child in self._settings.list_children():
            childschema = self._root + "." + child
            self._settingsmap[child] = Gio.Settings.new_with_backend(childschema, backend)

    ###################
    # Private helpers #
    ###################

    def _parse_key(self, key):
        value = key.strip("/")
        settingskey = ""
        if "/" in value:
            settingskey, value = value.rsplit("/", 1)
        return settingskey, value

    def _find_settings(self, key):
        settingskey, value = self._parse_key(key)
        return self._settingsmap[settingskey], value

    ###############
    # Public APIs #
    ###############

    def make_vm_settings(self, key):
        """
        Initialize per-VM relocatable schema if necessary
        """
        settingskey = self._parse_key(key)[0]
        if settingskey in self._settingsmap:
            return True

        schema = self._root + ".vm"
        path = "/" + self._root.replace(".", "/") + key.rsplit("/", 1)[0] + "/"
        self._settingsmap[settingskey] = Gio.Settings.new_with_path(schema, path)
        return True

    def make_conn_settings(self, key):
        """
        Initialize per-conn relocatable schema if necessary
        """
        settingskey = self._parse_key(key)[0]
        if settingskey in self._settingsmap:
            return True

        schema = self._root + ".connection"
        path = "/" + self._root.replace(".", "/") + key.rsplit("/", 1)[0] + "/"
        self._settingsmap[settingskey] = Gio.Settings.new_with_path(schema, path)
        return True

    def notify_add(self, key, cb, *args, **kwargs):
        settings, key = self._find_settings(key)

        def wrapcb(*ignore):
            return cb(*args, **kwargs)

        ret = settings.connect("changed::%s" % key, wrapcb, *args, **kwargs)
        self._handler_map[ret] = settings
        return ret

    def notify_remove(self, h):
        settings = self._handler_map.pop(h)
        return settings.disconnect(h)

    def get(self, key):
        settings, key = self._find_settings(key)
        return settings.get_value(key).unpack()

    def set(self, key, value, *args, **kwargs):
        settings, key = self._find_settings(key)
        fmt = settings.get_value(key).get_type_string()
        return settings.set_value(key, GLib.Variant(fmt, value), *args, **kwargs)


_THEME_VARIANT_RE = re.compile(r"^(?P<base>.+)(?P<sep>[-_ ])(?P<kind>dark|light)$", re.IGNORECASE)


def _gtk_theme_exists(name, variant=None):
    """Return whether GTK 3 can load this theme or theme variant."""
    filename = "gtk-%s.css" % variant if variant else "gtk.css"
    resource = "/org/gtk/libgtk/theme/%s/%s" % (name, filename)
    try:
        Gio.resources_get_info(resource, Gio.ResourceLookupFlags.NONE)
        return True
    except GLib.Error:
        pass

    dirs = [
        os.path.join(GLib.get_user_data_dir(), "themes"),
        os.path.join(GLib.get_home_dir(), ".themes"),
    ]
    dirs += [os.path.join(d, "themes") for d in GLib.get_system_data_dirs()]
    minor = Gtk.get_minor_version()
    minor += minor % 2
    versions = ["gtk-3.%d" % v for v in range(minor, 12, -2)] + ["gtk-3.0"]
    for d in dirs:
        for version in versions:
            if os.path.exists(os.path.join(d, name, version, filename)):
                return True
    return False


def _gtk_theme_for_scheme(name, prefer_dark):
    """
    Pick the light or dark member of a GTK theme family. Themes named like
    Adwaita-dark or adw-gtk3-dark stay dark whatever prefer-dark is set to,
    so the theme name itself has to change.
    """
    if not name:
        return name

    if name in ("HighContrast", "HighContrastInverse"):
        return "HighContrastInverse" if prefer_dark else "HighContrast"

    match = _THEME_VARIANT_RE.match(name)
    if match:
        base, sep = match.group("base"), match.group("sep")
        is_dark = match.group("kind").lower() == "dark"
    else:
        base, sep, is_dark = name, "-", False

    def find(kind):
        for suffix in (kind, kind.capitalize(), kind.upper()):
            candidate = base + sep + suffix
            if _gtk_theme_exists(candidate):
                return candidate
        return None

    if prefer_dark:
        if is_dark or _gtk_theme_exists(name, "dark"):
            return name
        return find("dark") or name

    if not is_dark:
        return name
    if _gtk_theme_exists(base):
        return base
    return find("light") or name


class vmmConfig:
    CONSOLE_SCALE_NEVER = 0
    CONSOLE_SCALE_FULLSCREEN = 1
    CONSOLE_SCALE_ALWAYS = 2

    _instance = None

    @classmethod
    def get_instance(cls, *args, **kwargs):
        if not cls._instance:
            cls._instance = vmmConfig(*args, **kwargs)
        return cls._instance

    @classmethod
    def is_initialized(cls):
        return bool(cls._instance)

    def __init__(self, BuildConfig, CLITestOptions):
        self.appname = "virt-manager"
        self.appversion = BuildConfig.version
        self.conf_dir = "/io/github/l3337/%s/" % self.appname
        self.ui_dir = BuildConfig.ui_dir

        self.conf = _SettingsWrapper(
            "io.github.l3337.virt-manager", CLITestOptions.gsettings_keyfile
        )

        self.CLITestOptions = CLITestOptions
        if self.CLITestOptions.xmleditor_enabled:
            self.set_xmleditor_enabled(True)
        if self.CLITestOptions.enable_libguestfs:
            self.set_libguestfs_inspect_vms(True)
        if self.CLITestOptions.disable_libguestfs:
            self.set_libguestfs_inspect_vms(False)

        # We don't create it straight away, since we don't want
        # to block the app pending user authorization to access
        # the keyring
        self._keyring = None

        self.default_graphics_from_config = BuildConfig.default_graphics
        self.default_hvs = BuildConfig.default_hvs

        self.default_storage_format_from_config = "qcow2"
        self.default_console_resizeguest = 0

        self._objects = []
        self.color_insensitive = None
        self._color_scheme_proxy = None
        self._color_scheme_settings = None
        self._color_scheme = None
        self._desktop_theme = None
        self._desktop_prefer_dark = False
        self._applying_theme = False
        self._theme_pinned = False
        self._init_color_scheme()
        self._init_css(BuildConfig)

    def _style_css_path(self, BuildConfig):
        if BuildConfig.running_from_srcdir:
            return os.path.join(BuildConfig.icon_dir, "style.css")
        # Installed icon_dir is <pkgdatadir>/icons; style.css sits beside it.
        return os.path.join(os.path.dirname(BuildConfig.icon_dir), "style.css")

    def _init_css(self, BuildConfig):
        from gi.repository import Gdk

        screen = Gdk.Screen.get_default()

        css_provider = Gtk.CssProvider()
        css_path = self._style_css_path(BuildConfig)
        try:
            css_provider.load_from_path(css_path)
        except Exception as exc:  # pragma: no cover
            log.debug("Failed to load %s: %s", css_path, exc)
            return

        context = Gtk.StyleContext()
        context.add_provider_for_screen(screen, css_provider, Gtk.STYLE_PROVIDER_PRIORITY_USER)

        found, color = context.lookup_color("insensitive_fg_color")
        if not found:  # pragma: no cover
            log.debug("Didn't find insensitive_fg_color in theme")
            return
        self.color_insensitive = color.to_string()

    def _init_color_scheme(self):
        # GTK 3 does not follow the desktop color-scheme by itself. A stale
        # gtk-application-prefer-dark-theme in settings.ini or a dark GTK
        # theme name can also keep the app dark after the desktop switches
        # to the light style.
        if self.CLITestOptions.gsettings_keyfile or os.environ.get("GTK_THEME"):
            return
        settings = Gtk.Settings.get_default()
        if settings is None:
            return
        self._desktop_theme = settings.get_property("gtk-theme-name")
        self._desktop_prefer_dark = settings.get_property("gtk-application-prefer-dark-theme")

        try:
            self._color_scheme_proxy = Gio.DBusProxy.new_for_bus_sync(
                Gio.BusType.SESSION,
                Gio.DBusProxyFlags.DO_NOT_LOAD_PROPERTIES,
                None,
                "org.freedesktop.portal.Desktop",
                "/org/freedesktop/portal/desktop",
                "org.freedesktop.portal.Settings",
                None,
            )
            self._color_scheme_proxy.connect("g-signal", self._color_scheme_signal_cb)
        except Exception:
            log.debug("Could not watch the desktop color scheme", exc_info=True)

        source = Gio.SettingsSchemaSource.get_default()
        schema = source.lookup("org.gnome.desktop.interface", True) if source else None
        if schema and schema.has_key("color-scheme"):
            self._color_scheme_settings = Gio.Settings.new("org.gnome.desktop.interface")
            self._color_scheme_settings.connect(
                "changed::color-scheme", self._gsettings_color_scheme_cb
            )
            if schema.has_key("gtk-theme"):
                self._color_scheme_settings.connect(
                    "changed::gtk-theme", self._gsettings_gtk_theme_cb
                )

        settings.connect("notify::gtk-theme-name", self._gtk_theme_name_changed_cb)
        self._apply_color_scheme(self._read_color_scheme())

    def _read_color_scheme(self):
        if self._color_scheme_proxy:
            try:
                value = self._color_scheme_proxy.call_sync(
                    "Read",
                    GLib.Variant("(ss)", ("org.freedesktop.appearance", "color-scheme")),
                    Gio.DBusCallFlags.NONE,
                    2000,
                    None,
                )
                return self._unwrap_color_scheme(value)
            except Exception:
                log.debug("Could not read the portal color scheme", exc_info=True)
        if self._color_scheme_settings:
            return self._color_scheme_settings.get_string("color-scheme")
        return None

    def _unwrap_color_scheme(self, value):
        while isinstance(value, GLib.Variant):
            value = value.unpack()
        if isinstance(value, (list, tuple)) and len(value) == 1:
            return self._unwrap_color_scheme(value[0])
        return value

    def _desktop_default_is_light(self):
        # GNOME's Default style is reported as "no preference" and is light.
        desktop = os.environ.get("XDG_CURRENT_DESKTOP", "")
        desktop += ":" + os.environ.get("XDG_SESSION_DESKTOP", "")
        names = [name.lower() for name in desktop.split(":")]
        return any(name in ("gnome", "gnome-classic", "gnome-flashback", "unity") for name in names)

    def _apply_color_scheme(self, scheme):
        scheme = self._unwrap_color_scheme(scheme)
        self._color_scheme = scheme
        settings = Gtk.Settings.get_default()
        if settings is None or self._desktop_theme is None:
            return

        if scheme in (1, "prefer-dark"):
            prefer_dark = True
        elif scheme in (2, "prefer-light"):
            prefer_dark = False
        elif scheme in (0, "default") and self._desktop_default_is_light():
            prefer_dark = False
        else:
            self._set_gtk_theme(settings, self._desktop_theme, self._desktop_prefer_dark)
            return

        theme = _gtk_theme_for_scheme(self._desktop_theme, prefer_dark)
        self._set_gtk_theme(settings, theme, prefer_dark)
        log.debug("Applied color scheme %s, theme=%s, prefer-dark=%s", scheme, theme, prefer_dark)

    def _set_gtk_theme(self, settings, theme, prefer_dark):
        self._applying_theme = True
        try:
            if settings.get_property("gtk-theme-name") != theme:
                settings.set_property("gtk-theme-name", theme)
                self._theme_pinned = True
            if settings.get_property("gtk-application-prefer-dark-theme") != prefer_dark:
                settings.set_property("gtk-application-prefer-dark-theme", prefer_dark)
        finally:
            self._applying_theme = False

        if self.color_insensitive is not None:
            found, color = Gtk.StyleContext().lookup_color("insensitive_fg_color")
            if found:
                self.color_insensitive = color.to_string()

    def _desktop_theme_changed(self, theme):
        if not theme or theme == self._desktop_theme:
            return
        self._desktop_theme = theme
        self._apply_color_scheme(self._color_scheme)

    def _gtk_theme_name_changed_cb(self, settings, pspec):
        ignore = pspec
        if not self._applying_theme:
            self._desktop_theme_changed(settings.get_property("gtk-theme-name"))

    def _color_scheme_signal_cb(self, proxy, sender, signal, params):
        ignore = proxy
        ignore = sender
        if signal != "SettingChanged":
            return
        namespace, key, value = params.unpack()
        if namespace == "org.freedesktop.appearance" and key == "color-scheme":
            self._apply_color_scheme(value)
        elif namespace == "org.gnome.desktop.interface" and key == "gtk-theme":
            self._external_gtk_theme_changed(self._unwrap_color_scheme(value))

    def _gsettings_color_scheme_cb(self, settings, key):
        ignore = key
        self._apply_color_scheme(settings.get_string("color-scheme"))

    def _gsettings_gtk_theme_cb(self, settings, key):
        ignore = key
        self._external_gtk_theme_changed(settings.get_string("gtk-theme"))

    def _external_gtk_theme_changed(self, theme):
        # Once this app sets gtk-theme-name, GTK stops forwarding desktop
        # changes, so follow the desktop setting directly from then on.
        if not self._theme_pinned:
            return
        if self._desktop_theme in ("HighContrast", "HighContrastInverse"):
            return
        self._desktop_theme_changed(theme)

    # General app wide helpers (gsettings agnostic)

    def get_appname(self):
        return self.appname

    def get_appversion(self):
        return self.appversion

    def get_ui_dir(self):
        return self.ui_dir

    def inspection_supported(self):
        if not vmmInspection.libguestfs_installed():
            return False  # pragma: no cover
        return self.get_libguestfs_inspect_vms()

    def remove_notifier(self, h):
        self.conf.notify_remove(h)

    # Used for debugging reference leaks, we keep track of all objects
    # come and go so we can do a leak report at app shutdown
    def add_object(self, obj):
        self._objects.append(obj)

    def remove_object(self, obj):
        self._objects.remove(obj)

    def get_objects(self):
        return self._objects[:]

    #####################################
    # Wrappers for setting per-VM value #
    #####################################

    def _make_pervm_key(self, uuid, key):
        return "/vms/%s%s" % (uuid.replace("-", ""), key)

    def listen_pervm(self, uuid, key, *args, **kwargs):
        key = self._make_pervm_key(uuid, key)
        self.conf.make_vm_settings(key)
        return self.conf.notify_add(key, *args, **kwargs)

    def set_pervm(self, uuid, key, *args, **kwargs):
        key = self._make_pervm_key(uuid, key)
        self.conf.make_vm_settings(key)
        ret = self.conf.set(key, *args, **kwargs)
        return ret

    def get_pervm(self, uuid, key):
        key = self._make_pervm_key(uuid, key)
        self.conf.make_vm_settings(key)
        return self.conf.get(key)

    ########################################
    # Wrappers for setting per-conn values #
    ########################################

    def _make_perconn_key(self, uri, key):
        return "/conns/%s%s" % (uri.replace("/", ""), key)

    def listen_perconn(self, uri, key, *args, **kwargs):
        key = self._make_perconn_key(uri, key)
        self.conf.make_conn_settings(key)
        return self.conf.notify_add(key, *args, **kwargs)

    def set_perconn(self, uri, key, *args, **kwargs):
        key = self._make_perconn_key(uri, key)
        self.conf.make_conn_settings(key)
        ret = self.conf.set(key, *args, **kwargs)
        return ret

    def get_perconn(self, uri, key):
        key = self._make_perconn_key(uri, key)
        self.conf.make_conn_settings(key)
        return self.conf.get(key)

    ###################
    # General helpers #
    ###################

    # Manager stats view preferences
    def is_vmlist_guest_cpu_usage_visible(self):
        return self.conf.get("/vmlist-fields/cpu-usage")

    def is_vmlist_host_cpu_usage_visible(self):
        return self.conf.get("/vmlist-fields/host-cpu-usage")

    def is_vmlist_memory_usage_visible(self):
        return self.conf.get("/vmlist-fields/memory-usage")

    def is_vmlist_disk_io_visible(self):
        return self.conf.get("/vmlist-fields/disk-usage")

    def is_vmlist_network_traffic_visible(self):
        return self.conf.get("/vmlist-fields/network-traffic")

    def set_vmlist_guest_cpu_usage_visible(self, state):
        self.conf.set("/vmlist-fields/cpu-usage", state)

    def set_vmlist_host_cpu_usage_visible(self, state):
        self.conf.set("/vmlist-fields/host-cpu-usage", state)

    def set_vmlist_memory_usage_visible(self, state):
        self.conf.set("/vmlist-fields/memory-usage", state)

    def set_vmlist_disk_io_visible(self, state):
        self.conf.set("/vmlist-fields/disk-usage", state)

    def set_vmlist_network_traffic_visible(self, state):
        self.conf.set("/vmlist-fields/network-traffic", state)

    def on_vmlist_guest_cpu_usage_visible_changed(self, cb):
        return self.conf.notify_add("/vmlist-fields/cpu-usage", cb)

    def on_vmlist_host_cpu_usage_visible_changed(self, cb):
        return self.conf.notify_add("/vmlist-fields/host-cpu-usage", cb)

    def on_vmlist_memory_usage_visible_changed(self, cb):
        return self.conf.notify_add("/vmlist-fields/memory-usage", cb)

    def on_vmlist_disk_io_visible_changed(self, cb):
        return self.conf.notify_add("/vmlist-fields/disk-usage", cb)

    def on_vmlist_network_traffic_visible_changed(self, cb):
        return self.conf.notify_add("/vmlist-fields/network-traffic", cb)

    # Keys preferences
    def get_keys_combination(self):
        ret = self.conf.get("/console/grab-keys")
        if not ret:
            # Left Control + Left Alt
            return "65507,65513"
        return ret

    def set_keys_combination(self, val):
        # Val have to be a list of integers
        val = ",".join([str(v) for v in val])
        self.conf.set("/console/grab-keys", val)

    def on_keys_combination_changed(self, cb):
        return self.conf.notify_add("/console/grab-keys", cb)

    # Confirmation preferences
    def get_confirm_forcepoweroff(self):
        return self.conf.get("/confirm/forcepoweroff")

    def get_confirm_poweroff(self):
        return self.conf.get("/confirm/poweroff")

    def get_confirm_pause(self):
        return self.conf.get("/confirm/pause")

    def get_confirm_removedev(self):
        return self.conf.get("/confirm/removedev")

    def get_confirm_unapplied(self):
        return self.conf.get("/confirm/unapplied-dev")

    def get_confirm_delstorage(self):
        return self.conf.get("/confirm/delete-storage")

    def set_confirm_forcepoweroff(self, val):
        self.conf.set("/confirm/forcepoweroff", val)

    def set_confirm_poweroff(self, val):
        self.conf.set("/confirm/poweroff", val)

    def set_confirm_pause(self, val):
        self.conf.set("/confirm/pause", val)

    def set_confirm_removedev(self, val):
        self.conf.set("/confirm/removedev", val)

    def set_confirm_unapplied(self, val):
        self.conf.set("/confirm/unapplied-dev", val)

    def set_confirm_delstorage(self, val):
        self.conf.set("/confirm/delete-storage", val)

    # System tray visibility
    def on_view_system_tray_changed(self, cb):
        return self.conf.notify_add("/system-tray", cb)

    def get_view_system_tray(self):
        return self.conf.get("/system-tray")

    def set_view_system_tray(self, val):
        self.conf.set("/system-tray", val)

    # XML editor enabled
    def on_xmleditor_enabled_changed(self, cb):
        return self.conf.notify_add("/xmleditor-enabled", cb)

    def get_xmleditor_enabled(self):
        return self.conf.get("/xmleditor-enabled")

    def set_xmleditor_enabled(self, val):
        self.conf.set("/xmleditor-enabled", val)

    # Libguestfs VM inspection
    def get_libguestfs_inspect_vms(self):
        return self.conf.get("/enable-libguestfs-vm-inspection")

    def set_libguestfs_inspect_vms(self, val):
        self.conf.set("/enable-libguestfs-vm-inspection", val)

    # Stats history and interval length
    def get_stats_history_length(self):
        return 120

    def get_stats_update_interval(self):
        if self.CLITestOptions.short_poll:
            return 0.1
        interval = self.conf.get("/stats/update-interval")
        return max(interval, 1)

    def set_stats_update_interval(self, interval):
        self.conf.set("/stats/update-interval", interval)

    def on_stats_update_interval_changed(self, cb):
        return self.conf.notify_add("/stats/update-interval", cb)

    # Disable/Enable different stats polling
    def get_stats_enable_cpu_poll(self):
        return self.conf.get("/stats/enable-cpu-poll")

    def get_stats_enable_disk_poll(self):
        return self.conf.get("/stats/enable-disk-poll")

    def get_stats_enable_net_poll(self):
        return self.conf.get("/stats/enable-net-poll")

    def get_stats_enable_memory_poll(self):
        return self.conf.get("/stats/enable-memory-poll")

    def set_stats_enable_cpu_poll(self, val):
        self.conf.set("/stats/enable-cpu-poll", val)

    def set_stats_enable_disk_poll(self, val):
        self.conf.set("/stats/enable-disk-poll", val)

    def set_stats_enable_net_poll(self, val):
        self.conf.set("/stats/enable-net-poll", val)

    def set_stats_enable_memory_poll(self, val):
        self.conf.set("/stats/enable-memory-poll", val)

    def on_stats_enable_cpu_poll_changed(self, cb, row=None):
        return self.conf.notify_add("/stats/enable-cpu-poll", cb, row)

    def on_stats_enable_disk_poll_changed(self, cb, row=None):
        return self.conf.notify_add("/stats/enable-disk-poll", cb, row)

    def on_stats_enable_net_poll_changed(self, cb, row=None):
        return self.conf.notify_add("/stats/enable-net-poll", cb, row)

    def on_stats_enable_memory_poll_changed(self, cb, row=None):
        return self.conf.notify_add("/stats/enable-memory-poll", cb, row)

    def get_console_scaling(self):
        return self.conf.get("/console/scaling")

    def set_console_scaling(self, pref):
        self.conf.set("/console/scaling", pref)

    def get_console_resizeguest(self):
        val = self.conf.get("/console/resize-guest")
        if val == -1:
            val = self.default_console_resizeguest
        return val

    def set_console_resizeguest(self, pref):
        self.conf.set("/console/resize-guest", pref)

    def get_auto_usbredir(self):
        return bool(self.conf.get("/console/auto-redirect"))

    def set_auto_usbredir(self, state):
        self.conf.set("/console/auto-redirect", state)

    def get_console_autoconnect(self):
        return bool(self.conf.get("/console/autoconnect"))

    def set_console_autoconnect(self, val):
        return self.conf.set("/console/autoconnect", val)

    # Show VM details toolbar
    def get_details_show_toolbar(self):
        res = self.conf.get("/details/show-toolbar")
        if res is None:
            res = True  # pragma: no cover
        return res

    def set_details_show_toolbar(self, state):
        self.conf.set("/details/show-toolbar", state)

    def get_details_toolbar_position(self):
        ret = self.conf.get("/details/toolbar-position")
        if ret not in ["top", "left", "right", "bottom"]:
            ret = "left"  # pragma: no cover
        return ret

    def set_details_toolbar_position(self, val):
        self.conf.set("/details/toolbar-position", val)

    def get_details_toolbar_side_labels(self):
        return bool(self.conf.get("/details/toolbar-side-labels"))

    def set_details_toolbar_side_labels(self, val):
        self.conf.set("/details/toolbar-side-labels", bool(val))

    def get_details_contrast_toolbar(self):
        return bool(self.conf.get("/details/contrast-toolbar"))

    def set_details_contrast_toolbar(self, val):
        self.conf.set("/details/contrast-toolbar", bool(val))

    def get_details_guest_display_border(self):
        return bool(self.conf.get("/details/guest-display-border"))

    def set_details_guest_display_border(self, val):
        self.conf.set("/details/guest-display-border", bool(val))

    def get_details_show_disk_activity_light(self):
        return bool(self.conf.get("/details/show-disk-activity-light"))

    def set_details_show_disk_activity_light(self, val):
        self.conf.set("/details/show-disk-activity-light", bool(val))

    def get_details_show_network_activity_light(self):
        return bool(self.conf.get("/details/show-network-activity-light"))

    def set_details_show_network_activity_light(self, val):
        self.conf.set("/details/show-network-activity-light", bool(val))

    def get_details_menu_style(self):
        ret = self.conf.get("/details/menu-style")
        if ret not in ["hamburger", "classic"]:
            ret = "hamburger"  # pragma: no cover
        return ret

    def set_details_menu_style(self, val):
        self.conf.set("/details/menu-style", val)

    def on_details_layout_changed(self, cb):
        handles = []
        for key in [
            "/details/show-toolbar",
            "/details/toolbar-position",
            "/details/toolbar-side-labels",
            "/details/contrast-toolbar",
            "/details/guest-display-border",
            "/details/show-disk-activity-light",
            "/details/show-network-activity-light",
            "/details/menu-style",
        ]:
            handles.append(self.conf.notify_add(key, cb))
        return handles

    # New VM preferences
    def get_graphics_type(self, raw=False):
        ret = self.conf.get("/new-vm/graphics-type")
        if ret not in ["system", "vnc", "spice"]:
            ret = "system"  # pragma: no cover
        if ret == "system" and not raw:
            return self.default_graphics_from_config
        return ret

    def set_graphics_type(self, gtype):
        self.conf.set("/new-vm/graphics-type", gtype.lower())

    def get_default_storage_format(self, raw=False):
        ret = self.conf.get("/new-vm/storage-format")
        if ret not in ["default", "raw", "qcow2"]:
            ret = "default"  # pragma: no cover
        if ret == "default" and not raw:
            return self.default_storage_format_from_config
        return ret

    def set_storage_format(self, typ):
        self.conf.set("/new-vm/storage-format", typ.lower())

    def get_default_cpu_setting(self):
        ret = self.conf.get("/new-vm/cpu-default")

        if ret not in DomainCpu.SPECIAL_MODES:
            ret = DomainCpu.SPECIAL_MODE_APP_DEFAULT  # pragma: no cover
        return ret

    def set_default_cpu_setting(self, val):
        self.conf.set("/new-vm/cpu-default", val.lower())

    def get_default_firmware_setting(self):
        ret = self.conf.get("/new-vm/firmware")
        if ret not in ["default", "uefi"]:
            ret = "default"  # pragma: no cover
        return ret

    def set_firmware_setting(self, val):
        self.conf.set("/new-vm/firmware", val.lower())

    # URL/Media path history
    def _url_add_helper(self, gsettings_path, url):
        maxlength = 10
        urls = self.conf.get(gsettings_path) or []

        if urls.count(url) == 0 and len(url) > 0 and not url.isspace():
            # The url isn't already in the list, so add it
            urls.insert(0, url)
            if len(urls) > maxlength:
                del urls[len(urls) - 1]  # pragma: no cover
            self.conf.set(gsettings_path, urls)

    def add_container_url(self, url):
        self._url_add_helper("/urls/containers", url)

    def get_container_urls(self):
        return self.conf.get("/urls/containers") or []

    def add_media_url(self, url):
        self._url_add_helper("/urls/urls", url)

    def get_media_urls(self):
        return self.conf.get("/urls/urls") or []

    def add_iso_path(self, path):
        self._url_add_helper("/urls/isos", path)

    def get_iso_paths(self):
        return self.conf.get("/urls/isos") or []

    def on_iso_paths_changed(self, cb):
        return self.conf.notify_add("/urls/isos", cb)

    # Whether to ask about fixing path permissions
    def add_perms_fix_ignore(self, pathlist):
        current_list = self.get_perms_fix_ignore() or []
        for path in pathlist:
            if path in current_list:
                continue  # pragma: no cover
            current_list.append(path)
        self.conf.set("/paths/perms-fix-ignore", current_list)

    def get_perms_fix_ignore(self):
        return self.conf.get("/paths/perms-fix-ignore")

    def get_easy_mode_disk_folder(self):
        return self.conf.get("/paths/easy-mode-disk-folder")

    def set_easy_mode_disk_folder(self, folder):
        self.conf.set("/paths/easy-mode-disk-folder", folder or "")

    def get_easy_mode_games_folder(self):
        return self.conf.get("/paths/easy-mode-games-folder")

    def set_easy_mode_games_folder(self, folder):
        self.conf.set("/paths/easy-mode-games-folder", folder or "")

    # Manager view connection list
    def get_conn_uris(self):
        return self.conf.get("/connections/uris") or []

    def add_conn_uri(self, uri):
        uris = self.get_conn_uris()
        if uri not in uris:
            uris.insert(len(uris) - 1, uri)
            self.conf.set("/connections/uris", uris)

    def remove_conn_uri(self, uri):
        uris = self.get_conn_uris()
        if uri in uris:
            uris.remove(uri)
            self.conf.set("/connections/uris", uris)

        if self.get_conn_autoconnect(uri):
            uris = self.conf.get("/connections/autoconnect")
            uris.remove(uri)
            self.conf.set("/connections/autoconnect", uris)

    # Manager default window size
    def get_manager_window_size(self):
        w = self.conf.get("/manager-window-width")
        h = self.conf.get("/manager-window-height")
        return (w, h)

    def set_manager_window_size(self, w, h):
        self.conf.set("/manager-window-width", w)
        self.conf.set("/manager-window-height", h)

    # URI autoconnect
    def get_conn_autoconnect(self, uri):
        uris = self.conf.get("/connections/autoconnect")
        return (uris is not None) and (uri in uris)

    def set_conn_autoconnect(self, uri, val):
        uris = self.conf.get("/connections/autoconnect") or []
        if not val and uri in uris:
            uris.remove(uri)
        elif val and uri not in uris:
            uris.append(uri)

        self.conf.set("/connections/autoconnect", uris)

    # Default directory location dealings
    def get_default_directory(self, gsettings_key):
        path = self.conf.get("/paths/%s-default" % gsettings_key)
        log.debug("directory for gsettings_key=%s returning=%s", gsettings_key, path)
        return path

    def set_default_directory(self, gsettings_key, folder):
        if not folder or folder.startswith("/dev"):
            return  # pragma: no cover
        log.debug("saving directory for gsettings_key=%s to %s", gsettings_key, folder)
        self.conf.set("/paths/%s-default" % gsettings_key, folder)

    def get_screenshot_directory(self):
        path = self.get_default_directory("screenshot")
        if path and os.path.isdir(path) and os.access(path, os.R_OK):
            return path
        return self._default_screenshot_directory()

    def _default_screenshot_directory(self):
        pictures = GLib.get_user_special_dir(GLib.UserDirectory.DIRECTORY_PICTURES)
        if not pictures:
            pictures = os.path.expanduser("~/Pictures")
        folder = os.path.join(pictures, "Screenshots")
        try:
            os.makedirs(folder, exist_ok=True)
        except OSError as exc:  # pragma: no cover
            log.debug("Could not create screenshot folder %s: %s", folder, exc)
            if os.path.isdir(pictures) and os.access(pictures, os.R_OK):
                return pictures
            return os.path.expanduser("~")
        return folder
