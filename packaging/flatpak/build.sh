#!/bin/sh
# Build the L3337 virt-manager Flatpak from this checkout.
set -eu

ROOT=$(CDPATH= cd -- "$(dirname "$0")/../.." && pwd)
FLATPAK_DIR="$ROOT/packaging/flatpak"
MANIFEST="$FLATPAK_DIR/io.github.l3337.virt-manager.yaml"
SOURCE_DIR="$FLATPAK_DIR/source"
BUILD_DIR=${BUILD_DIR:-"$FLATPAK_DIR/build"}
REPO_DIR=${REPO_DIR:-"$FLATPAK_DIR/repo"}
STATE_DIR=${STATE_DIR:-"$FLATPAK_DIR/flatpak-builder"}

if ! command -v flatpak-builder >/dev/null 2>&1; then
  echo "flatpak-builder is required to build the Flatpak." >&2
  exit 1
fi
if [ ! -f "$FLATPAK_DIR/shared-modules/intltool/intltool-0.51.json" ]; then
  echo "Flatpak shared-modules are missing. Run: git submodule update --init --recursive" >&2
  exit 1
fi

rm -rf "$SOURCE_DIR"
mkdir -p "$SOURCE_DIR"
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
  --exclude='./packaging/debian/build' \
  --exclude='./packaging/debian/out' \
  --exclude='./packaging/debian/repo' \
  --exclude='./packaging/debian/signing' \
  -cf - . | tar -C "$SOURCE_DIR" -xf -

# CI containers can set FLATPAK_BUILDER_ARGS, for example
# --disable-rofiles-fuse when FUSE or D-Bus is unavailable.
download_sources() {
  # shellcheck disable=SC2086
  flatpak-builder \
    --download-only \
    --default-branch=stable \
    --rebuild-on-sdk-change \
    ${FLATPAK_BUILDER_ARGS:-} \
    --state-dir="$STATE_DIR" \
    "$BUILD_DIR" \
    "$MANIFEST"
}

attempt=1
max_attempts=3
while :; do
  if download_sources; then
    break
  fi
  if [ "$attempt" -ge "$max_attempts" ]; then
    echo "Failed to download Flatpak sources after $max_attempts attempts." >&2
    exit 1
  fi
  echo "Flatpak source download failed (attempt $attempt/$max_attempts); retrying..." >&2
  attempt=$((attempt + 1))
  sleep 5
done

# shellcheck disable=SC2086
flatpak-builder \
  --force-clean \
  --default-branch=stable \
  --rebuild-on-sdk-change \
  ${FLATPAK_BUILDER_ARGS:-} \
  --state-dir="$STATE_DIR" \
  --repo="$REPO_DIR" \
  "$BUILD_DIR" \
  "$MANIFEST"

echo "Flatpak repo: $REPO_DIR"
echo "Install with: packaging/flatpak/install.sh"
