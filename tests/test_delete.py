# Copyright (C) 2026
#
# This work is licensed under the GNU GPLv2 or later.
# See the COPYING file in the top-level directory.

import tempfile


_MB = 1024 * 1024
_GB = 1024 * 1024 * 1024
_TB = 1024 * 1024 * 1024 * 1024


class _FakeConn:
    def __init__(self, remote=False):
        self._remote = remote

    def is_remote(self):
        return self._remote


class _FakeVolXML:
    def __init__(self, allocation=None, capacity=None):
        self.allocation = allocation
        self.capacity = capacity


class _FakeVol:
    def __init__(self, allocation=None, capacity=None):
        self._xml = _FakeVolXML(allocation, capacity)

    def get_xmlobj(self):
        return self._xml


def _delete_helpers():
    import gi

    gi.require_version("Gtk", "3.0")
    gi.require_version("Gdk", "3.0")
    from virtManager import config as _config
    from virtManager import delete as delete_mod

    ignore = _config
    return delete_mod


def test_pretty_file_size_units():
    pretty = _delete_helpers()._pretty_file_size
    assert pretty(None) == ""
    assert pretty(-1) == ""
    assert pretty(0) == "0.00 MB"
    assert pretty(3) == "< 0.01 MB"
    assert pretty(512 * _MB) == "512.00 MB"
    assert pretty(_GB - 1) == "1024.00 MB"
    assert pretty(_GB) == "1.00 GB"
    assert pretty(int(1.5 * _GB)) == "1.50 GB"
    assert pretty(_TB - 1) == "1024.00 GB"
    assert pretty(_TB) == "1.00 TB"
    assert pretty(2 * _TB) == "2.00 TB"


def test_local_sizes_distinguish_sparse_files():
    delete_mod = _delete_helpers()
    with tempfile.NamedTemporaryFile() as tmp:
        tmp.write(b"abcd")
        tmp.flush()
        allocated = delete_mod._local_allocated_size_bytes(tmp.name)
        real = delete_mod._local_real_size_bytes(tmp.name)
        assert allocated == 4
        assert real is not None
        assert real >= 4

    with tempfile.NamedTemporaryFile() as tmp:
        tmp.truncate(50 * _MB)
        tmp.flush()
        allocated = delete_mod._local_allocated_size_bytes(tmp.name)
        real = delete_mod._local_real_size_bytes(tmp.name)
        assert allocated == 50 * _MB
        assert real is not None
        assert real < allocated

    missing = "/no/such/virt-manager-delete-size"
    assert delete_mod._local_real_size_bytes(missing) is None
    assert delete_mod._local_allocated_size_bytes(missing) is None
    assert delete_mod._local_real_size_bytes(tempfile.gettempdir()) is None
    assert delete_mod._local_allocated_size_bytes(tempfile.gettempdir()) is None


def test_storage_sizes_use_real_usage_and_volume_capacity():
    delete_mod = _delete_helpers()
    with tempfile.NamedTemporaryFile() as tmp:
        tmp.truncate(50 * _MB)
        tmp.flush()
        vol = _FakeVol(allocation=50, capacity=100 * _MB)
        real, allocated = delete_mod._storage_sizes(_FakeConn(), vol, tmp.name)
        assert allocated == 100 * _MB
        assert real is not None
        assert real < 50 * _MB

        real, allocated = delete_mod._storage_sizes(_FakeConn(), None, tmp.name)
        assert allocated == 50 * _MB
        assert real is not None
        assert real < allocated

    missing = "/no/such/virt-manager-delete-size"
    vol = _FakeVol(allocation=50000, capacity=1000000)
    assert delete_mod._storage_sizes(_FakeConn(), vol, missing) == (50000, 1000000)
    assert delete_mod._storage_sizes(_FakeConn(remote=True), vol, missing) == (50000, 1000000)
    assert delete_mod._storage_sizes(_FakeConn(), None, missing) == (None, None)
    assert delete_mod._volume_real_size_bytes(_FakeVol(allocation=None, capacity=42)) == 42
    assert delete_mod._volume_allocated_size_bytes(_FakeVol(allocation=7, capacity=None)) == 7
    assert delete_mod._volume_real_size_bytes(_FakeVol(allocation=None, capacity=None)) is None
    assert delete_mod._volume_allocated_size_bytes(_FakeVol(allocation=None, capacity=None)) is None
