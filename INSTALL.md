# Install

## Contents

- [User](#user)
  - [Fedora](#fedora)
  - [Enterprise Linux](#enterprise-linux)
  - [Debian and Ubuntu](#debian-and-ubuntu)
  - [Flatpak](#flatpak)
- [Developer](#developer)
  - [Run from a git checkout](#run-from-a-git-checkout)
  - [Fedora system packages](#fedora-system-packages)
  - [Debian and Ubuntu system packages](#debian-and-ubuntu-system-packages)
  - [Arch Linux system packages](#arch-linux-system-packages)
  - [Build the RPM](#build-the-rpm)
  - [Build the Debian package](#build-the-debian-package)
  - [Build the Flatpak](#build-the-flatpak)
  - [Install with Meson](#install-with-meson)
  - [Prerequisite software](#prerequisite-software)
  - [Optional software](#optional-software)
  - [Publishing a release](#publishing-a-release)

## User

**L3337 virt-manager** is a fork of virt-manager. The public packages
install beside distribution virt-manager as `/usr/bin/l3337-virt-manager`.
Local virtual machines still need host libvirt and QEMU, and should
connect to `qemu:///system`.

Install from the signed repositories on
[GitHub Pages](https://l3337.github.io/virt-manager).

### Fedora

These commands work on Fedora 44 and Fedora 45. Add the signed RPM
repository, then install `l3337-virt-manager`:

```sh
curl -fsSL https://l3337.github.io/virt-manager/rpm/l3337-virt-manager-fedora.repo \
  | sudo tee /etc/yum.repos.d/l3337-virt-manager.repo
sudo dnf install l3337-virt-manager
l3337-virt-manager
```

To create and run local virtual machines, install libvirt and QEMU,
start the system socket, and add your user to the `libvirt` group:

```sh
sudo dnf install libvirt-daemon-kvm qemu-kvm libvirt-daemon-config-network
sudo systemctl enable --now virtqemud.socket
sudo usermod -aG libvirt "$USER"
```

Log out and back in after the group change. Then connect to
`qemu:///system`.

### Enterprise Linux

These commands work on AlmaLinux 10, Rocky Linux 10, RHEL 10, and
CentOS Stream 10. Add the signed RPM repository, then install
`l3337-virt-manager`:

```sh
curl -fsSL https://l3337.github.io/virt-manager/rpm/l3337-virt-manager-el10.repo \
  | sudo tee /etc/yum.repos.d/l3337-virt-manager.repo
sudo dnf install l3337-virt-manager
l3337-virt-manager
```

New VMs on el10 default to VNC. AlmaLinux 10 can still use SPICE when
`spice-gtk3` is installed. RHEL 10 does not ship `spice-gtk3`.

To create and run local virtual machines, install libvirt and QEMU,
start the system socket, and add your user to the `libvirt` group:

```sh
sudo dnf install qemu-kvm libvirt-daemon-kvm libvirt-daemon-config-network
sudo systemctl enable --now virtqemud.socket
sudo usermod -aG libvirt "$USER"
```

Log out and back in after the group change. Then connect to
`qemu:///system`.

### Debian and Ubuntu

These commands work on Debian 13 and Ubuntu 26.04. Add the signed APT
repository, then install `l3337-virt-manager`. `curl` may not be
installed by default on Ubuntu.

```sh
curl -fsSL https://l3337.github.io/virt-manager/debian/l3337-virt-manager.gpg \
  | sudo tee /usr/share/keyrings/l3337-virt-manager.gpg >/dev/null
echo "deb [signed-by=/usr/share/keyrings/l3337-virt-manager.gpg] https://l3337.github.io/virt-manager/debian stable main" \
  | sudo tee /etc/apt/sources.list.d/l3337-virt-manager.list
sudo apt update
sudo apt install l3337-virt-manager
l3337-virt-manager
```

Start `l3337-virt-manager` from the desktop or a normal terminal.
`sudo` drops the desktop session bus, and viewing a VM then fails.

Local virtual machines need host QEMU and libvirt. `apt` normally
installs `libvirt-daemon-system` as a Recommend of
`l3337-virt-manager`. If this is a live USB, the package was
installed with `--no-install-recommends`, or `apt` skipped that
Recommend, install the daemon explicitly:

```sh
sudo apt install libvirt-daemon-system
```

On Ubuntu, installing `libvirt-daemon-system` adds `sudo` users to
the `libvirt` group. Log out and back in after that install so the
current session picks up the new group membership.

On Debian, and on Ubuntu if you still need group membership, install
host QEMU and libvirt if needed, start the system daemon, and add
your user to the `libvirt` and `kvm` groups:

```sh
sudo apt install qemu-system-x86 libvirt-daemon-system libvirt-clients
sudo systemctl enable --now libvirtd
sudo usermod -aG libvirt,kvm "$USER"
```

Log out and back in after the group change. `newgrp` is not enough
for a GUI session. Then connect to `qemu:///system`.

A desktop session can also authorize `qemu:///system` through polkit.
SSH sessions and sessions without a polkit agent still need `libvirt`
group membership.

### Flatpak

The Flatpak talks to the host `qemu:///system` libvirt instance and
does not use the Flathub QEMU session extension. Host setup, install,
updates, permissions, and troubleshooting are in
[docs/flatpak.md](docs/flatpak.md).

## Developer

These steps build and run L3337 virt-manager from a source checkout.

### Run from a git checkout

`virt-manager` can be run from the source tree after its dependencies
are installed:

```sh
python3 -m venv venv
source venv/bin/activate
pip install -e .
./virt-manager --debug
```

`pip` installs the Python packages listed in [pyproject.toml](pyproject.toml)
and [requirements.txt](requirements.txt): PyGObject, libvirt-python,
requests, and argcomplete. Optional test tools are in
[requirements-dev.txt](requirements-dev.txt).

PyGObject and libvirt-python are published on PyPI as source packages, so
`pip install` compiles them. That build needs a C compiler and development
headers. If pip reports that a C or C++ compiler is missing, install the
build packages listed for your distro below and rerun `pip install -e .`.

Some dependencies cannot be installed with pip. Those are the GTK libraries
and GObject introspection typelibs that PyGObject loads at runtime, plus a
few system tools. Install the distro packages below before running
`pip install`.

The other git wrappers, `./virt-install`, `./virt-clone`, and `./virt-xml`,
work the same way. See [CONTRIBUTING.md](CONTRIBUTING.md) for more debug
and test tips.

The automated UI tests need additional distro packages, including dogtail,
Xvfb, and openbox. See the
[UI tests section of CONTRIBUTING.md](CONTRIBUTING.md#ui-tests).

### Fedora system packages

Install the system libraries pip cannot provide, plus the compiler and
headers needed to build PyGObject and libvirt-python:

```sh
sudo dnf install \
  gtk3 libvirt-glib gtk-vnc2 spice-gtk3 vte291 gtksourceview4 \
  libosinfo python3-libxml2 dconf glib2 xorriso libvirt-client \
  gcc python3-devel pkgconf-pkg-config \
  gobject-introspection-devel cairo-gobject-devel libvirt-devel
```

To create and run local virtual machines, also install libvirt and QEMU:

```sh
sudo dnf install libvirt-daemon-kvm qemu-kvm libvirt-daemon-config-network
sudo systemctl enable --now virtqemud.socket
```

### Debian and Ubuntu system packages

Install the system libraries pip cannot provide, plus the compiler and
headers needed to build PyGObject and libvirt-python:

```sh
sudo apt install \
  gir1.2-gtk-3.0 gir1.2-libvirt-glib-1.0 gir1.2-libosinfo-1.0 \
  gir1.2-gtk-vnc-2.0 gir1.2-gtksource-4 gir1.2-vte-2.91 \
  gir1.2-spiceclientgtk-3.0 python3-libxml2 libosinfo-bin \
  libglib2.0-bin dconf-gsettings-backend xorriso libvirt-clients \
  gcc python3-dev pkg-config libgirepository-2.0-dev \
  libcairo2-dev libvirt-dev
```

On older Debian or Ubuntu releases, `libgirepository-2.0-dev` may be named
`libgirepository1.0-dev`.

### Arch Linux system packages

Install the system libraries pip cannot provide, plus the compiler and
headers needed to build PyGObject and libvirt-python:

```sh
sudo pacman -S \
  gtk3 libvirt-glib gtk-vnc spice-gtk vte3 gtksourceview4 \
  libosinfo python-libxml2 dconf glib2 libisoburn cpio \
  gcc pkgconf gobject-introspection cairo libvirt
```

### Build the RPM

The Fedora and Enterprise Linux package is named `l3337-virt-manager`.
Build it from this checkout:

```sh
packaging/rpm/build.sh
sudo dnf install packaging/rpm/out/l3337-virt-manager-*.rpm
l3337-virt-manager
```

### Build the Debian package

Build the Debian package from this checkout:

```sh
sudo apt install debhelper dh-python gettext meson ninja-build python3-docutils dpkg-dev
packaging/debian/build.sh
sudo apt install ./packaging/debian/out/l3337-virt-manager_*.deb
l3337-virt-manager
```

### Build the Flatpak

Build and install the Flatpak from this checkout:

```sh
git submodule update --init --recursive
packaging/flatpak/build.sh
packaging/flatpak/install.sh
flatpak run io.github.l3337.virt-manager
```

The local repo contains only this app. `install.sh` adds the Flathub remote
if needed, installs `org.freedesktop.Platform` 26.08, and then installs
`io.github.l3337.virt-manager//stable`.

### Install with Meson

To install the software into `/usr/local` (usually), you can do:

```sh
meson setup build
meson install -C build
```

Meson also needs `gettext`, `python3-devel` or the distro equivalent, and
`python3-docutils` to build man pages.

### Prerequisite software

A detailed RPM dependency list can be found in
[virt-manager.spec.in](virt-manager.spec.in).

Minimum version requirements of major components:

   - gettext >= 0.19.6
   - python >= 3.9
   - gtk3 >= 3.22
   - libvirt-python >= 0.6.0
   - pygobject3 >= 3.31.3
   - libosinfo >= 0.2.10
   - gtksourceview >= 3

On Debian or Ubuntu based distributions, you need to install the
`gobject-introspection` bindings for some dependencies like `libvirt-glib`
and `libosinfo`. Look for package names that start with `'gir'`, for example
`gir1.2-libosinfo-1.0`.

### Optional software

`virt-manager` can optionally use [libguestfs](http://libguestfs.org/)
for inspecting the guests.  For this, `python-libguestfs` >= 1.22 is needed.

### Publishing a release

Push a `v*` tag that matches `meson.build`, for example `v5.1.1`.
`.github/workflows/publish-release.yml` then builds the Flatpak, RPMs, and
Debian package, publishes the Flatpak remote, Debian APT repository, and
RPM repositories to GitHub Pages, and creates the GitHub Release.

One-time setup before the first publish:

1. Enable GitHub Pages for this repository and set Source to GitHub Actions.
2. Run `packaging/flatpak/generate-signing-key.sh`.
3. Add repository secrets `FLATPAK_GPG_PRIVATE_KEY` and
   `FLATPAK_GPG_KEY_ID` from that key.
4. Run `packaging/debian/generate-signing-key.sh`.
5. Add repository secret `DEBIAN_GPG_PRIVATE_KEY` with the contents of
   `packaging/debian/signing/private.asc`, and secret `DEBIAN_GPG_KEY_ID`
   with the fingerprint printed by that script.
6. Run `packaging/rpm/generate-signing-key.sh`.
7. Add repository secret `RPM_GPG_PRIVATE_KEY` with the contents of
   `packaging/rpm/signing/private.asc`, and secret `RPM_GPG_KEY_ID`
   with the fingerprint printed by that script.
8. After a COPR project exists, optionally add `COPR_LOGIN` and
   `COPR_TOKEN` repository secrets so a release tag also starts a COPR
   rebuild.

To publish an existing tag again, run the Publish release workflow and
enter the tag name.
