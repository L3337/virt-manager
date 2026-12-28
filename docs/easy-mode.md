# Easy Mode: create a Linux virtual machine

Easy Mode is the short path for creating a Linux virtual machine from an ISO file. It asks how you will use the VM, then chooses memory, processors, disk size, and a few display choices.

For a full gaming setup, follow [gaming.md](gaming.md).

Easy Mode and Advanced Mode split on the first page. Use **Advanced Mode** when you need network install, an existing disk, a container, a remote host, Windows, or custom hardware. Later Easy Mode pages stay on the Easy Mode path.

On the last Easy Mode page, you can turn on **Customize configuration before install**. That opens the same hardware window as Advanced Mode, so you can change extra devices before the install starts.

## Why Easy Mode is Linux only for now

Linux installers usually include the drivers a virtual machine needs. Windows installers often cannot see a high-performance virtual disk until extra drivers are loaded by hand. Easy Mode will add Windows later, after that driver step can be handled automatically.

If the ISO is not Linux, Easy Mode offers to continue in Advanced Mode and keeps the name and ISO you already chose.

If the ISO cannot be identified, choose the operating system yourself. Linux stays in Easy Mode.

## Choosing an ISO

Click **Browse** and pick the `.iso` file you downloaded. The file can stay in your Downloads folder. Easy Mode does not copy large ISO files.

If the virtual machine is not allowed to open that file, Easy Mode can offer to allow access.

## How you will use the VM

**Desktop** is for web, office, and everyday apps.

**Gaming or 3D apps** is for games and other programs that need stronger 3D and a mouse that can look around.

**Server or text install** is for a VM with no graphical desktop.

This choice sets the starting memory, processor count, graphics, mouse, and window behavior. You can still change those later in the wizard.

## Memory and processors

Easy Mode starts with a share of this computer's processor cores and memory:

- Desktop: about one quarter
- Gaming or 3D apps: about one half
- Server or text install: about one tenth

Those amounts also have a minimum and a maximum. The maximum is half of this computer, or 8 processors and 16 GiB of memory, whichever is less. Easy Mode also leaves some cores and memory for the host.

The wizard shows how many cores and threads this computer has. A core is a real processor. A thread is an extra hardware slot on that core. Prefer not to give the VM more processors than this computer has cores. Using more can slow down both the VM and the host.

You can change the numbers. If you change the use later, Easy Mode updates memory and processors only when you have not already edited them.

The VM is created with one processor socket and one thread per core. That layout works with more guest operating systems than giving each processor its own socket.

## Where VM disks are stored

A new virtual machine needs a disk image. On many systems the usual folder is `/var/lib/libvirt/images`, which often lives on the smaller system disk.

Easy Mode shows the folder and how much free space it has. Use **Change folder** to put VM disks on a larger disk, such as a folder under your home directory.

Easy Mode does not move an existing default folder that already contains other virtual machines.

The disk holds the operating system. Large game downloads can go in a shared games folder instead of a very large VM disk.

## Games folder

For a gaming VM, Easy Mode can share one folder on this computer with the VM. The usual folder on this computer is `~/Games`. You can choose another folder. Inside the VM, that host folder is mounted at `/mnt/games`.

This is a dedicated games folder. Easy Mode does not share a Steam library that is already used on this computer.

After Linux is installed, mount the host folder inside the VM. The full steps are in [games-folder.md](games-folder.md). The share name is `games`, and the VM mount point is `/mnt/games`.

The VM can write to the shared folder. Choose a folder meant for games, not a folder that holds unrelated personal files.

The virtual machine also needs permission to open the games folder. Easy Mode can offer to allow access.

## VirGL, Venus, and Virtio 2D

Linux desktops such as GNOME and KDE use 3D graphics. Easy Mode turns on **VirGL** by default. VirGL uses the host graphics card to draw the guest desktop. VirGL supports OpenGL only.

**Venus** supports OpenGL and Vulkan. It can help some games. It is experimental. This computer may need extra setup before it works, and a guest can start and then show a black screen if that setup is missing. Leave Venus unselected unless you want it.

Venus is not DRM native context. DRM native context is a different graphics driver. Easy Mode does not offer DRM native context yet.

Starting a VM with Venus can make another already running VM lose its picture, including a VM that is using VirGL. Restarting the guest is not enough. Shut the affected VM completely off, then start it again.

**Virtio 2D** is the Virtio display with 3D turned off. It is enough for a server or text install. Use it if 3D does not work on this computer.

If this computer cannot run VirGL, Easy Mode uses Virtio 2D and explains why.

## Mouse

**Desktop mouse** lets the pointer move in and out of the virtual machine like a normal window.

**Game mouse** keeps a smooth desktop pointer and adds one relative mouse so games can look around. The USB tablet stays available. On the VM window, click **Capture Mouse**, then move the pointer into the VM. Press left-CTRL+left-ALT to release the pointer. In fullscreen, those keys release the mouse and keep the VM fullscreen, so you can still use host shortcuts such as Ctrl+Alt+arrow. The toolbar appears so you can leave fullscreen. Press the same keys again if the toolbar hides and you need it back. A second relative mouse can make the pointer freeze or disappear. The gaming walkthrough is in [gaming.md](gaming.md).

## Window size

**Make the VM screen follow the window size** asks the guest to change resolution when you resize the window. That depends on the desktop inside the VM, not only the Linux distribution. GNOME, KDE, and Cinnamon usually follow the window. XFCE, MATE, and some other desktops often do not. The guest also needs the usual display tools for that desktop. If the picture stays small, keep the VM screen size and scale it instead.

**Keep the VM screen size and scale it to fit the window** leaves the guest resolution alone and stretches the picture. Use this when the desktop does not resize, or when you want a fixed guest resolution.

## Venus host setup

Venus needs a helper program on the host and permission for the virtual machine to start that helper.

If Easy Mode says this computer is not ready:

1. Confirm the helper `virgl_render_server` is installed.
2. The virtualization service may be blocking that helper. The usual host change is to set `seccomp_sandbox = 0` in the libvirt QEMU configuration file and restart the service.
3. That change weakens confinement for every virtual machine on that connection. virt-manager will not edit the file for you.

## Windows installs

Windows Easy Mode is not available yet. A Windows installer often cannot see the virtual disk until extra drivers are loaded by hand. Easy Mode will add Windows later, after that driver step can happen automatically.

Until then, choose **Advanced Mode** on the first Easy Mode page for Windows. Easy Mode can keep the name and ISO you already chose.
