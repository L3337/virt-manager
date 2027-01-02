# CPU architecture and emulation

A virtual machine uses a CPU architecture. On a typical install, that
architecture matches this computer. QEMU can also run a guest for another
architecture. That guest uses software emulation and is much slower than a
native virtual machine.

Easy Mode creates a virtual machine for this computer's architecture. Use
Advanced Mode to create a virtual machine for another architecture.

## Create a native virtual machine

Install the QEMU system emulator for this computer. See [INSTALL.md](../INSTALL.md).
On an aarch64 computer, also install UEFI firmware such as `edk2-aarch64` or
`qemu-efi-aarch64`.

Then create the VM in Easy Mode or Advanced Mode. Choose install media for
this computer's architecture. For example, an aarch64 computer needs an
aarch64 ISO.

## Create a virtual machine for another architecture

1. Install the matching QEMU system emulator. On Fedora, that is a
   `qemu-system-*` package such as `qemu-system-aarch64`.
2. For aarch64 guests, also install UEFI firmware such as `edk2-aarch64`.
3. Open **New**, then **Advanced Mode**.
4. Choose the install media. If the media architecture can be detected,
   Advanced Mode selects that architecture.
5. If detection does not run, open **CPU architecture** and choose the
   architecture yourself.
6. Finish creating the VM. Expect software emulation and slower performance.

The Architecture list shows only architectures that libvirt can run on this
computer. If the architecture you need is missing, the matching QEMU package
is not installed.

## Install media and disk images

Use local install media for an ISO or another installer image.

Use **Import existing disk image** for a disk that already has an operating
system, including many `.img`, `.qcow2`, and `.raw` files. Fedora aarch64
Workstation disk images are published as `.raw.xz`. Decompress that file and
import the `.raw` disk. A Raspberry Pi or appliance disk image belongs on the
Import path. It is not installer media.

## After the VM exists

The VM Overview page shows the guest architecture, this computer's
architecture, the emulator, and whether the VM uses hardware virtualization
or software emulation.

Architecture is chosen when the VM is created. Changing it later would
invalidate firmware, machine type, devices, and the installed operating
system.
