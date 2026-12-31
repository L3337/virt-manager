# Copyright (C) 2026
#
# This work is licensed under the GNU GPLv2 or later.
# See the COPYING file in the top-level directory.

from gi.repository import Gio


class SessionBusUnavailable(RuntimeError):
    """
    Raised when the desktop session bus cannot be reached.
    """

    def __init__(self, details):
        RuntimeError.__init__(self, user_message())
        self.details = details or ""


def user_message():
    return _(
        "L3337 virt-manager could not connect to the desktop session bus. "
        "Start it from the desktop or a normal terminal, without sudo. "
        "Starting with sudo drops the session bus."
    )


def is_session_bus_error(err):
    text = str(err or "").lower()
    if not text:
        return False
    if "dbus-launch" in text:
        return True
    if "session bus" in text:
        return True
    if "d-bus" in text or "dbus" in text:
        return True
    return False


def probe_session_bus():
    """
    Return None if the session bus is available, otherwise the error text.
    """
    try:
        Gio.bus_get_sync(Gio.BusType.SESSION, None)
    except Exception as exc:
        return str(exc)
    return None


def check_session_bus():
    details = probe_session_bus()
    if details:
        raise SessionBusUnavailable(details)


def startup_error_parts(exc, traceback_text):
    """
    Return (message, details) for a startup failure.
    """
    if isinstance(exc, SessionBusUnavailable):
        details = exc.details or traceback_text
        if traceback_text and traceback_text not in details:
            details = details + "\n\n" + traceback_text
        return user_message(), details
    if is_session_bus_error(exc):
        details = str(exc)
        if traceback_text:
            details = details + "\n\n" + traceback_text
        return user_message(), details
    return str(exc), traceback_text


def console_error_message(exc):
    if isinstance(exc, SessionBusUnavailable) or is_session_bus_error(exc):
        return user_message()
    return str(exc)
