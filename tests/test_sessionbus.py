# Copyright (C) 2026
#
# This work is licensed under the GNU GPLv2 or later.
# See the COPYING file in the top-level directory.

import builtins

import pytest

from virtManager.lib import sessionbus


if not hasattr(builtins, "_"):
    builtins._ = lambda message: message


_DBUS_LAUNCH_ERROR = (
    "g-exec-error-quark: Failed to execute child process "
    "“dbus-launch” (No such file or directory) (8)"
)


def test_detects_dbus_launch_error():
    assert sessionbus.is_session_bus_error(Exception(_DBUS_LAUNCH_ERROR))
    autolaunch = "Error auto-launching: Failed to execute child process dbus-launch"
    assert sessionbus.is_session_bus_error(Exception(autolaunch))


def test_detects_session_bus_error_text():
    nodisplay = "Cannot autolaunch D-Bus without X11 $DISPLAY"
    assert sessionbus.is_session_bus_error(Exception(nodisplay))
    assert sessionbus.is_session_bus_error(Exception("Could not connect to session bus"))


def test_ignores_unrelated_errors():
    assert not sessionbus.is_session_bus_error(Exception("Permission denied"))
    assert not sessionbus.is_session_bus_error(RuntimeError("can't open display"))
    assert not sessionbus.is_session_bus_error("")


def test_user_message_tells_user_not_to_use_sudo():
    msg = sessionbus.user_message()
    assert "session bus" in msg
    assert "sudo" in msg
    assert "dbus-x11" not in msg


def test_check_session_bus_raises_when_probe_fails(monkeypatch):
    monkeypatch.setattr(sessionbus, "probe_session_bus", lambda: _DBUS_LAUNCH_ERROR)
    with pytest.raises(sessionbus.SessionBusUnavailable) as exc:
        sessionbus.check_session_bus()
    assert sessionbus.user_message() == str(exc.value)
    assert "dbus-launch" in exc.value.details


def test_check_session_bus_succeeds_when_probe_succeeds(monkeypatch):
    monkeypatch.setattr(sessionbus, "probe_session_bus", lambda: None)
    sessionbus.check_session_bus()


def test_startup_error_parts_rewrites_session_bus_failures():
    exc = sessionbus.SessionBusUnavailable(_DBUS_LAUNCH_ERROR)
    msg, details = sessionbus.startup_error_parts(exc, "traceback text")
    assert msg == sessionbus.user_message()
    assert "dbus-launch" in details
    assert "traceback text" in details

    msg, details = sessionbus.startup_error_parts(Exception(_DBUS_LAUNCH_ERROR), "tb")
    assert msg == sessionbus.user_message()
    assert "dbus-launch" in details


def test_startup_error_parts_keeps_unrelated_failures():
    msg, details = sessionbus.startup_error_parts(RuntimeError("boom"), "tb")
    assert msg == "boom"
    assert details == "tb"


def test_console_error_message_rewrites_session_bus_failures():
    rewritten = sessionbus.console_error_message(Exception(_DBUS_LAUNCH_ERROR))
    assert rewritten == sessionbus.user_message()
    assert sessionbus.console_error_message(RuntimeError("viewer failed")) == "viewer failed"
