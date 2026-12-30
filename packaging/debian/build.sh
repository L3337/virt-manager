#!/bin/sh
# Build the renamed L3337 virt-manager Debian package from this checkout.
set -eu

SCRIPT_DIR=$(CDPATH= cd -- "$(dirname "$0")" && pwd)
ROOT=$(CDPATH= cd -- "$SCRIPT_DIR/../.." && pwd)
OUT_DIR=${OUT_DIR:-"$SCRIPT_DIR/out"}
# Default to a local temp tree. Shared checkouts can stamp files in the
# future, which makes Meson abort with a clock-skew error.
CLEAN_BUILD_DIR=0
if [ -z "${BUILD_DIR:-}" ]; then
  BUILD_DIR=$(mktemp -d "${TMPDIR:-/tmp}/l3337-virt-manager-deb.XXXXXX")
  CLEAN_BUILD_DIR=1
fi

if ! command -v dpkg-buildpackage >/dev/null 2>&1; then
  echo "dpkg-buildpackage is required to build the Debian package." >&2
  echo "Install it with: sudo apt install dpkg-dev" >&2
  exit 1
fi
if ! command -v meson >/dev/null 2>&1; then
  echo "meson is required to build the Debian package." >&2
  exit 1
fi
if ! command -v rst2man >/dev/null 2>&1 && ! command -v rst2man.py >/dev/null 2>&1; then
  echo "rst2man is required to build the man page." >&2
  echo "Install it with: sudo apt install python3-docutils" >&2
  exit 1
fi

NODEPS=
if command -v dpkg-checkbuilddeps >/dev/null 2>&1; then
  if ! dpkg-checkbuilddeps "$SCRIPT_DIR/control" >/dev/null 2>&1; then
    echo "Debian build dependencies are not fully installed; building with -d." >&2
    dpkg-checkbuilddeps "$SCRIPT_DIR/control" || true
    NODEPS=-d
  fi
fi

VERSION=$(python3 -c "import re, pathlib; print(re.search(r\"version: '([^']+)'\", pathlib.Path('$ROOT/meson.build').read_text()).group(1))")
SOURCE_NAME="l3337-virt-manager-${VERSION}"
SOURCE_DIR="$BUILD_DIR/src/$SOURCE_NAME"

rm -rf "$BUILD_DIR" "$OUT_DIR"
mkdir -p "$SOURCE_DIR" "$OUT_DIR"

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
  -cf - . | tar -C "$SOURCE_DIR" -xf -

mkdir -p "$SOURCE_DIR/debian/source"
cp "$SCRIPT_DIR/control" "$SOURCE_DIR/debian/control"
cp "$SCRIPT_DIR/rules" "$SOURCE_DIR/debian/rules"
cp "$SCRIPT_DIR/changelog" "$SOURCE_DIR/debian/changelog"
cp "$SCRIPT_DIR/copyright" "$SOURCE_DIR/debian/copyright"
cp "$SCRIPT_DIR/source/format" "$SOURCE_DIR/debian/source/format"
chmod 755 "$SOURCE_DIR/debian/rules"

(
  cd "$SOURCE_DIR"
  DEB_BUILD_OPTIONS="${DEB_BUILD_OPTIONS:+$DEB_BUILD_OPTIONS }nocheck" \
    dpkg-buildpackage -us -uc -b $NODEPS
)

cp "$BUILD_DIR/src"/l3337-virt-manager_*.deb "$OUT_DIR/"
if ls "$BUILD_DIR/src"/l3337-virt-manager_*.changes >/dev/null 2>&1; then
  cp "$BUILD_DIR/src"/l3337-virt-manager_*.changes "$OUT_DIR/"
fi
if ls "$BUILD_DIR/src"/l3337-virt-manager_*.buildinfo >/dev/null 2>&1; then
  cp "$BUILD_DIR/src"/l3337-virt-manager_*.buildinfo "$OUT_DIR/"
fi

if [ "$CLEAN_BUILD_DIR" = "1" ]; then
  rm -rf "$BUILD_DIR"
fi

echo "Debian package output: $OUT_DIR"
ls -1 "$OUT_DIR"
echo "Install with: sudo apt install $OUT_DIR/l3337-virt-manager_*.deb"
