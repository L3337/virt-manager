# Copyright (C) 2026
#
# This work is licensed under the GNU GPLv2 or later.
# See the COPYING file in the top-level directory.

import builtins
import os

from tests.utils import TOPDIR


if not hasattr(builtins, "_"):
    builtins._ = lambda message: message

os.environ["GSETTINGS_SCHEMA_DIR"] = os.path.join(TOPDIR, "data")
os.environ.setdefault("GSETTINGS_BACKEND", "memory")


def _pause_helpers():
    import gi

    gi.require_version("Gtk", "3.0")
    gi.require_version("Gdk", "3.0")
    from virtManager import config as _config
    from virtManager.details.console import spice_paused_image_rect
    from virtManager.details.console import vnc_paused_image_rect

    ignore = _config
    return spice_paused_image_rect, vnc_paused_image_rect


def test_spice_pause_still_uses_logical_size_at_scale_2():
    spice_paused_image_rect, _vnc = _pause_helpers()

    # Host scale 2, guest framebuffer twice the logical widget: live SPICE
    # maps one guest pixel to one device pixel, so the still must fill the
    # 960x540 logical view instead of painting at 1920x1080.
    rect = spice_paused_image_rect(960, 540, 1920, 1080, True, 2)
    assert rect == (0.0, 0.0, 960.0, 540.0)

    rect = spice_paused_image_rect(960, 540, 1920, 1080, False, 2)
    assert rect == (0.0, 0.0, 960.0, 540.0)


def test_spice_pause_still_letterboxes_when_scaled():
    spice_paused_image_rect, _vnc = _pause_helpers()

    rect = spice_paused_image_rect(1000, 540, 1920, 1080, True, 2)
    assert rect[1] == 0.0
    assert rect[3] == 540.0
    assert abs(rect[2] - 960.0) < 0.01
    assert abs(rect[0] - 20.0) < 0.01


def test_vnc_pause_still_scales_to_widget_when_scaling_enabled():
    _spice, vnc_paused_image_rect = _pause_helpers()

    rect = vnc_paused_image_rect(960, 540, 1920, 1080, True)
    assert rect == (0.0, 0.0, 960.0, 540.0)

    rect = vnc_paused_image_rect(1000, 540, 1920, 1080, True)
    assert rect[1] == 0.0
    assert rect[3] == 540.0
    assert abs(rect[2] - 960.0) < 0.01
    assert abs(rect[0] - 20.0) < 0.01


def test_vnc_pause_still_keeps_native_logical_pixels_without_scaling():
    _spice, vnc_paused_image_rect = _pause_helpers()

    rect = vnc_paused_image_rect(1200, 800, 800, 600, False)
    assert rect == (200.0, 100.0, 800.0, 600.0)
