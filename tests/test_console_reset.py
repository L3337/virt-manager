# Copyright (C) 2026
#
# This work is licensed under the GNU GPLv2 or later.
# See the COPYING file in the top-level directory.

import builtins
import os
import xml.etree.ElementTree as ET


if not hasattr(builtins, "_"):
    builtins._ = lambda message: message


def _vmwindow_ui_path():
    return os.path.join(os.path.dirname(os.path.dirname(__file__)), "ui", "vmwindow.ui")


def _console_pages():
    import gi

    gi.require_version("Gtk", "3.0")
    gi.require_version("Gdk", "3.0")
    from virtManager import config as _config
    from virtManager.details.console import vmmConsolePages

    ignore = _config
    return vmmConsolePages


class _FakeConsolePages:
    def __init__(self, viewer_visible=True):
        self.viewer_visible = viewer_visible
        self.closed = False
        self.reconnected = False

    def _viewer_is_visible(self):
        return self.viewer_visible

    def _close_viewer(self):
        self.closed = True

    def _toggle_first_console_menu_item(self):
        self.reconnected = True


def test_reset_viewer_menu_item_follows_consoles():
    tree = ET.parse(_vmwindow_ui_path())
    view_menu = tree.find(".//object[@id='view2_menu']")
    assert view_menu is not None

    ids = [child.find("object").get("id") for child in view_menu.findall("child")]
    assert ids[-2:] == [
        "details-menu-view-console-list",
        "details-menu-view-reset-viewer",
    ]

    reset = view_menu.find(".//object[@id='details-menu-view-reset-viewer']")
    labels = [prop.text for prop in reset.findall("property") if prop.get("name") == "label"]
    assert labels == ["_Reset Viewer"]
    handlers = [
        signal.get("handler")
        for signal in reset.findall("signal")
        if signal.get("name") == "activate"
    ]
    assert handlers == ["on_details_menu_view_reset_viewer_activate"]


def test_reset_viewer_closes_and_reconnects_graphical_console():
    pages = _FakeConsolePages(viewer_visible=True)
    _console_pages().vmwindow_reset_viewer(pages)
    assert pages.closed
    assert pages.reconnected


def test_reset_viewer_leaves_serial_console_alone():
    pages = _FakeConsolePages(viewer_visible=False)
    _console_pages().vmwindow_reset_viewer(pages)
    assert not pages.closed
    assert not pages.reconnected
