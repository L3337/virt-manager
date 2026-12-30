#!/bin/sh
# Build a signed APT repository and merge it into a GitHub Pages site tree.
set -eu

ROOT=$(CDPATH= cd -- "$(dirname "$0")/../.." && pwd)
DEB_DIR="$ROOT/packaging/debian"
REPO_DIR=${REPO_DIR:-"$DEB_DIR/repo"}
SITE_DIR=${SITE_DIR:-"$ROOT/packaging/flatpak/site"}
DEB_PATH=${DEB_PATH:-}
SUITE=${DEBIAN_SUITE:-stable}
COMPONENT=${DEBIAN_COMPONENT:-main}
REQUIRE_GPG=${REQUIRE_GPG:-0}
GPG_KEY_ID=${GPG_KEY_ID:-${DEBIAN_GPG_KEY_ID:-}}
GPG_PRIVATE_KEY=${GPG_PRIVATE_KEY:-${DEBIAN_GPG_PRIVATE_KEY:-}}
GPG_PASSPHRASE=${GPG_PASSPHRASE:-${DEBIAN_GPG_PASSPHRASE:-}}

if ! command -v reprepro >/dev/null 2>&1; then
  echo "reprepro is required to publish the Debian repository." >&2
  echo "Install it with: sudo apt install reprepro" >&2
  exit 1
fi
if ! command -v gpg >/dev/null 2>&1; then
  echo "gpg is required to publish the Debian repository." >&2
  exit 1
fi

if [ -z "$DEB_PATH" ]; then
  DEB_PATH=$(ls -1 "$DEB_DIR"/out/l3337-virt-manager_*.deb 2>/dev/null | head -n 1 || true)
fi
if [ -z "$DEB_PATH" ] || [ ! -f "$DEB_PATH" ]; then
  echo "Debian package not found. Build it first with packaging/debian/build.sh" >&2
  exit 1
fi

is_hex_key_id() {
  _id=$(printf '%s' "$1" | tr -d '[:space:]')
  _id=${_id#0x}
  _id=${_id#0X}
  case "$_id" in
    *[!0123456789ABCDEFabcdef]*|"") return 1 ;;
  esac
  _len=${#_id}
  [ "$_len" -eq 8 ] || [ "$_len" -eq 16 ] || [ "$_len" -eq 40 ]
}

contains_armored_key() {
  printf '%s' "$1" | grep -q 'BEGIN PGP'
}

normalize_gpg_secrets() {
  # SignWith must be a fingerprint or key ID. A common mix-up is storing
  # the armored public or private key in DEBIAN_GPG_KEY_ID.
  if is_hex_key_id "$GPG_PRIVATE_KEY" && contains_armored_key "$GPG_KEY_ID"; then
    echo "Debian GPG secrets look swapped; using the armored secret as the private key." >&2
    _swap=$GPG_PRIVATE_KEY
    GPG_PRIVATE_KEY=$GPG_KEY_ID
    GPG_KEY_ID=$_swap
  fi
  if [ -z "$GPG_PRIVATE_KEY" ] && contains_armored_key "$GPG_KEY_ID"; then
    GPG_PRIVATE_KEY=$GPG_KEY_ID
    GPG_KEY_ID=
  fi
}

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

resolve_gpg_key_id() {
  if is_hex_key_id "$GPG_KEY_ID"; then
    GPG_KEY_ID=$(printf '%s' "$GPG_KEY_ID" | tr -d '[:space:]')
    GPG_KEY_ID=${GPG_KEY_ID#0x}
    GPG_KEY_ID=${GPG_KEY_ID#0X}
    return 0
  fi
  if [ -n "$GPG_KEY_ID" ]; then
    echo "DEBIAN_GPG_KEY_ID is not a fingerprint or key ID; using the imported signing key." >&2
  fi
  GPG_KEY_ID=$(gpg --batch --list-secret-keys --with-colons | awk -F: '/^fpr:/ { print $10; exit }')
  if [ -z "$GPG_KEY_ID" ]; then
    echo "No secret signing key is available after importing DEBIAN_GPG_PRIVATE_KEY." >&2
    exit 1
  fi
}

normalize_gpg_secrets

if [ -n "$GPG_PRIVATE_KEY" ] || [ -n "$GPG_KEY_ID" ]; then
  import_gpg_key
  resolve_gpg_key_id
elif [ "$REQUIRE_GPG" = "1" ]; then
  echo "A Debian signing key is required to publish the APT repository." >&2
  echo "Set DEBIAN_GPG_PRIVATE_KEY and DEBIAN_GPG_KEY_ID." >&2
  exit 1
fi

rm -rf "$REPO_DIR"
mkdir -p "$REPO_DIR/conf"

# reprepro rejects Architecture: all as a repository architecture.
# Architecture: all packages are listed in each binary-$arch Packages file.
# Cover the Debian 13 release architectures so every CPU can install.
cat > "$REPO_DIR/conf/distributions" <<EOF
Origin: L3337
Label: L3337 virt-manager
Codename: $SUITE
Suite: $SUITE
Architectures: amd64 arm64 armel armhf i386 ppc64el riscv64 s390x
Components: $COMPONENT
Description: L3337 virt-manager Debian packages
EOF

if [ -n "$GPG_KEY_ID" ]; then
  echo "SignWith: $GPG_KEY_ID" >> "$REPO_DIR/conf/distributions"
  echo "Signing APT repository with key $GPG_KEY_ID"
fi

reprepro -b "$REPO_DIR" includedeb "$SUITE" "$DEB_PATH"

mkdir -p "$SITE_DIR"
rm -rf "$SITE_DIR/debian"
mkdir -p "$SITE_DIR/debian"
cp -a "$REPO_DIR/dists" "$SITE_DIR/debian/"
cp -a "$REPO_DIR/pool" "$SITE_DIR/debian/"
touch "$SITE_DIR/.nojekyll"

if [ -n "$GPG_KEY_ID" ]; then
  gpg --batch --export "$GPG_KEY_ID" > "$SITE_DIR/debian/l3337-virt-manager.gpg"
  gpg --batch --armor --export "$GPG_KEY_ID" > "$SITE_DIR/debian/l3337-virt-manager.asc"
fi

echo "Staged Debian APT repository: $SITE_DIR/debian"
echo "Package: $DEB_PATH"
echo "Suite: $SUITE $COMPONENT"
