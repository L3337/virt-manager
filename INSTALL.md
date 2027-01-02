# Install

## Contents

- [Fedora](#fedora)
- [Enterprise Linux](#enterprise-linux)
- [Debian and Ubuntu](#debian-and-ubuntu)
- [Flatpak](#flatpak)

**L3337 virt-manager** is a fork of virt-manager. The public packages
install beside distribution virt-manager as `/usr/bin/l3337-virt-manager`.
Local virtual machines still need host libvirt and QEMU, and should
connect to `qemu:///system`.

Install from the signed repositories on
[GitHub Pages](https://l3337.github.io/virt-manager).

To build or run from a source checkout, see
[CONTRIBUTING.md](CONTRIBUTING.md).

## Fedora

These commands work on Fedora 44 and Fedora 45. Add the signed RPM
repository, then install `l3337-virt-manager`:

```sh
curl -fsSL https://l3337.github.io/virt-manager/rpm/l3337-virt-manager-fedora.repo \
  | sudo tee /etc/yum.repos.d/l3337-virt-manager.repo
sudo dnf install l3337-virt-manager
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

`qemu-kvm` installs the QEMU system emulator for this computer's
architecture. On an aarch64 computer, also install UEFI firmware:

```sh
sudo dnf install edk2-aarch64
```

To create a virtual machine for another CPU architecture, install the
matching `qemu-system-*` package, and for aarch64 also `edk2-aarch64`.
See [docs/cpu-architecture.md](docs/cpu-architecture.md).

## Enterprise Linux

These commands work on AlmaLinux 10, Rocky Linux 10, RHEL 10, and
CentOS Stream 10. Add the signed RPM repository, then install
`l3337-virt-manager`:

```sh
curl -fsSL https://l3337.github.io/virt-manager/rpm/l3337-virt-manager-el10.repo \
  | sudo tee /etc/yum.repos.d/l3337-virt-manager.repo
sudo dnf install l3337-virt-manager
```

New VMs on el10 default to VNC. AlmaLinux 10 can still use SPICE when
`spice-gtk3` is installed. RHEL 10 does not ship `spice-gtk3`.

To create and run local virtual machines, install libvirt and QEMU,
start the system socket, and add your user to the `libvirt` group:

```sh
sudo dnf install qemu-kvm libvirt-daemon-kvm libvirt-daemon-config-network
sudo systemctl enable --now libvirtd.service virtqemud.socket
sudo usermod -aG libvirt "$USER"
sudo usermod -aG kvm "$USER"
```

`qemu-kvm` installs the QEMU system emulator for this computer's
architecture. On an aarch64 computer, also install `edk2-aarch64`.
Other CPU architectures need the matching `qemu-system-*` package.

Log out and back in after the group change. Then connect to
`qemu:///system`.

## Debian and Ubuntu

These commands work on Debian 12 and later, and Ubuntu 24.04 and later.
Add the signed APT repository, then install `l3337-virt-manager`. `curl`
may not be installed by default on Ubuntu.

```sh
curl -fsSL https://l3337.github.io/virt-manager/debian/l3337-virt-manager.gpg \
  | sudo tee /usr/share/keyrings/l3337-virt-manager.gpg >/dev/null
echo "deb [signed-by=/usr/share/keyrings/l3337-virt-manager.gpg] https://l3337.github.io/virt-manager/debian stable main" \
  | sudo tee /etc/apt/sources.list.d/l3337-virt-manager.list
sudo apt update
sudo apt install l3337-virt-manager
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
sudo apt install qemu-system libvirt-daemon-system libvirt-clients
sudo systemctl enable --now libvirtd
sudo usermod -aG libvirt,kvm "$USER"
```

`qemu-system` installs the QEMU system emulator for this computer's
architecture. On an aarch64 computer, also install UEFI firmware:

```sh
sudo apt install qemu-efi-aarch64
```

To create a virtual machine for another CPU architecture, install the
matching `qemu-system-*` package, and for aarch64 also `qemu-efi-aarch64`.
See [docs/cpu-architecture.md](docs/cpu-architecture.md).

Log out and back in after the group change. `newgrp` is not enough
for a GUI session. Then connect to `qemu:///system`.

A desktop session can also authorize `qemu:///system` through polkit.
SSH sessions and sessions without a polkit agent still need `libvirt`
group membership.

## Flatpak

The Flatpak talks to the host `qemu:///system` libvirt instance and
does not use the Flathub QEMU session extension. Host setup, install,
updates, permissions, and troubleshooting are in
[docs/flatpak.md](docs/flatpak.md).
