#!/bin/sh
# Build the renamed L3337 virt-manager RPM from this checkout.
set -eu

SCRIPT_DIR=$(CDPATH= cd -- "$(dirname "$0")" && pwd)
ROOT=$(CDPATH= cd -- "$SCRIPT_DIR/../.." && pwd)
OUT_DIR=${OUT_DIR:-"$SCRIPT_DIR/out"}
BUILD_DIR=${BUILD_DIR:-"$SCRIPT_DIR/build"}
TOPDIR=${TOPDIR:-"$SCRIPT_DIR/rpmbuild"}
SOURCE_DIR="$BUILD_DIR/source"
NODEPS=

if ! command -v meson >/dev/null 2>&1; then
  echo "meson is required to build the RPM." >&2
  exit 1
fi
if ! command -v rpmbuild >/dev/null 2>&1; then
  echo "rpmbuild is required to build the RPM." >&2
  exit 1
fi
if ! command -v rst2man >/dev/null 2>&1 && ! command -v rst2man.py >/dev/null 2>&1; then
  echo "rst2man is required to build the man page." >&2
  echo "Install it with: sudo dnf install python3-docutils" >&2
  exit 1
fi

# rpmbuild checks the python3-docutils RPM, even when rst2man is already on PATH.
if ! rpm -q python3-docutils >/dev/null 2>&1; then
  echo "python3-docutils is not installed; building with --nodeps." >&2
  NODEPS=--nodeps
fi

VERSION=$(python3 -c "import re, pathlib; print(re.search(r\"version: '([^']+)'\", pathlib.Path('$ROOT/meson.build').read_text()).group(1))")
TARBALL="$BUILD_DIR/virt-manager-${VERSION}.tar.xz"

rm -rf "$BUILD_DIR" "$TOPDIR" "$OUT_DIR"
mkdir -p "$SOURCE_DIR/virt-manager-${VERSION}" \
  "$TOPDIR"/BUILD "$TOPDIR"/RPMS "$TOPDIR"/SOURCES "$TOPDIR"/SPECS "$TOPDIR"/SRPMS \
  "$OUT_DIR"

meson setup "$BUILD_DIR/meson" "$ROOT" \
  -Dupdate-icon-cache=false \
  -Dcompile-schemas=false \
  -Dtests=disabled

# Tar the working tree so a local test build includes uncommitted edits.
tar -C "$ROOT" \
  --exclude='./.git' \
  --exclude='./venv' \
  --exclude='./venv-host' \
  --exclude='./build' \
  --exclude='./virt_manager.egg-info' \
  --exclude='./packaging/flatpak/source' \
  --exclude='./packaging/flatpak/build' \
  --exclude='./packaging/flatpak/repo' \
  --exclude='./packaging/flatpak/flatpak-builder' \
  --exclude='./packaging/flatpak/.flatpak-builder' \
  --exclude='./packaging/flatpak/site' \
  --exclude='./packaging/flatpak/signing' \
  --exclude='./packaging/flatpak/published-repo' \
  --exclude='./packaging/rpm/build' \
  --exclude='./packaging/rpm/out' \
  --exclude='./packaging/rpm/rpmbuild' \
  --exclude='./packaging/rpm/repo' \
  --exclude='./packaging/rpm/signing' \
  --exclude='./packaging/rpm/site' \
  --exclude='./packaging/debian/build' \
  --exclude='./packaging/debian/out' \
  --exclude='./packaging/debian/repo' \
  --exclude='./packaging/debian/signing' \
  --exclude='./.copr-build' \
  -cf - . | tar -C "$SOURCE_DIR/virt-manager-${VERSION}" -xf -

cp "$BUILD_DIR/meson/virt-manager.spec" "$SOURCE_DIR/virt-manager-${VERSION}/virt-manager.spec"
tar -C "$SOURCE_DIR" -cJf "$TARBALL" "virt-manager-${VERSION}"

rpmbuild -tb $NODEPS \
  --define "_topdir $TOPDIR" \
  "$TARBALL"

cp "$TOPDIR"/RPMS/noarch/*.rpm "$OUT_DIR/"
if ls "$TOPDIR"/SRPMS/*.src.rpm >/dev/null 2>&1; then
  cp "$TOPDIR"/SRPMS/*.src.rpm "$OUT_DIR/"
fi

echo "RPM output: $OUT_DIR"
ls -1 "$OUT_DIR"
echo "Install with: sudo dnf install $OUT_DIR/l3337-virt-manager-[0-9]*.rpm"
