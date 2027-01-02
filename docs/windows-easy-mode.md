# Windows Easy Mode

Easy Mode can create a Windows 10 or Windows 11 virtual machine from an ISO file. It can also install Windows automatically, load the virtio disk drivers, and install the guest tools after the first sign-in.

On an x86_64 computer, use a Windows 10 or Windows 11 x64 ISO. On an aarch64 computer, use a Windows 11 ARM64 ISO. Windows Easy Mode uses this computer's architecture.

Windows Easy Mode has four steps:

1. **System**: choose the Windows ISO and a name.
2. **Windows install**: choose the Windows install options.
3. **Setup**: choose memory, processors, disk size, and the VM folder.
4. **Review**: check the summary and create the VM.

Windows Easy Mode does not ask whether the VM is for a desktop, games, or a server. It uses Virtio 2D, a desktop mouse, and a screen that is scaled to fit the window. After the guest tools are installed, the Windows screen can also follow the window.

Windows 7, Windows 8.1, and Windows Server stay on Advanced Mode.

## Automatic install

On the **Windows install** step, **Install Windows automatically** is on by default.

Easy Mode then needs:

- The Windows edition, Home or Pro
- A product key
- A local account, unless you choose to create the account during Windows setup

The product key is used only for this install. Easy Mode does not save the product key or the password.

**Use a generic install key** fills in a Microsoft key that lets Setup continue:

- Home: `YTMG3-N6DKC-DKB77-7M9GH-8HVX7`
- Pro: `VK7JG-NPHTM-C97JM-9MPGT-3V66T`

Those keys do not activate Windows. You still need a real license to activate.

If you turn automatic install off, Easy Mode still loads the virtio disk drivers so Windows Setup can see the virtual disk. You then click through the rest of Setup yourself.

## Local account

By default Easy Mode creates a local administrator account. The username starts as your user name on this computer. The password can be empty.

You can type a different username and password.

Turn on **I will create the account during Windows setup** if you want to create the account yourself. Easy Mode still skips the product-key and license pages, and still installs the drivers.

## What Easy Mode creates

A Windows Easy Mode VM uses:

- UEFI firmware
- A TPM, when this computer can provide one
- A virtio disk and a virtio network card
- CD drives for the Windows ISO, the answer-file ISO, and the virtio-win ISO
- Virtio 2D graphics on x86_64, a firmware framebuffer during Windows 11 ARM64 setup, a display that is scaled to fit the window, and a USB tablet

Windows Setup cannot see a virtio disk until the storage driver is loaded. Easy Mode loads that driver from the virtio-win ISO, then installs Windows onto the virtio disk.

Easy Mode downloads the current virtio-win ISO and reuses it on later installs.

The Windows ISO, the virtio-win ISO, and the small answer-file ISO stay attached through Setup and the first sign-in. Windows Setup reads `autounattend.xml` from that answer-file ISO, and the first sign-in runs the guest-tools script on the same ISO. You can remove the answer-file ISO later.

If the virtio driver download is slow or the network fails, use **Cancel** on the Creating Virtual Machine dialog. A failed download also stops creation and shows an error.

When you delete the VM, Easy Mode selects the VM disk and the answer-file ISO for deletion. The Windows ISO and the cached virtio-win ISO stay on this computer.

Windows Setup restarts the VM during install. Easy Mode starts the VM again after that restart. Leave the VM window open and let Setup continue. If a VM is stuck on **The computer restarted unexpectedly or encountered an unexpected error**, or on **Windows could not complete the installation**, delete that VM and create a new one. Clicking OK only restarts the same failed Setup. Windows keeps the failed answer file on the disk, so the old VM cannot finish.

## Guest tools

The virtio disk driver is loaded during Setup so Windows can see the virtual disk. That is separate from the full guest-tools package.

After the first sign-in, Easy Mode runs `virtio-win-guest-tools.exe` from the virtio-win ISO. That installer adds the virtio storage, network, display, balloon, guest-agent, Spice agent, and virtiofs drivers. Easy Mode waits until Setup has finished before it installs those tools.

The default guest-tools install leaves **VioGpu Resolution Service** off. Virtio 2D needs that service before the Windows screen can follow the VM window. Easy Mode enables it after the guest tools install.

The signed virtio-win package includes Virtio 2D. It does not include the experimental Windows VirGL or Venus drivers.

The installer writes `C:\Windows\Temp\virtio-win-guest-tools-install.log`.

To confirm the tools are installed:

