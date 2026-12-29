#!/bin/bash
# This work is licensed under the GNU GPLv2 or later.
# See the COPYING file in the top-level directory.
#
# Run the dogtail UI tests on a private Xvfb display.
# Extra arguments are passed to pytest --uitests.

set -euo pipefail

topdir=$(cd "$(dirname "$0")/.." && pwd)

die() {
    echo "run-uitests.sh: $*" >&2
    exit 1
}

find_atspi() {
    local name=$1 dir
    for dir in /usr/libexec /usr/lib/at-spi2-core /usr/libexec/at-spi2-core \
        /usr/lib /usr/lib64 /usr/lib/at-spi2 /usr/libexec/at-spi2; do
        if [ -x "$dir/$name" ]; then
            echo "$dir/$name"
            return 0
        fi
    done
    die "cannot find $name (install at-spi2-core)"
}

run_session() {
    local work=$1
    shift

    local launcher registry
    launcher=$(find_atspi at-spi-bus-launcher)
    registry=$(find_atspi at-spi2-registryd)

    # D-Bus activation of the AT-SPI services is unreliable in this
    # isolated session, so start them directly.
    "$launcher" --launch-immediately --a11y=1 >"$work/at-spi-bus.log" 2>&1 &
    local launcher_pid=$!
    sleep 1
    kill -0 "$launcher_pid" 2>/dev/null || die "at-spi-bus-launcher failed to start"

    "$registry" >"$work/at-spi-registry.log" 2>&1 &
    local registry_pid=$!
    sleep 1
    kill -0 "$registry_pid" 2>/dev/null || die "at-spi2-registryd failed to start"

    openbox --sm-disable --config-file "$work/openbox-rc.xml" >"$work/openbox.log" 2>&1 &
    local wm_pid=$!
    sleep 1
    kill -0 "$wm_pid" 2>/dev/null || die "openbox failed to start"

    local status=0
    "${PYTHON:-python3}" -m pytest --uitests "$@" 3>&- 4>&- || status=$?

    kill "$wm_pid" "$registry_pid" "$launcher_pid" 2>/dev/null || true
    return "$status"
}

if [ "${1:-}" = "--inner-session" ]; then
    shift
    exec >&3 2>&4
    touch "$1/started"
    run_session "$@"
    exit $?
fi

for cmd in xvfb-run dbus-run-session openbox; do
    command -v "$cmd" >/dev/null || die "missing required command: $cmd"
done

openbox_rc=
IFS=: read -r -a config_dirs <<<"${XDG_CONFIG_DIRS:-/etc/xdg}"
for dir in "${config_dirs[@]}" /etc/xdg; do
    if [ -f "$dir/openbox/rc.xml" ]; then
        openbox_rc=$dir/openbox/rc.xml
        break
    fi
done
[ -n "$openbox_rc" ] || die "cannot find the default openbox rc.xml"

work=$(mktemp -d "${TMPDIR:-/tmp}/virt-manager-uitests.XXXXXX")
trap 'rm -rf "$work"' EXIT

mkdir -p "$work/config" "$work/cache" "$work/data" "$work/runtime"
chmod 700 "$work/runtime"

# Add the window manager shortcuts the UI tests rely on.
sed 's|</keyboard>|<keybind key="A-F10"><action name="ToggleMaximize"/></keybind><keybind key="A-F7"><action name="Move"/></keybind></keyboard>|' \
    "$openbox_rc" >"$work/openbox-rc.xml"

unset NO_AT_BRIDGE WAYLAND_DISPLAY GSETTINGS_BACKEND GSETTINGS_SCHEMA_DIR
unset AT_SPI_BUS_ADDRESS DBUS_SESSION_BUS_ADDRESS SESSION_MANAGER
unset GTK_THEME XDG_CURRENT_DESKTOP DESKTOP_SESSION KDE_FULL_SESSION

export XDG_CONFIG_HOME=$work/config
export XDG_CACHE_HOME=$work/cache
export XDG_DATA_HOME=$work/data
export XDG_RUNTIME_DIR=$work/runtime
export XDG_SESSION_TYPE=x11
export GDK_BACKEND=x11
export GTK_A11Y=atspi
export GTK_USE_PORTAL=0

# Keep screenshots and other user folders inside the temporary directory.
cat >"$XDG_CONFIG_HOME/user-dirs.dirs" <<EOF
XDG_PICTURES_DIR="$work/Pictures"
XDG_DOWNLOAD_DIR="$work/Downloads"
XDG_DOCUMENTS_DIR="$work/Documents"
XDG_DESKTOP_DIR="$work/Desktop"
EOF
mkdir -p "$work/Pictures" "$work/Downloads" "$work/Documents" "$work/Desktop"

cd "$topdir"
status=0
# Hide D-Bus activation chatter, but keep pytest output on the terminal.
exec 3>&1 4>&2
xvfb-run -a -s "-screen 0 1920x1080x24" \
    dbus-run-session -- "$topdir/scripts/run-uitests.sh" --inner-session "$work" "$@" \
    >"$work/session.log" 2>&1 || status=$?
if [ ! -e "$work/started" ]; then
    cat "$work/session.log" >&2
fi
exit "$status"
