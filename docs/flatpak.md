# Flatpak

The L3337 virt-manager Flatpak is a client for virtual machines on this computer. It does not include QEMU or libvirt. Install those host packages, start the system libvirt sockets, and connect to `qemu:///system`.

This guide covers Ubuntu 26.04, Arch Linux, Fedora 45, AlmaLinux 10, openSUSE Leap 16, and Debian 13.

## What the Flatpak includes

The Flatpak ships the L3337 virt-manager application and the GTK libraries it needs. Local virtual machines still run on the host:

- QEMU/KVM
- libvirt for `qemu:///system`
- permission to use the system libvirt socket

The Flatpak does not use the Flathub QEMU session extension. `qemu:///session` is unsupported.

## Install Flatpak and Flathub

Fedora 45 usually already has Flatpak. The other releases need Flatpak, and every release needs the Flathub remote before a published build can be installed.

### Fedora 45

```sh
sudo dnf install flatpak
flatpak remote-add --if-not-exists flathub https://dl.flathub.org/repo/flathub.flatpakrepo
```

### Ubuntu 26.04

Ubuntu does not install Flatpak by default.

```sh
sudo apt install flatpak
flatpak remote-add --if-not-exists flathub https://dl.flathub.org/repo/flathub.flatpakrepo
```

Log out and back in if the desktop does not show Flatpak apps yet.

### Debian 13

```sh
sudo apt install flatpak
flatpak remote-add --if-not-exists flathub https://dl.flathub.org/repo/flathub.flatpakrepo
```

### Arch Linux

```sh
sudo pacman -S flatpak
flatpak remote-add --if-not-exists flathub https://dl.flathub.org/repo/flathub.flatpakrepo
```

### AlmaLinux 10

GNOME installs often already include Flatpak. Add Flathub if it is missing:

```sh
sudo dnf install flatpak
flatpak remote-add --if-not-exists flathub https://dl.flathub.org/repo/flathub.flatpakrepo
```

### openSUSE Leap 16

```sh
sudo zypper install flatpak
flatpak remote-add --if-not-exists flathub https://dl.flathub.org/repo/flathub.flatpakrepo
```

Until a Flathub build is published, build and install from a source checkout with `packaging/flatpak/build.sh` and `packaging/flatpak/install.sh`. See [INSTALL.md](../INSTALL.md).

## Install host libvirt and QEMU

Install the host packages, start the system sockets, then add your user to the `libvirt` group. Log out and back in after the group change.

### Fedora 45

```sh
sudo dnf install qemu-kvm libvirt-daemon-kvm libvirt-daemon-config-network
sudo systemctl enable --now virtqemud.socket
sudo usermod -aG libvirt "$USER"
```

Fedora uses modular libvirt sockets. If the socket is enabled but not active, reboot or start `virtqemud.socket`.

### AlmaLinux 10

```sh
sudo dnf install qemu-kvm libvirt-daemon-kvm libvirt-daemon-config-network
sudo systemctl enable --now virtqemud.socket
sudo usermod -aG libvirt "$USER"
```

### Arch Linux

```sh
sudo pacman -S qemu-full libvirt dnsmasq
sudo systemctl enable --now virtqemud.socket
sudo usermod -aG libvirt "$USER"
```

### openSUSE Leap 16

```sh
sudo zypper install qemu-kvm libvirt
sudo systemctl enable --now virtqemud.socket
sudo usermod -aG libvirt "$USER"
```

### Ubuntu 26.04

```sh
sudo apt install qemu-system-x86 libvirt-daemon-system libvirt-clients
sudo systemctl enable --now libvirtd
sudo usermod -aG libvirt,kvm "$USER"
```

### Debian 13

```sh
sudo apt install qemu-system-x86 libvirt-daemon-system libvirt-clients
sudo systemctl enable --now libvirtd
sudo usermod -aG libvirt,kvm "$USER"
```

On Fedora, AlmaLinux, and Arch, a desktop session can also authorize `qemu:///system` through polkit. SSH sessions and sessions without a polkit agent still need `libvirt` group membership.

## If the app reports missing host packages

When the Flatpak cannot find host QEMU, cannot see a system libvirt socket, or cannot connect to `qemu:///system`, it shows an error that points back to this guide. That check runs on every launch, including after `qemu:///system` has already been saved. Missing Flatpak access to `/run/libvirt` produces the same error.

Check these items in order:

1. Host QEMU and libvirt packages are installed.
2. The system libvirt socket is running.
3. Your user is in the `libvirt` group, and you have logged out and back in.
4. On a desktop, a polkit prompt can authorize the connection if group membership is not in use.

Useful checks:

```sh
ls /usr/bin/qemu-system-* /usr/bin/qemu-kvm /usr/libexec/qemu-kvm
ls /run/libvirt/libvirt-sock /run/libvirt/virtqemud-sock
systemctl status libvirtd virtqemud.socket
id
```

Debian 13 and Ubuntu 26.04 typically use `/run/libvirt/libvirt-sock`. Fedora 45, AlmaLinux 10, Arch Linux, and Leap 16 typically use `/run/libvirt/virtqemud-sock`.

## Permissions

The Flatpak needs host access because QEMU runs outside the sandbox.

- Home directory access keeps ISO and disk paths as real host paths. `qemu:///system` cannot open sandbox-only paths.
- Read-only host OS and host config access lets Easy Mode find host QEMU, `qemu.conf`, and graphics helpers.
- `~/.config/gtk-3.0` is needed on KDE so the app can read GTK 3 colors after Flatpak remaps the config directory.
- USB access is for USB redirection. DRI access is for SPICE GL.
- SSH agent access is for remote libvirt connections. Home access also covers `~/.ssh`.

Keep ISO files and VM disks under your home directory. For a folder outside home, grant a one-off override:

```sh
flatpak override --user --filesystem=/path/to/isos:ro io.github.l3337.virt-manager
```

USB redirection also needs the host udev rules or groups your distribution requires.

SELinux on Fedora and AlmaLinux, and AppArmor on Ubuntu, Debian, and Leap, can still deny socket or disk access. If connect or start fails after the group setup, check `ausearch` or `journalctl` for denials.

## Known limits

- The default libvirt disk folder `/var/lib/libvirt/images` is outside the sandbox. Easy Mode uses `~/VMs` when that folder is not available.
- libguestfs inspection is not included.
- The tray icon may be missing on desktops that only expose `org.freedesktop.StatusNotifierWatcher`.
- Generated Windows Easy Mode ISOs are written under `~/.cache/virt-manager/boot` so host QEMU can open them.

## Local build

From a source checkout:

```sh
packaging/flatpak/build.sh
packaging/flatpak/install.sh
flatpak run io.github.l3337.virt-manager
```

The local manifest is a development recipe. It builds from the working tree and is not the Flathub submission manifest.

## Flathub submission checklist

A later Flathub submission should be prepared and opened by a human. The submission repository needs:

- The latest Freedesktop runtime at submission time
- A git or archive source, not a local directory source
- The Flathub shared-modules submodule
- Screenshots of this application from a tag or commit URL
- A note that host libvirt and QEMU are required
- A lint-clean manifest, AppStream file, and built repository

Stable Flathub also expects a stable release. The current tree is still the 0.99.0 alpha.
