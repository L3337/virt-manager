#!/bin/sh
# Build signed RPM repositories and merge them into a GitHub Pages site tree.
set -eu

ROOT=$(CDPATH= cd -- "$(dirname "$0")/../.." && pwd)
RPM_DIR_ROOT="$ROOT/packaging/rpm"
REPO_DIR=${REPO_DIR:-"$RPM_DIR_ROOT/repo"}
SITE_DIR=${SITE_DIR:-"$ROOT/packaging/flatpak/site"}
RPM_DIR=${RPM_DIR:-"$RPM_DIR_ROOT/out"}
PAGES_URL=${PAGES_URL:-"https://l3337.github.io/virt-manager"}
REQUIRE_GPG=${REQUIRE_GPG:-0}
GPG_KEY_ID=${GPG_KEY_ID:-${RPM_GPG_KEY_ID:-}}
GPG_PRIVATE_KEY=${GPG_PRIVATE_KEY:-${RPM_GPG_PRIVATE_KEY:-}}
GPG_PASSPHRASE=${GPG_PASSPHRASE:-${RPM_GPG_PASSPHRASE:-}}

if ! command -v createrepo_c >/dev/null 2>&1; then
  echo "createrepo_c is required to publish the RPM repository." >&2
  echo "Install it with: sudo dnf install createrepo_c" >&2
  exit 1
fi
if ! command -v gpg >/dev/null 2>&1; then
  echo "gpg is required to publish the RPM repository." >&2
  exit 1
fi
if ! command -v rpm >/dev/null 2>&1; then
  echo "rpm is required to publish the RPM repository." >&2
  exit 1
fi

gpg_bin() {
  if command -v gpg2 >/dev/null 2>&1; then
    command -v gpg2
  else
    command -v gpg
  fi
}

sign_rpm() {
  _rpm=$1
  _gpg=$(gpg_bin)
  if command -v rpmsign >/dev/null 2>&1; then
    rpmsign --addsign \
      --define "__gpg $_gpg" \
      --define "_gpg_name $GPG_KEY_ID" \
      --define "_gpg_path ${GNUPGHOME:-$HOME/.gnupg}" \
      "$_rpm"
  else
    rpm --addsign \
      --define "__gpg $_gpg" \
      --define "_gpg_name $GPG_KEY_ID" \
      --define "_gpg_path ${GNUPGHOME:-$HOME/.gnupg}" \
      "$_rpm"
  fi
}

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
  # A common mix-up is storing the armored public or private key in
  # RPM_GPG_KEY_ID.
  if is_hex_key_id "$GPG_PRIVATE_KEY" && contains_armored_key "$GPG_KEY_ID"; then
    echo "RPM GPG secrets look swapped; using the armored secret as the private key." >&2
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
    echo "RPM_GPG_KEY_ID is not a fingerprint or key ID; using the imported signing key." >&2
  fi
  GPG_KEY_ID=$(gpg --batch --list-secret-keys --with-colons | awk -F: '/^fpr:/ { print $10; exit }')
  if [ -z "$GPG_KEY_ID" ]; then
    echo "No secret signing key is available after importing RPM_GPG_PRIVATE_KEY." >&2
    exit 1
  fi
}

gpg_sign_file() {
  _file=$1
  if [ -n "$GPG_PASSPHRASE" ]; then
    gpg --batch --yes --pinentry-mode loopback --passphrase "$GPG_PASSPHRASE" \
      --detach-sign --armor -u "$GPG_KEY_ID" "$_file"
  else
    gpg --batch --yes --detach-sign --armor -u "$GPG_KEY_ID" "$_file"
  fi
}

repo_subdir_for_rpm() {
  _name=$(basename "$1")
  case "$_name" in
    *.fc44.noarch.rpm) echo "fedora/44" ;;
    *.fc45.noarch.rpm) echo "fedora/45" ;;
    *.el10.noarch.rpm|*.el10_*.noarch.rpm) echo "el/10" ;;
    *)
      echo "Unsupported RPM for the published repository: $_name" >&2
      return 1
      ;;
  esac
}

write_repo_file() {
  _path=$1
  _baseurl=$2
  cat > "$_path" <<EOF
[l3337-virt-manager]
name=L3337 virt-manager
baseurl=${_baseurl}
enabled=1
gpgcheck=1
repo_gpgcheck=1
gpgkey=${PAGES_URL}/rpm/l3337-virt-manager.asc
EOF
}

normalize_gpg_secrets

if [ -n "$GPG_PRIVATE_KEY" ] || [ -n "$GPG_KEY_ID" ]; then
  import_gpg_key
  resolve_gpg_key_id
elif [ "$REQUIRE_GPG" = "1" ]; then
  echo "An RPM signing key is required to publish the RPM repository." >&2
  echo "Set RPM_GPG_PRIVATE_KEY and RPM_GPG_KEY_ID." >&2
  exit 1
fi

if [ ! -d "$RPM_DIR" ]; then
  echo "RPM directory not found: $RPM_DIR" >&2
  echo "Build packages first, then set RPM_DIR to the directory that contains them." >&2
  exit 1
fi

rm -rf "$REPO_DIR"
mkdir -p "$REPO_DIR/fedora/44" "$REPO_DIR/fedora/45" "$REPO_DIR/el/10"

found=0
for rpm_path in "$RPM_DIR"/*.rpm "$RPM_DIR"/*/*.rpm; do
  [ -f "$rpm_path" ] || continue
  case "$rpm_path" in
    *.src.rpm) continue ;;
  esac
  subdir=$(repo_subdir_for_rpm "$rpm_path")
  found=1
  dest="$REPO_DIR/$subdir/$(basename "$rpm_path")"
  cp "$rpm_path" "$dest"
  if [ -n "$GPG_KEY_ID" ]; then
    sign_rpm "$dest"
  fi
done

if [ "$found" -eq 0 ]; then
  echo "No publishable binary RPMs were found in $RPM_DIR." >&2
  exit 1
fi

for subdir in fedora/44 fedora/45 el/10; do
  repo_path="$REPO_DIR/$subdir"
  if ! ls "$repo_path"/*.rpm >/dev/null 2>&1; then
    echo "RPM repository is missing packages for $subdir." >&2
    exit 1
  fi
  createrepo_c "$repo_path"
  if [ -n "$GPG_KEY_ID" ]; then
    rm -f "$repo_path/repodata/repomd.xml.asc"
    gpg_sign_file "$repo_path/repodata/repomd.xml"
  fi
done

mkdir -p "$SITE_DIR"
rm -rf "$SITE_DIR/rpm"
mkdir -p "$SITE_DIR/rpm"
cp -a "$REPO_DIR/fedora" "$SITE_DIR/rpm/"
cp -a "$REPO_DIR/el" "$SITE_DIR/rpm/"
touch "$SITE_DIR/.nojekyll"

write_repo_file "$SITE_DIR/rpm/l3337-virt-manager-fedora.repo" \
  "$PAGES_URL/rpm/fedora/\$releasever/"
write_repo_file "$SITE_DIR/rpm/l3337-virt-manager-el10.repo" \
  "$PAGES_URL/rpm/el/\$releasever/"

if [ -n "$GPG_KEY_ID" ]; then
  gpg --batch --export "$GPG_KEY_ID" > "$SITE_DIR/rpm/l3337-virt-manager.gpg"
  gpg --batch --armor --export "$GPG_KEY_ID" > "$SITE_DIR/rpm/l3337-virt-manager.asc"
  echo "Signing RPM repository with key $GPG_KEY_ID"
fi

echo "Staged RPM repositories: $SITE_DIR/rpm"
echo "Packages: $RPM_DIR"
