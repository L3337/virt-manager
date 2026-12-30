#!/usr/bin/env python3

"""
Move virt-manager translations into the renamed package data directory.

Stock virt-manager owns /usr/share/locale/*/LC_MESSAGES/virt-manager.mo, so a
side-by-side install cannot ship the same paths.
"""

import glob
import os
import shutil
import sys


def main():
    pkgdatadir = sys.argv[1]
    prefix = os.environ.get("MESON_INSTALL_DESTDIR_PREFIX")
    if not prefix:
        prefix = os.environ.get("MESON_INSTALL_PREFIX", "/usr")
        destdir = os.environ.get("MESON_INSTALL_DESTDIR", "")
        prefix = destdir + prefix

    src_root = os.path.join(prefix, "share", "locale")
    dst_root = os.path.join(prefix, "share", pkgdatadir, "locale")
    pattern = os.path.join(src_root, "*", "LC_MESSAGES", "virt-manager.mo")

    for src in glob.glob(pattern):
        lang = os.path.basename(os.path.dirname(os.path.dirname(src)))
        dst_dir = os.path.join(dst_root, lang, "LC_MESSAGES")
        os.makedirs(dst_dir, exist_ok=True)
        shutil.move(src, os.path.join(dst_dir, "virt-manager.mo"))
        lc_messages = os.path.dirname(src)
        lang_dir = os.path.dirname(lc_messages)
        for path in (lc_messages, lang_dir):
            try:
                os.rmdir(path)
            except OSError:
                pass

    try:
        os.rmdir(src_root)
    except OSError:
        pass


if __name__ == "__main__":
    main()
