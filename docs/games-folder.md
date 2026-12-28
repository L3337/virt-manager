# Mount the Easy Mode games folder

Easy Mode can share one folder on this computer with a gaming VM. The usual folder on this computer is `~/Games`. After you mount it, the VM uses that same folder at `/mnt/games`. The share name inside the VM is `games`.

The full gaming setup walkthrough is in [gaming.md](gaming.md).

Do these steps after Linux is installed in the VM.

## Mount the folder

Open a terminal in the VM and run:

```bash
sudo mkdir -p /mnt/games
sudo mount -t virtiofs games /mnt/games
```

The folder on this computer is now available inside the VM at `/mnt/games`.

## Mount it every time the VM starts

Add this line to `/etc/fstab` in the VM:

```
games  /mnt/games  virtiofs  defaults,nofail  0  0
```

`nofail` lets the VM start even if the share is missing.

Then mount it once, or reboot the VM:

```bash
sudo mount /mnt/games
```

## Use the folder for game downloads

Point the launcher at `/mnt/games`:

- Steam: Settings, Storage, add `/mnt/games` as a library
- Lutris: set the default installation folder to `/mnt/games`
- Heroic: set the default installation path to `/mnt/games`
- GOG installers, itch.io, and Bottles can also install into a folder you choose

The VM can write to the shared folder. Use a folder meant for games.

Some Windows games run through Proton or Wine. Those tools keep extra files beside the game. A few of those games run poorly from a shared folder. If a game fails to start, install that game on the VM disk instead.

## If the mount fails

- Confirm the VM was created with the games folder share turned on.
- Confirm the host folder still exists.
- In the VM, `virtiofs` support is part of a normal Linux install. If `mount` says the filesystem type is unknown, install the guest packages that provide virtiofs, then try again.
