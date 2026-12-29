# L3337 Virtual Machine Manager

A fork of [virt-manager](https://github.com/virt-manager/virt-manager) with
the goal of modernizing the UI and making more user friendly.

Note that this project can be installed alongside the original virt-manager,
but that you should not have them both open at the same time making changes to
the same VMs.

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

