# Set up a virtual machine for gaming

This walkthrough uses L3337 virt-manager Easy Mode to create a Linux virtual machine for games.

## Before you start

1. Download a Linux ISO. A current Fedora, Ubuntu, or similar desktop ISO is a good choice.
2. Make sure this computer can run virtual machines. L3337 virt-manager uses the local QEMU/KVM connection.
3. If you want game downloads to live outside the VM disk, create a folder on this computer for those files. The usual folder is `~/Games`.

## Create the VM

1. Start L3337 virt-manager.
2. Click **New VM**. Easy Mode opens.
3. Click **Browse** and choose the Linux ISO. The ISO can stay in Downloads. Easy Mode does not copy it.
4. Give the VM a name, or leave the name empty to have Easy Mode choose one.
5. Continue to the **Setup** step.
6. Choose **Gaming or 3D apps**.
7. If you want the shared games folder, leave that option on in **Games folder** and choose the host folder.
8. **Display and input** shows the graphics, mouse, and window choices. Expand it if you want to change them.
9. Leave **VirGL** selected unless you specifically want Venus. VirGL is the usual choice for a Linux gaming VM. Venus can help some games, and it is experimental.
10. Leave **Game mouse** selected. The desktop pointer stays smooth. Games that need to look around use **Capture Mouse** on the VM window.
11. Leave **Make the VM screen follow the window size** selected if the guest desktop can resize. GNOME, KDE, and Cinnamon usually can. If the picture stays small, scale the VM screen instead.
12. In **Storage location**, choose a disk folder with enough free space. The VM disk holds Linux. Large game downloads can go in the shared games folder instead.
13. Continue to the **Review** step and finish creating the VM. Leave **Customize configuration before install** off unless you need extra hardware changes. The VM window opens and starts maximized.

## Install Linux

1. Install Linux in the VM the usual way.
2. Create your user account and finish the installer.
3. Reboot into the installed system.
4. Install any guest updates the distribution offers.

## Share the games folder

Skip this section if you did not share a games folder.

The folder on this computer stays where you chose it. Inside the VM, mount that share at `/mnt/games`.

1. Open a terminal in the VM.
2. Run:

```bash
sudo mkdir -p /mnt/games
sudo mount -t virtiofs games /mnt/games
```

3. To mount it every time the VM starts, add this line to `/etc/fstab` in the VM:

```
games  /mnt/games  virtiofs  defaults,nofail  0  0
```

4. Point the game launcher at `/mnt/games`. In Steam, open Settings, then Storage, and add `/mnt/games` as a library.

The longer mount notes are in [games-folder.md](games-folder.md).

## Play a game

1. Start the game in the VM.
2. On the VM window toolbar, click **Capture Mouse**.
3. Move the pointer into the VM. The mouse is captured when the window title says **Mouse captured**.
4. Play with the mouse as you would on this computer.
5. Press **left-CTRL+left-ALT** to release the mouse and return to the desktop pointer. In fullscreen, those keys release the mouse and keep the VM fullscreen. The toolbar appears so you can leave fullscreen. Press the same keys again if the toolbar hides and you need it back.

The desktop pointer stays uncaptured until you click **Capture Mouse**. Use that button again after you release the mouse if the next game also needs mouse look.

## If something does not work

- If the game does not turn or look around, click **Capture Mouse** and move the pointer into the VM.
- If the mouse stays captured, press **left-CTRL+left-ALT**. Those keys release the mouse. In fullscreen they keep the VM fullscreen, and the toolbar appears so you can leave fullscreen. Press them again to show the toolbar after it hides.
- If the VM has no network, confirm the VM has a network adapter and that the default virtual network is running.
- If the picture stays small, the guest desktop may not resize with the window. Scale the VM screen instead.
- If VirGL does not work on this computer, try Virtio 2D only as a fallback. Games that need 3D will not run well that way.
- More Easy Mode details are in [easy-mode.md](easy-mode.md).
