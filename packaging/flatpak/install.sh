#!/bin/sh
# Install the L3337 virt-manager Flatpak from the local build repo.
set -eu

ROOT=$(CDPATH= cd -- "$(dirname "$0")/../.." && pwd)
REPO_DIR=${REPO_DIR:-"$ROOT/packaging/flatpak/repo"}
APP_ID=io.github.l3337.virt-manager
RUNTIME=org.freedesktop.Platform//26.08
FLATHUB_REPO=https://dl.flathub.org/repo/flathub.flatpakrepo

if ! command -v flatpak >/dev/null 2>&1; then
  echo "flatpak is required to install the Flatpak." >&2
  exit 1
fi

if [ ! -d "$REPO_DIR" ]; then
  echo "Flatpak repo not found at $REPO_DIR" >&2
  echo "Build it first with packaging/flatpak/build.sh" >&2
  exit 1
fi

# The local repo contains only this app. The Freedesktop runtime comes
# from Flathub, so make that remote available to the user installation.
flatpak remote-add --user --if-not-exists flathub "$FLATHUB_REPO"

flatpak install --user --or-update -y flathub "$RUNTIME"
flatpak install --user --or-update -y "$REPO_DIR" "$APP_ID//stable"

echo "Run with: flatpak run $APP_ID"
