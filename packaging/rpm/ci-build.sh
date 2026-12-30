#!/bin/sh
# Build, check, and test-install the renamed RPM in a distro container.
set -eu

ROOT=$(CDPATH= cd -- "$(dirname "$0")/../.." && pwd)
OUT_DIR=${OUT_DIR:-"$ROOT/rpm-out"}
EXPECTED_DIST=${EXPECTED_DIST:-}
EXPECT_SPICE=${EXPECT_SPICE:-}
ENABLE_CRB=${ENABLE_CRB:-0}

if [ "$ENABLE_CRB" = "1" ]; then
  dnf install -y dnf-plugins-core
  if ! dnf config-manager --set-enabled crb; then
    dnf config-manager --enable crb
  fi
fi

git config --global --add safe.directory "$ROOT"
mkdir -p "$ROOT/srpm-out" "$OUT_DIR"
make -f "$ROOT/.copr/Makefile" srpm outdir="$ROOT/srpm-out"
rpmbuild --rebuild "$ROOT"/srpm-out/l3337-virt-manager-*.src.rpm

rpm_path=$(ls -1 "$HOME"/rpmbuild/RPMS/noarch/l3337-virt-manager-[0-9]*.rpm)
rpm -qip "$rpm_path"
rpm -qlp "$rpm_path"

arch=$(rpm -qp --qf '%{ARCH}' "$rpm_path")
release=$(rpm -qp --qf '%{RELEASE}' "$rpm_path")
if [ "$arch" != "noarch" ]; then
  echo "RPM architecture is $arch, expected noarch" >&2
  exit 1
fi
if [ -n "$EXPECTED_DIST" ]; then
  case "$release" in
    *"$EXPECTED_DIST") ;;
    *)
      echo "RPM release $release does not end with $EXPECTED_DIST" >&2
      exit 1
      ;;
  esac
fi

files=$(rpm -qlp "$rpm_path")
if printf '%s\n' "$files" | grep -E '/usr/bin/virt-manager$|/usr/share/virt-manager|/usr/share/locale/'; then
  echo "RPM owns stock virt-manager paths" >&2
  exit 1
fi

requires=$(rpm -qpR "$rpm_path")
if [ "$EXPECT_SPICE" = "1" ]; then
  if ! printf '%s\n' "$requires" | grep -q '^spice-gtk3'; then
    echo "Fedora RPM does not Require spice-gtk3" >&2
    exit 1
  fi
elif [ "$EXPECT_SPICE" = "0" ]; then
  if printf '%s\n' "$requires" | grep -q '^spice-gtk3'; then
    echo "el10 RPM Requires spice-gtk3" >&2
    exit 1
  fi
fi

dnf install -y "$rpm_path"
l3337-virt-manager --help

cp "$HOME"/rpmbuild/RPMS/noarch/*.rpm "$OUT_DIR/"
cp "$ROOT"/srpm-out/*.src.rpm "$OUT_DIR/"
echo "RPM output: $OUT_DIR"
ls -1 "$OUT_DIR"
