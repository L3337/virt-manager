# Easy Mode: create a virtual machine

Easy Mode is the short path for creating a Linux virtual machine, or a Windows 10 or Windows 11 virtual machine, from installer media. Easy Mode creates a virtual machine for this computer's CPU architecture. On an aarch64 computer, Windows Easy Mode uses Windows 11. Linux Easy Mode asks how you will use the VM, then chooses memory, processors, disk size, and a few display choices. Linux Easy Mode has three steps: **System**, **Setup**, and **Review**. Windows Easy Mode adds a **Windows install** step and uses Virtio 2D, a desktop mouse, and a screen that is scaled to fit the window.

For a full Linux gaming setup, follow [gaming.md](gaming.md). For Windows, follow [windows-easy-mode.md](windows-easy-mode.md).

Easy Mode and Advanced Mode split on the first step. Use **Advanced Mode** when you need network install, an existing disk, a container, a remote host, Windows 7, Windows 8.1, Windows Server, another CPU architecture, or custom hardware. Later Easy Mode steps stay on the Easy Mode path.

On the **Review** step, you can turn on **Customize configuration before install**. That opens the same hardware window as Advanced Mode, so you can change extra devices before the install starts.

## Which systems Easy Mode supports

Linux installers usually include the drivers a virtual machine needs. Windows 10 and Windows 11 can use Easy Mode because it loads the virtio disk drivers and can install Windows automatically.

If the ISO is Windows 7, Windows 8.1, Windows Server, FreeBSD, or another unsupported system, Easy Mode offers to continue in Advanced Mode and keeps the name and ISO you already chose.

If the install media is for a different CPU architecture than this computer, Easy Mode offers Advanced Mode and keeps the name, media, and detected architecture.

If the ISO cannot be identified, choose the operating system yourself. Linux, Windows 10, and Windows 11 stay in Easy Mode.

## Choosing an ISO

Click **Browse** and pick the install media you downloaded. The selector shows `.iso`, installer `.img`, and disk images such as `.raw` and `.qcow2`, including a compressed `.raw.xz` download. The file can stay in your Downloads folder. Easy Mode does not copy large install media.

Use an `.iso` or installer `.img` to install an operating system. A `.raw`, `.qcow2`, or other disk image already contains an installed system. Easy Mode offers Advanced Mode so you can import that disk. If the download is compressed, such as `.raw.xz`, decompress it first and then import the `.raw` file. Architecture notes are in [cpu-architecture.md](cpu-architecture.md).

If the virtual machine is not allowed to open that file, Easy Mode can offer to allow access.

## How you will use the VM

Linux Easy Mode asks how you will use the VM.

**Desktop** is for web, office, and everyday apps.

**Gaming or 3D apps** is for games and other programs that need stronger 3D and a mouse that can look around.

**Server or text install** is for a VM with no graphical desktop.

This choice sets the starting memory, processor count, graphics, mouse, and window behavior. You can still change those on the same **Setup** step. Expand **Display and input** to change graphics, mouse, or window behavior.

Windows Easy Mode skips that question. Windows 10 and Windows 11 use Virtio 2D, a desktop mouse, and a screen that is scaled to fit the window. After the guest tools are installed, the Windows screen can also follow the window.

## Memory and processors

Easy Mode starts with a share of this computer's processor cores and memory:

- Desktop: about one quarter
- Gaming or 3D apps: about one half
- Server or text install: about one tenth

Those amounts also have a minimum and a maximum. The maximum is half of this computer, or 8 processors and 16 GiB of memory, whichever is less. Easy Mode also leaves some cores and memory for the host.

Windows 10 and Windows 11 also keep the memory and disk floors recommended for that Windows version.

The wizard shows how many cores and threads this computer has. A core is a real processor. A thread is an extra hardware slot on that core. Prefer not to give the VM more processors than this computer has cores. Using more can slow down both the VM and the host.

You can change the numbers. If you change the use later, Easy Mode updates memory and processors only when you have not already edited them.

The VM is created with one processor socket and one thread per core. That layout works with more guest operating systems than giving each processor its own socket.

## Where VM disks are stored

A new virtual machine needs a disk image. On many systems the usual folder is `/var/lib/libvirt/images`, which often lives on the smaller system disk.

Easy Mode shows the folder and how much free space it has. Use **Change folder** to put VM disks on a larger disk, such as a folder under your home directory.

Easy Mode does not move an existing default folder that already contains other virtual machines.

The disk holds the operating system. Large game downloads can go in a shared games folder instead of a very large VM disk.

## Games folder

For a Linux gaming VM, Easy Mode can share one folder on this computer with the VM. The usual folder on this computer is `~/Games`. You can choose another folder. Inside the VM, that host folder is mounted at `/mnt/games`.

This is a dedicated games folder. Easy Mode does not share a Steam library that is already used on this computer.

