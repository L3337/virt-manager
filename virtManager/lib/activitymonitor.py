# Copyright (C) 2026
#
# This work is licensed under the GNU GPLv2 or later.
# See the COPYING file in the top-level directory.

import threading
import time

from virtinst import log

from ..baseclass import vmmGObject
from .activitysampler import IDLE_STATE
from .activitysampler import SAMPLE_INTERVAL_MS
from .activitysampler import ActivityHold
from .activitysampler import sample_connection_counters


class vmmActivityMonitor(vmmGObject):
    """
    Samples disk and network activity only while VM windows are visible.
    """

    _instance = None

    @classmethod
    def get_instance(cls):
        if cls._instance is None:
            cls._instance = vmmActivityMonitor()
        return cls._instance

    @classmethod
    def reset_instance(cls):
        if cls._instance not in (None, True):
            cls._instance.cleanup()
        cls._instance = None

    def __init__(self):
        vmmGObject.__init__(self)
        self._windows = []
        self._holds = {}
        self._timer_id = None
        self._sample_thread = None
        self._sample_lock = threading.Lock()
        self._pending = None
        self._list_stats_supported = {}
        self._clock = time.time

    def _cleanup(self):
        self._stop_timer()
        self._windows = []
        self._holds = {}
        self._pending = None

    def is_running(self):
        return self._timer_id is not None

    def visible_windows(self):
        return list(self._windows)

    def window_shown(self, window):
        if window in self._windows:
            return
        self._windows.append(window)
        self._holds.setdefault(id(window), ActivityHold())
        self._ensure_timer()
        self._apply_idle(window)

    def window_hidden(self, window):
        if window in self._windows:
            self._windows.remove(window)
        self._holds.pop(id(window), None)
        self._apply_idle(window)
        if not self._windows:
            self._stop_timer()

    def _ensure_timer(self):
        if self._timer_id is None:
            self._timer_id = self.timeout_add(SAMPLE_INTERVAL_MS, self._tick)

    def _stop_timer(self):
        if self._timer_id is not None:
            self.remove_gobject_timeout(self._timer_id)
            self._timer_id = None

    def _apply_idle(self, window):
        setter = getattr(window, "vmwindow_set_activity", None)
        if setter:
            setter(IDLE_STATE)

    def _tick(self):
        if not self._windows:
            self._timer_id = None
            return False

        self._flush_pending()
        self._refresh_held_states()
        self._start_sample()
        return True

    def _refresh_held_states(self):
        now = self._clock()
        for window in list(self._windows):
            hold = self._holds.get(id(window))
            if hold is None:
                continue
            window.vmwindow_set_activity(hold.state_at(now))

    def _start_sample(self):
        if self._sample_thread is not None and self._sample_thread.is_alive():
            return

        windows = [window for window in self._windows if window.vm and window.vm.is_active()]
        if not windows:
            return

        self._sample_thread = threading.Thread(
            target=self._sample_worker, args=(windows,), name="VM activity sample", daemon=True
        )
        self._sample_thread.start()

    def _sample_worker(self, windows):
        grouped = {}
        for window in windows:
            grouped.setdefault(window.vm.conn, []).append(window)

        samples = {}
        supported = dict(self._list_stats_supported)
        for conn, conn_windows in grouped.items():
            vms = []
            seen = set()
            for window in conn_windows:
                if window.vm in seen:
                    continue
                seen.add(window.vm)
                vms.append(window.vm)
            try:
                counters, supported_flag = sample_connection_counters(
                    conn, vms, supported.get(conn.get_uri(), True)
                )
            except Exception as err:  # pragma: no cover
                log.debug("Activity sample failed for %s: %s", conn.get_uri(), err)
                continue
            supported[conn.get_uri()] = supported_flag
            for window in conn_windows:
                samples[id(window)] = counters.get(window.vm)

        with self._sample_lock:
            self._pending = (samples, supported)
        self.idle_add(self._flush_pending)

    def _flush_pending(self):
        with self._sample_lock:
            pending = self._pending
            self._pending = None
        if not pending:
            return False

        samples, supported = pending
        self._list_stats_supported = supported
        now = self._clock()
        for window in list(self._windows):
            counters = samples.get(id(window), None)
            if id(window) not in samples:
                continue
            hold = self._holds.setdefault(id(window), ActivityHold())
            if counters is None or not window.vm or not window.vm.is_active():
                hold.reset()
                window.vmwindow_set_activity(IDLE_STATE)
                continue
            window.vmwindow_set_activity(hold.update(counters, now))
        return False
