<p align="center">
  <img src="data/icons/scalable/apps/io.github.l3337.virt-manager.svg" width="112" height="112" alt="Cyborg pig logo for L3337 virt-manager">
</p>

# L3337 Virtual Machine Manager

A fork of [virt-manager](https://github.com/virt-manager/virt-manager) with
a beautiful modern UI and simplified workflows. All of the original
functionality and workflows of virt-manager are still available.

This project can be installed alongside the original virt-manager, but you
should not have both open at the same time while changing the same VMs.

## Contents

- [Gallery](#gallery)
  - [Manage your virtual machines](#manage-your-virtual-machines)
  - [Create a Linux VM](#create-a-linux-vm)
  - [Use a Linux desktop VM](#use-a-linux-desktop-vm)
  - [Play games in a Linux VM](#play-games-in-a-linux-vm)
  - [Create a Windows VM](#create-a-windows-vm)
- [Key Differences](#key-differences)
- [Installation](#installation)
  - [Flatpak](#flatpak)
  - [Fedora RPM](#fedora-rpm)
  - [Enterprise Linux 10](#enterprise-linux-10)
  - [Debian 13](#debian-13)
- [Project Non-Goals](#project-non-goals)

## Gallery

A short walk through managing virtual machines, creating a new one, and
using it as a desktop, for games, or for Windows.

### Manage your virtual machines

<p align="center">
  <img src="assets/screenshots/main-window.png" alt="Manager window listing virtual machines with CPU, memory, disk, and network meters" width="100%">
  <br>
  <sub>The manager window lists every VM with live CPU, memory, disk, and network meters, plus labeled controls for New, Open, Start, Pause, and Shut Down.</sub>
</p>

### Create a Linux VM

<p align="center">
  <img src="assets/screenshots/new-vm-linux.png" alt="Easy Mode Setup step for a Linux virtual machine, with Desktop, Gaming, and Server choices" width="100%">
  <br>
  <sub>Easy Mode asks how you will use a Linux VM, then fills in memory, processors, graphics, and disk size. Advanced Mode is still there when you need the original workflow.</sub>
</p>

### Use a Linux desktop VM

<p align="center">
  <img src="assets/screenshots/vm-youtube.png" alt="Linux virtual machine showing YouTube, with the VM toolbar on the right" width="100%">
  <br>
  <sub>A Linux desktop VM for everyday apps. The VM toolbar can sit on the left, right, top, or bottom, and disk and network activity lights stay in view.</sub>
</p>

### Play games in a Linux VM

<p align="center">
  <img src="assets/screenshots/vm-steam.png" alt="Linux gaming virtual machine running Steam" width="100%">
  <br>
  <sub>A Linux gaming VM running Steam. Easy Mode can turn on 3D graphics, a gaming mouse, and a shared games folder.</sub>
</p>

<p align="center">
  <img src="assets/screenshots/vm-xonotic.png" alt="Linux gaming virtual machine running Xonotic, with the VM toolbar along the top" width="100%">
  <br>
  <sub>Play a 3D game in the VM. Here the toolbar is along the top, leaving the sides of the guest display clear.</sub>
</p>

### Create a Windows VM

<p align="center">
  <img src="assets/screenshots/new-vm-windows.png" alt="Easy Mode Windows install step with automatic install, edition, product key, and local account fields" width="100%">
  <br>
  <sub>Windows Easy Mode can install Windows 10 or 11 automatically, including the virtio disk drivers, SPICE tools, and guest agent.</sub>
</p>

<p align="center">
  <img src="assets/screenshots/vm-windows11-unattended-install.png" alt="Windows 11 unattended install in progress in the VM console" width="100%">
  <br>
  <sub>Leave Windows Setup running. Easy Mode answers the installer and loads the drivers the VM needs.</sub>
</p>

<p align="center">
  <img src="assets/screenshots/vm-windows11.png" alt="Windows 11 desktop in a virtual machine, with File Explorer and a command prompt open" width="100%">
  <br>
  <sub>A Windows 11 VM after unattended install, ready to use.</sub>
</p>

## Key Differences

* A more modern UI, with a greatly improved style and cleaned-up menus and
  controls
* Easy Mode for VM creation, with access to the original workflow through
  Advanced Mode
* Simple gaming and 3D options for Linux VMs, including the Venus Vulkan
  graphics driver and a gaming mouse
* VM window: improved controls, a configurable toolbar position, and more
  efficient use of toolbar space
* Unattended Windows install that sets up the required SPICE, VirtIO, and
  QEMU drivers and agents
  * No 3D by default yet. The GPU drivers are highly experimental and only
    available in unsigned form at the time of this writing, but you can install
    them yourself

# Installation

## Flatpak

The Flatpak is the public install path. It needs libvirt and QEMU on the
host. Setup for each supported distribution, including host packages,
install, and updates, is in [docs/flatpak.md](docs/flatpak.md).

## Fedora RPM

The Fedora package installs beside distribution virt-manager. Build it
from a checkout with `packaging/rpm/build.sh`. After a signed release is
published, Fedora 44 and Fedora 45 can also install it from the RPM
repository on GitHub Pages. See [INSTALL.md](INSTALL.md).

## Enterprise Linux 10

The el10 package installs beside distribution virt-manager. After a
signed release is published, AlmaLinux 10, Rocky Linux 10, RHEL 10, and
CentOS Stream 10 can install it from the RPM repository on GitHub Pages.
New VMs on el10 default to VNC. See [INSTALL.md](INSTALL.md).

## Debian 13

The Debian package installs beside distribution virt-manager. Build it
from a checkout with `packaging/debian/build.sh`. After a signed release
is published, Debian 13 and Ubuntu 26.04 can also install it from the
APT repository on GitHub Pages. Start the GUI without `sudo`. Local VMs
need `libvirt-daemon-system`, which `apt` normally installs as a
Recommend. Managing local VMs without a sudo password needs membership
in the `libvirt` and `kvm` groups, or desktop polkit. See
[INSTALL.md](INSTALL.md).

# Project Non-Goals

A port to GTK4 was evaluated and turned out to be infeasible because the SPICE
GTK dependencies currently work only with GTK3, which cannot be mixed with GTK4.

That means:
* We would need to fork the GTK3 dependencies and migrate them to GTK4, or
  wait for the project owners to do it.
* More likely, we would rewrite the app from the ground up with different
  technology choices, but that has not been seriously evaluated yet.

Until a future direction is chosen, this project is considered stable and in
maintenance mode.

