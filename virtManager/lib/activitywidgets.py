# Copyright (C) 2026
#
# This work is licensed under the GNU GPLv2 or later.
# See the COPYING file in the top-level directory.

import math

from gi.repository import Gdk
from gi.repository import GLib
from gi.repository import Gtk


_ICON_SIZE = 16
_DISK_ICON = "vm_activity_disk-symbolic"
_NETWORK_ICON = "vm_activity_network-symbolic"


def _theme_rgba(widget, name, fallback):
    found, color = widget.get_style_context().lookup_color(name)
    if found:
        return color
    return fallback


def _icon_surface(widget, name, color):
    # Load at the window scale. A 16px pixbuf painted on a scaled display is
    # stretched by cairo and looks blurry next to the other toolbar icons.
    scale = widget.get_scale_factor()
    theme = Gtk.IconTheme.get_default()
    flags = Gtk.IconLookupFlags.FORCE_SIZE | Gtk.IconLookupFlags.FORCE_SYMBOLIC
    info = theme.lookup_icon_for_scale(name, _ICON_SIZE, scale, flags)
    if info is None:
        return None
    try:
        pixbuf, _was_symbolic = info.load_symbolic(color, None, None, None)
    except GLib.Error:
        return None
    return Gdk.cairo_surface_create_from_pixbuf(pixbuf, scale, widget.get_window())


class VMMActivityMeter(Gtk.DrawingArea):
    """
    Disk or network icon with independent inbound and outbound activity lights.
    """

    KIND_DISK = "disk"
    KIND_NETWORK = "network"

    def __init__(self, kind):
        Gtk.DrawingArea.__init__(self)
        self._kind = kind
        self._in_active = False
        self._out_active = False
        self.set_size_request(22, 26)
        self.set_halign(Gtk.Align.CENTER)
        self.set_valign(Gtk.Align.CENTER)
        self.connect("draw", self._draw)
        self.connect("style-updated", self._style_updated)
        self.connect("notify::scale-factor", self._scale_factor_changed)
        self.get_style_context().add_class("vmm-activity-meter")

    def set_activity(self, in_active, out_active):
        in_active = bool(in_active)
        out_active = bool(out_active)
        if in_active == self._in_active and out_active == self._out_active:
            return False
        self._in_active = in_active
        self._out_active = out_active
        self.queue_draw()
        return True

    def _style_updated(self, widget):
        widget.queue_draw()

    def _scale_factor_changed(self, widget, _pspec):
        widget.queue_draw()

    def _draw(self, widget, cr):
        ignore = widget
        alloc = self.get_allocation()
        width = alloc.width
        height = alloc.height
        fg = self.get_style_context().get_color(Gtk.StateFlags.NORMAL)
        if fg.alpha == 0:
            fg = _theme_rgba(self, "theme_fg_color", Gdk.RGBA(0.18, 0.20, 0.21, 1))
        idle = Gdk.RGBA(fg.red, fg.green, fg.blue, 0.28)
        inbound = _theme_rgba(self, "success_color", Gdk.RGBA(0.20, 0.82, 0.48, 1))
        outbound = _theme_rgba(self, "error_color", Gdk.RGBA(0.88, 0.11, 0.14, 1))

        icon_name = _DISK_ICON if self._kind == self.KIND_DISK else _NETWORK_ICON
        surface = _icon_surface(self, icon_name, fg)
        if surface is not None:
            scale = self.get_scale_factor()
            x = round(((width - _ICON_SIZE) / 2.0) * scale) / scale
            y = round(1.0 * scale) / scale
            cr.set_source_surface(surface, x, y)
            cr.paint()
        else:
            cr.save()
            cr.translate((width - _ICON_SIZE) / 2.0, 1.0)
            cr.set_source_rgb(fg.red, fg.green, fg.blue)
            if self._kind == self.KIND_DISK:
                self._draw_disk(cr)
            else:
                self._draw_network(cr)
            cr.restore()

        led_y = height - 3.4
        self._draw_led(cr, 5.2, led_y, inbound if self._in_active else idle, fg)
        self._draw_led(cr, width - 5.2, led_y, outbound if self._out_active else idle, fg)
        return False

    def _draw_disk(self, cr):
        cr.set_line_width(1.4)
        cr.rectangle(2.2, 1.4, 11.6, 13.2)
        cr.stroke()
        cr.arc(8.6, 7.0, 3.1, 0, 2 * math.pi)
        cr.stroke()
        cr.arc(8.6, 7.0, 1.15, 0, 2 * math.pi)
        cr.fill()

    def _draw_network(self, cr):
        cr.rectangle(5.4, 1.2, 5.2, 3.4)
        cr.fill()
        cr.rectangle(1.2, 10.4, 4.6, 4.0)
        cr.fill()
        cr.rectangle(10.2, 10.4, 4.6, 4.0)
        cr.fill()
        cr.set_line_width(1.4)
        cr.move_to(8.0, 4.6)
        cr.line_to(8.0, 7.2)
        cr.move_to(3.5, 7.2)
        cr.line_to(12.5, 7.2)
        cr.move_to(3.5, 7.2)
        cr.line_to(3.5, 10.4)
        cr.move_to(12.5, 7.2)
        cr.line_to(12.5, 10.4)
        cr.stroke()

    def _draw_led(self, cr, x, y, color, fg):
        cr.set_source_rgba(color.red, color.green, color.blue, color.alpha)
        cr.arc(x, y, 2.3, 0, 2 * math.pi)
        cr.fill()
        cr.set_source_rgba(fg.red, fg.green, fg.blue, 0.35)
        cr.set_line_width(0.8)
        cr.arc(x, y, 2.3, 0, 2 * math.pi)
        cr.stroke()