After Linux is installed, mount the host folder inside the VM. The full steps are in [games-folder.md](games-folder.md). The share name is `games`, and the VM mount point is `/mnt/games`.

The VM can write to the shared folder. Choose a folder meant for games, not a folder that holds unrelated personal files.

The virtual machine also needs permission to open the games folder. Easy Mode can offer to allow access.

Windows Easy Mode does not add that shared folder yet. After Windows is installed, you can add a virtiofs share later. The steps are in [windows-easy-mode.md](windows-easy-mode.md).

## VirGL, Venus, and Virtio 2D

Linux desktops such as GNOME and KDE use 3D graphics. Easy Mode turns on **VirGL** by default. VirGL uses the host graphics card to draw the guest desktop. VirGL supports OpenGL only.

**Venus** supports OpenGL and Vulkan. It can help some games. It is experimental. This computer may need extra setup before it works, and a guest can start and then show a black screen if that setup is missing. Leave Venus unselected unless you want it.

Venus is not DRM native context. DRM native context is a different graphics driver. Easy Mode does not offer DRM native context yet.

Starting a VM with Venus can make another already running VM lose its picture, including a VM that is using VirGL. Restarting the guest is not enough. Shut the affected VM completely off, then start it again.

**Virtio 2D** is the Virtio display with 3D turned off. It is enough for a server or text install. Use it if 3D does not work on this computer. Easy Mode scales a Virtio 2D display to fit the VM window, so a guest screen that is larger than the window stays fully visible.

If this computer cannot run VirGL, Easy Mode uses Virtio 2D and explains why.

Windows Easy Mode defaults to Virtio 2D. After the VM exists, the Video page can still offer VirGL or Venus. Those Windows modes need experimental guest drivers. See [windows-easy-mode.md](windows-easy-mode.md).

## Mouse

Linux Easy Mode asks which mouse the VM should use. Windows Easy Mode uses the desktop mouse.

**Desktop mouse** lets the pointer move in and out of the virtual machine like a normal window. The guest uses a tablet pointer, so the host and guest pointers stay lined up.

**Game mouse** keeps that smooth desktop pointer and also adds one relative mouse. Games that look around need relative motion. The tablet alone cannot turn the camera. On the VM window, click **Capture Mouse**, then move the pointer into the VM. Press left-CTRL+left-ALT to release the pointer. Capture Mouse is the window control. Game mouse is the guest hardware those games need. In fullscreen, those keys release the mouse and keep the VM fullscreen, so you can still use host shortcuts such as Ctrl+Alt+arrow. The toolbar appears so you can leave fullscreen. Press the same keys again if the toolbar hides and you need it back. A second relative mouse can make the pointer freeze or disappear. The gaming walkthrough is in [gaming.md](gaming.md).

## Window size

**Make the VM screen follow the window size** asks the guest to change resolution when you resize the window. That depends on the desktop inside the VM, not only the Linux distribution. GNOME, KDE, and Cinnamon usually follow the window. XFCE, MATE, and some other desktops often do not. The guest also needs the usual display tools for that desktop. If the picture stays small, keep the VM screen size and scale it instead.

**Keep the VM screen size and scale it to fit the window** leaves the guest resolution alone and stretches the picture. Use this when the desktop does not resize, or when you want a fixed guest resolution.

Virtio 2D Easy Mode VMs scale the display to fit the window even when **Make the VM screen follow the window size** is selected. If the guest later changes resolution to match the window, the picture stays the same size as the window.

Windows can follow the window after the guest tools and VioGpu Resolution Service are installed. Windows Easy Mode also scales the Virtio 2D display to fit the window. See [windows-easy-mode.md](windows-easy-mode.md).

## Venus host setup

Venus needs a helper program on the host and permission for the virtual machine to start that helper.

If Easy Mode says this computer is not ready:

1. Confirm the helper `virgl_render_server` is installed.
2. The virtualization service may be blocking that helper. The usual host change is to set `seccomp_sandbox = 0` in the libvirt QEMU configuration file and restart the service.
3. That change weakens confinement for every virtual machine on that connection. virt-manager will not edit the file for you.

## Windows installs

Windows 10 and Windows 11 can stay in Easy Mode. After the **System** step, Easy Mode asks for the Windows install options, then memory, processors, disk, and folder. It does not ask whether the VM is for a desktop, games, or a server. The **Windows install** step can install Windows automatically, create a local account, and load the virtio drivers.

A generic install key lets Setup continue. It does not activate Windows.

Windows Setup restarts the VM during install. Easy Mode starts it again automatically. Leave the VM running until Setup finishes.

The full Windows notes are in [windows-easy-mode.md](windows-easy-mode.md).

Windows 7, Windows 8.1, and Windows Server still use Advanced Mode.
