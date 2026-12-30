#!/bin/sh
# Restore the previously published Flatpak OSTree repo from GitHub Pages.
# A missing site is normal for the first release.
set -eu

ROOT=$(CDPATH= cd -- "$(dirname "$0")/../.." && pwd)
REPO_DIR=${REPO_DIR:-"$ROOT/packaging/flatpak/repo"}
PUBLISHED_REPO_URL=${PUBLISHED_REPO_URL:-"https://l3337.github.io/virt-manager/repo"}

if ! command -v ostree >/dev/null 2>&1; then
  echo "ostree is required to restore the published Flatpak repo." >&2
  exit 1
fi
if ! command -v curl >/dev/null 2>&1; then
  echo "curl is required to restore the published Flatpak repo." >&2
  exit 1
fi

if ! curl -fsS --retry 3 --retry-delay 2 "$PUBLISHED_REPO_URL/config" >/dev/null; then
  echo "No published Flatpak repo at $PUBLISHED_REPO_URL; starting empty."
  exit 0
fi

TMP_DIR=$(mktemp -d)
trap 'rm -rf "$TMP_DIR"' EXIT

ostree --repo="$TMP_DIR/repo" init --mode=archive-z2
ostree --repo="$TMP_DIR/repo" remote add --no-gpg-verify published "$PUBLISHED_REPO_URL"
ostree --repo="$TMP_DIR/repo" pull --mirror --depth=-1 published

rm -rf "$REPO_DIR"
mkdir -p "$(dirname "$REPO_DIR")"
mv "$TMP_DIR/repo" "$REPO_DIR"

echo "Restored published Flatpak repo from $PUBLISHED_REPO_URL"
ostree --repo="$REPO_DIR" refs
