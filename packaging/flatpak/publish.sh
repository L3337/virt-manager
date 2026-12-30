#!/bin/sh
# Sign the local Flatpak OSTree repo and stage a GitHub Pages site tree.
set -eu

ROOT=$(CDPATH= cd -- "$(dirname "$0")/../.." && pwd)
FLATPAK_DIR="$ROOT/packaging/flatpak"
REPO_DIR=${REPO_DIR:-"$FLATPAK_DIR/repo"}
SITE_DIR=${SITE_DIR:-"$FLATPAK_DIR/site"}
PAGES_URL=${PAGES_URL:-"https://l3337.github.io/virt-manager"}
REPO_URL=${REPO_URL:-"$PAGES_URL/repo"}
APP_ID=io.github.l3337.virt-manager
BRANCH=${FLATPAK_BRANCH:-stable}
REMOTE_NAME=${FLATPAK_REMOTE_NAME:-l3337-virt-manager}
RUNTIME_REPO=https://dl.flathub.org/repo/flathub.flatpakrepo
REQUIRE_GPG=${REQUIRE_GPG:-0}
GPG_KEY_ID=${GPG_KEY_ID:-${FLATPAK_GPG_KEY_ID:-}}
GPG_PRIVATE_KEY=${GPG_PRIVATE_KEY:-${FLATPAK_GPG_PRIVATE_KEY:-}}
GPG_PASSPHRASE=${GPG_PASSPHRASE:-${FLATPAK_GPG_PASSPHRASE:-}}

if [ ! -f "$REPO_DIR/config" ]; then
  echo "Flatpak repo not found at $REPO_DIR" >&2
  echo "Build it first with packaging/flatpak/build.sh" >&2
  exit 1
fi

ARCH=$(flatpak --default-arch)
APP_REF="app/$APP_ID/$ARCH/$BRANCH"
if ! ostree --repo="$REPO_DIR" rev-parse "$APP_REF" >/dev/null 2>&1; then
  echo "Flatpak repo is missing $APP_REF" >&2
  echo "Rebuild with packaging/flatpak/build.sh so the public branch is $BRANCH." >&2
  exit 1
fi

# Keep the public remote on the documented branch. Local rebuilds can leave
# leftover refs such as master from earlier exports.
ostree --repo="$REPO_DIR" refs | while IFS= read -r ref; do
  [ -n "$ref" ] || continue
  case "$ref" in
    app/*/*/*|runtime/*/*/*)
      case "$ref" in
        */"$BRANCH") ;;
        *)
          echo "Removing non-$BRANCH ref $ref"
          ostree --repo="$REPO_DIR" refs --delete "$ref"
          ;;
      esac
      ;;
  esac
done

import_gpg_key() {
  if [ -z "$GPG_PRIVATE_KEY" ]; then
    return 0
  fi
  if [ -f "$GPG_PRIVATE_KEY" ]; then
    key_input=$GPG_PRIVATE_KEY
    if [ -n "$GPG_PASSPHRASE" ]; then
      gpg --batch --yes --pinentry-mode loopback --passphrase "$GPG_PASSPHRASE" \
        --import "$key_input"
    else
      gpg --batch --yes --import "$key_input"
    fi
  else
    if [ -n "$GPG_PASSPHRASE" ]; then
      printf '%s\n' "$GPG_PRIVATE_KEY" | gpg --batch --yes --pinentry-mode loopback \
        --passphrase "$GPG_PASSPHRASE" --import
    else
      printf '%s\n' "$GPG_PRIVATE_KEY" | gpg --batch --yes --import
    fi
  fi
}

sign_refs() {
  ostree --repo="$REPO_DIR" refs | while IFS= read -r ref; do
    [ -n "$ref" ] || continue
    if [ -n "$GPG_PASSPHRASE" ]; then
      ostree --repo="$REPO_DIR" gpg-sign \
        --gpg-homedir="${GNUPGHOME:-$HOME/.gnupg}" \
        "$ref" "$GPG_KEY_ID"
    else
      ostree --repo="$REPO_DIR" gpg-sign "$ref" "$GPG_KEY_ID"
    fi
  done
}

