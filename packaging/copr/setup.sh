#!/bin/sh
# Create the l3337/virt-manager COPR project and start the first SCM build.
# Requires a Fedora account, copr-cli, and ~/.config/copr from
# https://copr.fedorainfracloud.org/api/
set -eu

OWNER=${COPR_OWNER:-l3337}
PROJECT=${COPR_PROJECT:-virt-manager}
PACKAGE=${COPR_PACKAGE:-l3337-virt-manager}
CLONE_URL=${COPR_CLONE_URL:-https://github.com/L3337/virt-manager.git}
COMMIT=${COPR_COMMIT:-main}
API_URL="https://copr.fedorainfracloud.org/api_3/project?ownername=${OWNER}&projectname=${PROJECT}"

if ! command -v copr-cli >/dev/null 2>&1; then
  echo "copr-cli is required. Install it with: sudo dnf install copr-cli" >&2
  exit 1
fi
if [ ! -f "${COPR_CONFIG:-$HOME/.config/copr}" ]; then
  echo "COPR API token not found at ~/.config/copr" >&2
  echo "Log in at https://copr.fedorainfracloud.org/api/ and save the token." >&2
  exit 1
fi

if curl -fsS "$API_URL" >/dev/null 2>&1; then
  echo "COPR project $OWNER/$PROJECT already exists."
else
  copr-cli create "$PROJECT" \
    --chroot fedora-44-x86_64 \
    --chroot fedora-44-aarch64 \
    --chroot fedora-45-x86_64 \
    --chroot fedora-45-aarch64 \
    --chroot fedora-rawhide-x86_64 \
    --chroot fedora-rawhide-aarch64 \
    --description "L3337 virt-manager, a UI fork that installs beside distribution virt-manager." \
    --instructions "sudo dnf copr enable $OWNER/$PROJECT && sudo dnf install $PACKAGE"
fi

if copr-cli get-package "$OWNER/$PROJECT" --name "$PACKAGE" >/dev/null 2>&1; then
  echo "Updating COPR package $PACKAGE."
  copr-cli edit-package-scm "$OWNER/$PROJECT" \
    --name "$PACKAGE" \
    --clone-url "$CLONE_URL" \
    --commit "$COMMIT" \
    --spec virt-manager.spec \
    --type git \
    --method make_srpm \
    --webhook-rebuild on
else
  copr-cli add-package-scm "$OWNER/$PROJECT" \
    --name "$PACKAGE" \
    --clone-url "$CLONE_URL" \
    --commit "$COMMIT" \
    --spec virt-manager.spec \
    --type git \
    --method make_srpm \
    --webhook-rebuild on
fi

copr-cli build-package "$OWNER/$PROJECT" --name "$PACKAGE" --nowait

echo
echo "COPR project: https://copr.fedorainfracloud.org/coprs/$OWNER/$PROJECT/"
echo "Tester install:"
echo "  sudo dnf copr enable $OWNER/$PROJECT"
echo "  sudo dnf install $PACKAGE"
echo
echo "Add the GitHub webhook from the COPR project Settings > Integrations page"
echo "so pushes to $COMMIT rebuild the package automatically."
echo "Webhook rebuild is already enabled on the COPR package."