1. Open Device Manager. Display adapters should show a Red Hat VirtIO GPU device, and Network adapters should show a Red Hat VirtIO Ethernet device.
2. Open Services. `QEMU Guest Agent`, `spice-agent`, and `VioGpu Resolution Service` should be present. The resolution service should be running.
3. Open Installed apps. Look for Virtio-win guest tools, QEMU guest agent, and Spice guest tools. Individual virtio drivers often do not appear there.
4. After you sign in, Task Manager should show `viogpuap.exe`. That helper applies the new resolution in your Windows session.
5. In the VM window, turn on **Auto resize VM with window**. Then resize the window. The Windows desktop should change to match.

If the guest tools are missing, open the virtio-win CD in the VM and run `virtio-win-guest-tools.exe`. Restart Windows after the installer finishes.

If the guest tools are present but the window still does not resize the Windows screen, enable the resolution service on that VM:

1. Open the virtio-win CD.
2. Run `virtio-win-guest-tools.exe` again if you want the graphical installer. On the feature page, open **Viogpudo** and turn on **VioGpu Resolution Service**.
3. Or, in an Administrator PowerShell window, run:

```
$msi = if ($env:PROCESSOR_ARCHITECTURE -eq 'ARM64') { 'virtio-win-gt-arm64.msi' } else { 'virtio-win-gt-x64.msi' }
$cd = (Get-PSDrive -PSProvider FileSystem | Where-Object { Test-Path (Join-Path $_.Root $msi) } | Select-Object -First 1).Root
msiexec /i (Join-Path $cd $msi) /qn /norestart ADDLOCAL=FE_viogpudo_service REBOOT=ReallySuppress
```

On Windows 11 ARM64, use `virtio-win-gt-arm64.msi` when that file is on the virtio-win ISO. If the MSI is missing, use the driver-folder steps below with `ARM64` instead of `amd64`.

4. If the service is still missing, copy the helper programs and register the service:

```
$cd = (Get-PSDrive -PSProvider FileSystem | Where-Object { Test-Path (Join-Path $_.Root 'virtio-win-guest-tools.exe') } | Select-Object -First 1).Root
$tag = if ([Environment]::OSVersion.Version.Build -ge 22000) { 'w11' } else { 'w10' }
$arch = if ($env:PROCESSOR_ARCHITECTURE -eq 'ARM64') { 'ARM64' } else { 'amd64' }
$src = Join-Path $cd ("viogpudo\$tag\$arch")
Copy-Item (Join-Path $src 'vgpusrv.exe') C:\Windows\System32\vgpusrv.exe -Force
Copy-Item (Join-Path $src 'viogpuap.exe') C:\Windows\System32\viogpuap.exe -Force
C:\Windows\System32\vgpusrv.exe -i
Start-Service VioGpuSrv
```

5. Restart Windows, sign in, and resize the VM window.

Windows Settings can still change the resolution by hand. That list comes from the virtual monitor, so some widths never appear. The Virtio display driver can also refuse a size that needs more memory than its framebuffer. Auto resize asks for the window size directly, including widths that Settings does not list.

Use an administrator account for this. The resolution helper currently works for administrators. A standard user account can leave auto resize stuck even when the service is running.

## VirGL or Venus later

After the VM exists, open the VM details and go to the Video page. That page still offers VirGL and Venus.

Those modes need experimental Windows guest drivers, test signing, and usually Secure Boot turned off. Easy Mode does not install those drivers.

Use VirGL or Venus on Windows only if you want to test them. If the picture goes black, shut the VM off and switch back to Virtio 2D.

## Shared folders later

Windows virtiofs is a shared folder from this computer, like the Linux Easy Mode games folder. It is separate from the virtio boot disk.

Easy Mode does not add a Windows shared folder yet. After Windows is installed, you can add one yourself:

1. Shut the VM off.
2. Open the VM details.
3. Turn on shared memory for the VM.
4. Add a virtiofs filesystem. The target is a mount tag, such as `games`, not a Windows path.
5. Start the VM.
6. Install WinFsp from the attached virtio-win ISO, if it is not already installed.
7. Start the Virtio FS Service.
8. Open the new drive letter in Windows. The first share usually appears as `Z:`.

The virtio-win guest tools install the `viofs` driver and the Virtio FS service. WinFsp is the Windows piece that turns that share into a drive letter.

## Learn more

The general Easy Mode notes are in [easy-mode.md](easy-mode.md).
