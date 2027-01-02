# Flatpak

The L3337 virt-manager Flatpak is a client for virtual machines on this computer. It does not include QEMU or libvirt. Install those host packages, start the system libvirt sockets, and connect to `qemu:///system`.

This guide covers Fedora 45, Ubuntu 26.04, Debian 13, Arch Linux, AlmaLinux 10, and openSUSE Leap 16. Open the section for your distribution and follow it from top to bottom.

- [Fedora 45](#fedora-45)
- [Ubuntu 26.04](#ubuntu-2604)
- [Debian 13](#debian-13)
- [Arch Linux](#arch-linux)
- [AlmaLinux 10](#almalinux-10)
- [openSUSE Leap 16](#opensuse-leap-16)

## What the Flatpak includes

The Flatpak ships the L3337 virt-manager application and the GTK libraries it needs. Local virtual machines still run on the host:

- QEMU/KVM
- libvirt for `qemu:///system`
- permission to use the system libvirt socket

The Flatpak does not use the Flathub QEMU session extension. `qemu:///session` is unsupported.

The published app branch is `stable`. Installing from the `.flatpakref` adds the L3337 virt-manager remote. The Freedesktop runtime comes from Flathub.

## Fedora 45

### One-time setup

Fedora 45 usually already has Flatpak. Install it if needed, then add Flathub for the Freedesktop runtime:

```sh
sudo dnf install flatpak
flatpak remote-add --if-not-exists flathub https://dl.flathub.org/repo/flathub.flatpakrepo
```

Install host QEMU and libvirt, start the system socket, and add your user to the `libvirt` group:

```sh
sudo dnf install qemu-kvm libvirt-daemon-kvm libvirt-daemon-config-network
sudo systemctl enable --now virtqemud.socket
sudo usermod -aG libvirt "$USER"
```

`qemu-kvm` installs the QEMU system emulator for this computer's architecture. On an aarch64 computer, also install `edk2-aarch64`. Other CPU architectures need the matching `qemu-system-*` package.

Log out and back in after the group change. Fedora uses modular libvirt sockets. If the socket is enabled but not active, reboot or start `virtqemud.socket`. Fedora 45 typically uses `/run/libvirt/virtqemud-sock`.

A desktop session can also authorize `qemu:///system` through polkit. SSH sessions and sessions without a polkit agent still need `libvirt` group membership.

### Install

```sh
flatpak install --user --from https://l3337.github.io/virt-manager/io.github.l3337.virt-manager.flatpakref
flatpak run io.github.l3337.virt-manager
```

### Update

```sh
flatpak update --user io.github.l3337.virt-manager
```

GNOME Software can also update the Flatpak. Restart L3337 virt-manager after an update if it is already running. To see the installed version:

```sh
flatpak info io.github.l3337.virt-manager
```

## Ubuntu 26.04

### One-time setup

Ubuntu does not install Flatpak by default. Install Flatpak, then add Flathub for the Freedesktop runtime:

```sh
sudo apt install flatpak
flatpak remote-add --if-not-exists flathub https://dl.flathub.org/repo/flathub.flatpakrepo
```

Log out and back in if the desktop does not show Flatpak apps yet.

Install host QEMU and libvirt, start the system daemon, and add your user to the `libvirt` and `kvm` groups:

```sh
sudo apt install qemu-system libvirt-daemon-system libvirt-clients
sudo systemctl enable --now libvirtd
sudo usermod -aG libvirt,kvm "$USER"
```

`qemu-system` installs the QEMU system emulator for this computer's architecture. On an aarch64 computer, also install `qemu-efi-aarch64`.

Log out and back in after the group change. Ubuntu 26.04 typically uses `/run/libvirt/libvirt-sock`.

### Install

```sh
flatpak install --user --from https://l3337.github.io/virt-manager/io.github.l3337.virt-manager.flatpakref
flatpak run io.github.l3337.virt-manager
```

### Update

```sh
flatpak update --user io.github.l3337.virt-manager
```

The desktop software center can also update the Flatpak. Restart L3337 virt-manager after an update if it is already running. To see the installed version:

```sh
flatpak info io.github.l3337.virt-manager
```

## Debian 13

### One-time setup

Install Flatpak, then add Flathub for the Freedesktop runtime:

```sh
sudo apt install flatpak
flatpak remote-add --if-not-exists flathub https://dl.flathub.org/repo/flathub.flatpakrepo
```

Install host QEMU and libvirt, start the system daemon, and add your user to the `libvirt` and `kvm` groups:

```sh
sudo apt install qemu-system libvirt-daemon-system libvirt-clients
sudo systemctl enable --now libvirtd
sudo usermod -aG libvirt,kvm "$USER"
```

`qemu-system` installs the QEMU system emulator for this computer's architecture. On an aarch64 computer, also install `qemu-efi-aarch64`.

Log out and back in after the group change. Debian 13 typically uses `/run/libvirt/libvirt-sock`.

### Install

```sh
flatpak install --user --from https://l3337.github.io/virt-manager/io.github.l3337.virt-manager.flatpakref
flatpak run io.github.l3337.virt-manager
```

### Update

```sh
flatpak update --user io.github.l3337.virt-manager
```

The desktop software center can also update the Flatpak. Restart L3337 virt-manager after an update if it is already running. To see the installed version:

```sh
flatpak info io.github.l3337.virt-manager
```

## Arch Linux

### One-time setup

Install Flatpak, then add Flathub for the Freedesktop runtime:

```sh
sudo pacman -S flatpak
flatpak remote-add --if-not-exists flathub https://dl.flathub.org/repo/flathub.flatpakrepo
```

Install host QEMU and libvirt, start the system socket, and add your user to the `libvirt` group:

```sh
sudo pacman -S qemu-full libvirt dnsmasq
sudo systemctl enable --now virtqemud.socket
sudo usermod -aG libvirt "$USER"
```

`qemu-full` installs QEMU system emulators, including the emulator for this computer's architecture. On an aarch64 computer, also install the matching UEFI firmware package.

Log out and back in after the group change. Arch Linux typically uses `/run/libvirt/virtqemud-sock`.

A desktop session can also authorize `qemu:///system` through polkit. SSH sessions and sessions without a polkit agent still need `libvirt` group membership.

### Install

```sh
flatpak install --user --from https://l3337.github.io/virt-manager/io.github.l3337.virt-manager.flatpakref
flatpak run io.github.l3337.virt-manager
```

### Update

```sh
flatpak update --user io.github.l3337.virt-manager
```

The desktop software center can also update the Flatpak. Restart L3337 virt-manager after an update if it is already running. To see the installed version:

```sh
flatpak info io.github.l3337.virt-manager
```

## AlmaLinux 10

### One-time setup

GNOME installs often already include Flatpak. Install it if needed, then add Flathub for the Freedesktop runtime:

```sh
sudo dnf install flatpak
flatpak remote-add --if-not-exists flathub https://dl.flathub.org/repo/flathub.flatpakrepo
```

Install host QEMU and libvirt, start the system socket, and add your user to the `libvirt` group:

```sh
sudo dnf install qemu-kvm libvirt-daemon-kvm libvirt-daemon-config-network
sudo systemctl enable --now virtqemud.socket
sudo usermod -aG libvirt "$USER"
```

`qemu-kvm` installs the QEMU system emulator for this computer's architecture. On an aarch64 computer, also install `edk2-aarch64`.

Log out and back in after the group change. AlmaLinux 10 typically uses `/run/libvirt/virtqemud-sock`.

A desktop session can also authorize `qemu:///system` through polkit. SSH sessions and sessions without a polkit agent still need `libvirt` group membership.

### Install

```sh
flatpak install --user --from https://l3337.github.io/virt-manager/io.github.l3337.virt-manager.flatpakref
flatpak run io.github.l3337.virt-manager
```

### Update

```sh
flatpak update --user io.github.l3337.virt-manager
```

GNOME Software can also update the Flatpak. Restart L3337 virt-manager after an update if it is already running. To see the installed version:

```sh
flatpak info io.github.l3337.virt-manager
```

## openSUSE Leap 16

### One-time setup

Install Flatpak, then add Flathub for the Freedesktop runtime:

```sh
sudo zypper install flatpak
flatpak remote-add --if-not-exists flathub https://dl.flathub.org/repo/flathub.flatpakrepo
```

Install host QEMU and libvirt, start the system socket, and add your user to the `libvirt` group:

```sh
sudo zypper install qemu-kvm libvirt
sudo systemctl enable --now virtqemud.socket
sudo usermod -aG libvirt "$USER"
```

`qemu-kvm` installs the QEMU system emulator for this computer's architecture. On an aarch64 computer, also install the matching UEFI firmware package.

Log out and back in after the group change. Leap 16 typically uses `/run/libvirt/virtqemud-sock`.

### Install

```sh
flatpak install --user --from https://l3337.github.io/virt-manager/io.github.l3337.virt-manager.flatpakref
flatpak run io.github.l3337.virt-manager
```

### Update

```sh
flatpak update --user io.github.l3337.virt-manager
```

The desktop software center can also update the Flatpak. Restart L3337 virt-manager after an update if it is already running. To see the installed version:

```sh
flatpak info io.github.l3337.virt-manager
```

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
git submodule update --init --recursive
packaging/flatpak/build.sh
packaging/flatpak/install.sh
flatpak run io.github.l3337.virt-manager
```

The local manifest is a development recipe. It builds from the working tree and exports the `stable` branch. See [CONTRIBUTING.md](../CONTRIBUTING.md#build-the-flatpak).