update_repo() {
  deltas=${1:-}
  set -- --default-branch="$BRANCH" --prune --prune-depth=5
  if [ "$deltas" = "deltas" ]; then
    set -- "$@" --generate-static-deltas
  fi
  if [ -n "$GPG_KEY_ID" ]; then
    set -- "$@" --gpg-sign="$GPG_KEY_ID"
  fi
  flatpak build-update-repo "$@" "$REPO_DIR"
}

if [ -n "$GPG_PRIVATE_KEY" ] || [ -n "$GPG_KEY_ID" ]; then
  if [ -z "$GPG_KEY_ID" ]; then
    echo "GPG_KEY_ID is required when a signing key is provided." >&2
    exit 1
  fi
  import_gpg_key
elif [ "$REQUIRE_GPG" = "1" ]; then
  echo "A Flatpak signing key is required to publish the remote." >&2
  echo "Set FLATPAK_GPG_PRIVATE_KEY and FLATPAK_GPG_KEY_ID." >&2
  exit 1
fi

# Refresh AppStream first, sign every tip, then generate deltas from the
# signed commits. Static delta pulls ignore detached commit metadata, so
# signatures must exist before deltas are created.
flatpak build-update-repo --default-branch="$BRANCH" "$REPO_DIR"
if [ -n "$GPG_KEY_ID" ]; then
  sign_refs
fi
update_repo deltas
if [ -n "$GPG_KEY_ID" ]; then
  sign_refs
  update_repo
fi

rm -rf "$SITE_DIR"
mkdir -p "$SITE_DIR/repo"
# Copy the OSTree repo without following accidental symlinks out of tree.
cp -a "$REPO_DIR"/. "$SITE_DIR/repo/"
touch "$SITE_DIR/.nojekyll"
cp "$ROOT/packaging/pages/index.html" "$SITE_DIR/index.html"

GPG_BASE64=
if [ -n "$GPG_KEY_ID" ]; then
  gpg --batch --export "$GPG_KEY_ID" > "$SITE_DIR/signing-key.gpg"
  gpg --batch --armor --export "$GPG_KEY_ID" > "$SITE_DIR/signing-key.asc"
  cp "$SITE_DIR/signing-key.asc" "$SITE_DIR/flatpak-signing-key.asc"
  GPG_BASE64=$(base64 -w0 < "$SITE_DIR/signing-key.gpg")
fi

{
  echo "[Flatpak Repo]"
  echo "Title=L3337 virt-manager"
  echo "Url=$REPO_URL/"
  echo "Homepage=https://github.com/L3337/virt-manager"
  echo "Comment=L3337 virt-manager Flatpak repository"
  echo "Description=Self-hosted Flatpak remote for L3337 virt-manager"
  if [ -n "$GPG_BASE64" ]; then
    echo "GPGKey=$GPG_BASE64"
  fi
} > "$SITE_DIR/$REMOTE_NAME.flatpakrepo"

{
  echo "[Flatpak Ref]"
  echo "Title=L3337 Virtual Machine Manager"
  echo "Name=$APP_ID"
  echo "Branch=$BRANCH"
  echo "Url=$REPO_URL/"
  echo "SuggestRemoteName=$REMOTE_NAME"
  echo "Homepage=https://github.com/L3337/virt-manager"
  echo "RuntimeRepo=$RUNTIME_REPO"
  echo "IsRuntime=false"
  if [ -n "$GPG_BASE64" ]; then
    echo "GPGKey=$GPG_BASE64"
  fi
} > "$SITE_DIR/$APP_ID.flatpakref"

echo "Staged Flatpak Pages site: $SITE_DIR"
echo "Remote file: $SITE_DIR/$REMOTE_NAME.flatpakrepo"
echo "App ref: $SITE_DIR/$APP_ID.flatpakref"
