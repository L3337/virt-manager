# L3337 Virtual Machine Manager

A fork of [virt-manager](https://github.com/virt-manager/virt-manager) with
a beautiful modern UI and simplified workflows.  All of the original
functionality and workflows of virt-manager are still available.

Note that this project can be installed alongside the original virt-manager,
but that you should not have them both open at the same time making changes to
the same VMs, for obvious reasons.

## Gallery

TODO

## Key Differences

* A more modern UI with a greatly improved style, and cleaned up menus and
  controls
* Easy Mode for VM creation, with access to the original workflow through
  "Advanced Mode"
* Simple to use gaming/3D options for Linux VMs to use the Venus Vulkan
  graphics driver and a gaming mouse configuration
* VM window: Improved control ergonomics, configurable tool bar position and
  much more efficient use of tool bar space
* Unattended install of Windows that pre-installs the required SPICE, VirtIO
  and Qemu drivers and agents for an optimal experience.
  * No 3D by default yet, the GPU drivers are highly experimental and only
    available in unsigned form at the time of this writing, but you can install
    them yourself

# Installation

## Flatpak

TODO

## Fedora COPR

TODO

# Project Non-Goals

A port to GTK4 was evaluated, and turned out to be infeasible because SPICE GTK
dependencies currently only working with GTK3, which cannot be mixed with GTK4.

Which means:
* Either we would need to fork the GTK3 dependnencies and migrate to GTK4, or
  wait for / work with the project owners to do it.
* More likely, we would choose to do a from-the-ground-up rewrite using
  different technology choices, but this has not been seriously evaluated yet.

Therefore, this project is current considered stable and in maintenance mode,
until a future direction has been chosen.

