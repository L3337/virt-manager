#!/bin/sh
# Create a dedicated Flatpak remote signing key.
# The private key must stay out of git. Store it as the GitHub Actions
# secret FLATPAK_GPG_PRIVATE_KEY, and store the key ID as
# FLATPAK_GPG_KEY_ID.
set -eu

ROOT=$(CDPATH= cd -- "$(dirname "$0")/../.." && pwd)
OUT_DIR=${OUT_DIR:-"$ROOT/packaging/flatpak/signing"}
NAME=${FLATPAK_GPG_NAME:-"L3337 virt-manager Flatpak"}
EMAIL=${FLATPAK_GPG_EMAIL:-"L3337@noreply.github.com"}

if ! command -v gpg >/dev/null 2>&1; then
  echo "gpg is required to create the Flatpak signing key." >&2
  exit 1
fi

mkdir -p "$OUT_DIR"
chmod 700 "$OUT_DIR"

if [ -f "$OUT_DIR/private.asc" ]; then
  echo "A signing key already exists at $OUT_DIR/private.asc" >&2
  echo "Refusing to overwrite it." >&2
  exit 1
fi

GNUPGHOME="$OUT_DIR/gnupg"
export GNUPGHOME
mkdir -p "$GNUPGHOME"
chmod 700 "$GNUPGHOME"

cat > "$OUT_DIR/keyparams" <<EOF
%no-protection
Key-Type: RSA
Key-Length: 4096
Key-Usage: sign
Name-Real: $NAME
Name-Email: $EMAIL
Expire-Date: 0
%commit
EOF

gpg --batch --generate-key "$OUT_DIR/keyparams"
KEY_ID=$(gpg --batch --list-secret-keys --with-colons | awk -F: '/^fpr:/ { print $10; exit }')
gpg --batch --armor --export-secret-keys "$KEY_ID" > "$OUT_DIR/private.asc"
gpg --batch --armor --export "$KEY_ID" > "$OUT_DIR/public.asc"
chmod 600 "$OUT_DIR/private.asc"

echo "Created Flatpak signing key $KEY_ID"
echo "Public key: $OUT_DIR/public.asc"
echo "Private key: $OUT_DIR/private.asc"
echo
echo "Add these GitHub Actions secrets on L3337/virt-manager:"
echo "  FLATPAK_GPG_PRIVATE_KEY  contents of $OUT_DIR/private.asc"
echo "  FLATPAK_GPG_KEY_ID       $KEY_ID"
echo
echo "Do not commit $OUT_DIR."
