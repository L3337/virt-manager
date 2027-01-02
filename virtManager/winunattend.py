# Copyright (C) 2026
#
# This work is licensed under the GNU GPLv2 or later.
# See the COPYING file in the top-level directory.

import getpass
import locale
import os
import re
import shutil
import tempfile
from xml.sax.saxutils import escape

import requests

import virtinst
from virtinst import log
from virtinst.install.installerinject import perform_cdrom_injections
from virtinst.install.installertreemedia import InstallerTreeMedia
from virtinst import progress


VIRTIO_WIN_URL = (
    "https://fedorapeople.org/groups/virt/virtio-win/direct-downloads/"
    "stable-virtio/virtio-win.iso"
)
VIRTIO_WIN_FILENAME = "virtio-win.iso"
MIN_VIRTIO_WIN_BYTES = 10 * 1024 * 1024

EDITION_HOME = "home"
EDITION_PRO = "pro"
GENERIC_KEYS = {
    EDITION_HOME: "YTMG3-N6DKC-DKB77-7M9GH-8HVX7",
    EDITION_PRO: "VK7JG-NPHTM-C97JM-9MPGT-3V66T",
}
IMAGE_NAMES = {
    ("win10", EDITION_HOME): "Windows 10 Home",
    ("win10", EDITION_PRO): "Windows 10 Pro",
    ("win11", EDITION_HOME): "Windows 11 Home",
    ("win11", EDITION_PRO): "Windows 11 Pro",
}
EASY_WINDOWS_OS = ("win10", "win11")
DRIVE_LETTERS = "DEFGHIJKLMNOPQRSTUVWXYZ"
PRODUCT_KEY_RE = re.compile(r"^[A-Z0-9]{5}(?:-[A-Z0-9]{5}){4}$")
FIRST_LOGON_SCRIPT = "install-guest-tools.cmd"
FIRST_LOGON_PS1 = "install-guest-tools.ps1"
GUEST_TOOLS_LOG = r"C:\Windows\Temp\virtio-win-guest-tools-install.log"
VIOGPU_SERVICE_LOG = r"C:\Windows\Temp\virtio-win-viogpu-service-install.log"
GUEST_TOOLS_TASK = "L3337EasyModeGuestTools"
GUEST_TOOLS_PS1_COPY = r"C:\Windows\Temp\install-guest-tools.ps1"
# Windows documents 1024, but Setup often rejects FirstLogonCommands
# longer than 259 characters and then shows that installation could not
# complete. Keep the answer-file command short and run the real work
# from the script on the answer-file ISO.
FIRST_LOGON_COMMAND_MAX = 259
UNATTEND_ISO_MARKER = "virtinst-"
UNATTEND_ISO_SUFFIX = "-unattended.iso"


class InstallCancelled(Exception):
    """Raised when the user cancels Windows media download or VM creation."""


def _tr(message):
    try:
        return _(message)
    except NameError:
        return message


def os_is_easy_windows(osobj):
    return bool(osobj) and osobj.name in EASY_WINDOWS_OS


def os_is_easy_linux(osobj):
    if not osobj:
        return False
    if osobj.is_windows():
        return False
    if osobj.is_generic() or osobj.is_linux():
        return True
    return False


def os_supports_easy_mode(osobj):
    return os_is_easy_linux(osobj) or os_is_easy_windows(osobj)


def generic_product_key(edition):
    return GENERIC_KEYS.get(edition or EDITION_PRO, GENERIC_KEYS[EDITION_PRO])


def default_windows_username():
    try:
        name = getpass.getuser()
    except Exception:
        name = ""
    name = re.sub(r"[^A-Za-z0-9._-]", "", name or "")
    if not name or name.lower() in ("root", "administrator", "guest"):
        return "user"
    return name[:20]


def normalize_product_key(key):
    return (key or "").strip().upper()


def product_key_is_valid(key):
    return bool(PRODUCT_KEY_RE.match(normalize_product_key(key)))


def windows_driver_tag(os_name):
    if os_name == "win11":
        return "w11"
    return "w10"


def windows_unattend_arch(arch):
    arch = (arch or "amd64").strip().lower()
    if arch in ("aarch64", "arm64"):
        return "arm64"
    if arch in ("i686", "i386", "x86"):
        return "x86"
    return "amd64"


def windows_driver_folder(arch):
    if windows_unattend_arch(arch) == "arm64":
        return "ARM64"
    if windows_unattend_arch(arch) == "x86":
        return "x86"
    return "amd64"


def windows_cdrom_bus(guest):
    if guest.os.is_x86():
        return "sata"
    if guest.supports_virtioscsi():
        return "scsi"
    return "usb"


def windows_easy_mode_supported(osobj, host_arch):
    if not os_is_easy_windows(osobj):
        return False
    host_arch = (host_arch or "").strip().lower()
    if host_arch in ("x86_64", "i686", "i386", "amd64"):
        return True
    if host_arch in ("aarch64", "arm64"):
        return osobj.name == "win11"
    return False


def windows_image_name(os_name, edition):
    return IMAGE_NAMES.get((os_name, edition), IMAGE_NAMES[("win10", EDITION_PRO)])


def _xml(value):
    return escape(str(value or ""), {'"': "&quot;", "'": "&apos;"})


def _hostname_from_vm_name(name):
    cleaned = re.sub(r"[^A-Za-z0-9-]", "", name or "")
    cleaned = cleaned.strip("-") or "windows"
    return cleaned[:15]


def host_ui_language():
    lang = None
    try:
        lang = locale.getlocale()[0]
    except Exception:
        lang = None
    if not lang:
        lang = "en_US"
    lang = lang.replace("_", "-")
    if lang.lower() in ("c", "posix"):
        return "en-US"
    if "-" not in lang:
        return "en-US"
    parts = lang.split("-")
    return "%s-%s" % (parts[0].lower(), parts[1].upper())


def _component_attrs(arch):
    return (
        'xmlns:wcm="http://schemas.microsoft.com/WMIConfig/2002/State" '
        'xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance" '
        'processorArchitecture="%s" publicKeyToken="31bf3856ad364e35" '
        'language="neutral" versionScope="nonSxS"'
    ) % _xml(arch)


def _driver_paths_xml(os_name, arch="amd64"):
    tag = windows_driver_tag(os_name)
    folder = windows_driver_folder(arch)
    folders = (
        "viostor\\%s\\%s" % (tag, folder),
        "vioscsi\\%s\\%s" % (tag, folder),
        "NetKVM\\%s\\%s" % (tag, folder),
    )
    lines = ["                <DriverPaths>"]
    key = 1
    for letter in DRIVE_LETTERS:
        for folder in folders:
            lines.append(
                '                    <PathAndCredentials wcm:action="add" wcm:keyValue="%d">' % key
            )
            lines.append("                        <Path>%s:\\%s</Path>" % (letter, folder))
            lines.append("                    </PathAndCredentials>")
            key += 1
    lines.append("                </DriverPaths>")
    return "\n".join(lines)


def _winpe_labconfig_xml(os_name):
    if os_name != "win11":
        return ""
    commands = (
        "BypassTPMCheck",
        "BypassSecureBootCheck",
        "BypassRAMCheck",
        "BypassCPUCheck",
        "BypassStorageCheck",
    )
    lines = ["                <RunSynchronous>"]
    for idx, name in enumerate(commands, 1):
        lines.extend(
            [
                '                    <RunSynchronousCommand wcm:action="add">',
                "                        <Order>%d</Order>" % idx,
                "                        <Path>reg add HKLM\\SYSTEM\\Setup\\LabConfig "
                "/v %s /t REG_DWORD /d 1 /f</Path>" % name,
                "                    </RunSynchronousCommand>",
            ]
        )
    lines.append("                </RunSynchronous>")
    return "\n".join(lines)


def _setup_component_xml(os_name, edition, product_key, arch, unattended):
    labconfig = _winpe_labconfig_xml(os_name)
    if not unattended and not labconfig:
        return ""
    parts = ['            <component name="Microsoft-Windows-Setup" %s>' % _component_attrs(arch)]
    if labconfig:
        parts.append(labconfig)
    if unattended:
        parts.append(_disk_and_image_xml(os_name, edition, product_key))
    parts.append("            </component>")
    return "\n".join(parts)


def _disk_and_image_xml(os_name, edition, product_key):
    image = windows_image_name(os_name, edition)
    key = normalize_product_key(product_key)
    return """                <DiskConfiguration>
                    <WillShowUI>OnError</WillShowUI>
                    <Disk wcm:action="add">
                        <DiskID>0</DiskID>
                        <WillWipeDisk>true</WillWipeDisk>
                        <CreatePartitions>
                            <CreatePartition wcm:action="add">
                                <Order>1</Order>
                                <Type>EFI</Type>
                                <Size>100</Size>
                            </CreatePartition>
                            <CreatePartition wcm:action="add">
                                <Order>2</Order>
                                <Type>MSR</Type>
                                <Size>16</Size>
                            </CreatePartition>
                            <CreatePartition wcm:action="add">
                                <Order>3</Order>
                                <Type>Primary</Type>
                                <Extend>true</Extend>
                            </CreatePartition>
                        </CreatePartitions>
                        <ModifyPartitions>
                            <ModifyPartition wcm:action="add">
                                <Order>1</Order>
                                <PartitionID>1</PartitionID>
                                <Label>EFI</Label>
                                <Format>FAT32</Format>
                            </ModifyPartition>
                            <ModifyPartition wcm:action="add">
                                <Order>2</Order>
                                <PartitionID>2</PartitionID>
                            </ModifyPartition>
                            <ModifyPartition wcm:action="add">
                                <Order>3</Order>
                                <PartitionID>3</PartitionID>
                                <Label>Windows</Label>
                                <Letter>C</Letter>
                                <Format>NTFS</Format>
                            </ModifyPartition>
                        </ModifyPartitions>
                    </Disk>
                </DiskConfiguration>
                <ImageInstall>
                    <OSImage>
                        <InstallFrom>
                            <MetaData wcm:action="add">
                                <Key>/IMAGE/NAME</Key>
                                <Value>%(image)s</Value>
                            </MetaData>
                        </InstallFrom>
                        <InstallTo>
                            <DiskID>0</DiskID>
                            <PartitionID>3</PartitionID>
                        </InstallTo>
                        <WillShowUI>OnError</WillShowUI>
                    </OSImage>
                </ImageInstall>
                <UserData>
                    <AcceptEula>true</AcceptEula>
                    <ProductKey>
                        <Key>%(key)s</Key>
                        <WillShowUI>OnError</WillShowUI>
                    </ProductKey>
                </UserData>""" % {
        "image": _xml(image),
        "key": _xml(key),
    }


def _oobe_xml(username, password, create_account, arch):
    first_logon = _first_logon_xml()
    if create_account:
        return """            <component name="Microsoft-Windows-Shell-Setup" %(attrs)s>
                <OOBE>
                    <HideEULAPage>true</HideEULAPage>
                    <ProtectYourPC>3</ProtectYourPC>
                </OOBE>
%(first_logon)s
            </component>""" % {
            "attrs": _component_attrs(arch),
            "first_logon": first_logon,
        }

    user = _xml(username)
    passwd = _xml(password)
    return """            <component name="Microsoft-Windows-Shell-Setup" %(attrs)s>
                <OOBE>
                    <HideEULAPage>true</HideEULAPage>
                    <HideOEMRegistrationScreen>true</HideOEMRegistrationScreen>
                    <HideOnlineAccountScreens>true</HideOnlineAccountScreens>
                    <HideWirelessSetupInOOBE>true</HideWirelessSetupInOOBE>
                    <ProtectYourPC>3</ProtectYourPC>
                    <SkipUserOOBE>true</SkipUserOOBE>
                </OOBE>
                <UserAccounts>
                    <LocalAccounts>
                        <LocalAccount wcm:action="add">
                            <Password>
                                <Value>%(passwd)s</Value>
                                <PlainText>true</PlainText>
                            </Password>
                            <Description>Local Administrator</Description>
                            <DisplayName>%(user)s</DisplayName>
                            <Group>Administrators</Group>
                            <Name>%(user)s</Name>
                        </LocalAccount>
                    </LocalAccounts>
                </UserAccounts>
                <AutoLogon>
                    <Enabled>true</Enabled>
                    <Username>%(user)s</Username>
                    <Password>
                        <Value>%(passwd)s</Value>
                        <PlainText>true</PlainText>
                    </Password>
                    <LogonCount>1</LogonCount>
                </AutoLogon>
%(first_logon)s
            </component>""" % {
        "attrs": _component_attrs(arch),
        "user": user,
        "passwd": passwd,
        "first_logon": first_logon,
    }


def generate_guest_tools_script(arch="amd64"):
    # The default virtio-win guest-tools install leaves VioGpu Resolution
    # Service off. Virtio 2D auto-resize needs that service, so this script
    # installs the tools and then enables the service. First logon may start
    # this script as the new user, so it relaunches itself as SYSTEM first.
    return "\n".join(
        [
            '$ErrorActionPreference = "Continue"',
            '$log = "%s"' % GUEST_TOOLS_LOG,
            '$msiLog = "%s"' % VIOGPU_SERVICE_LOG,
            '$task = "%s"' % GUEST_TOOLS_TASK,
            '$selfCopy = "%s"' % GUEST_TOOLS_PS1_COPY,
            "",
            "function Write-GuestLog([string]$Message) {",
            "    Add-Content -Path $log -Value $Message",
            "}",
            "",
            "$identity = [Security.Principal.WindowsIdentity]::GetCurrent()",
            "if (-not $identity.IsSystem) {",
            "    $self = $MyInvocation.MyCommand.Path",
            "    if (-not $self) { $self = $PSCommandPath }",
            "    if ($self) { Copy-Item $self $selfCopy -Force }",
            "    $action = New-ScheduledTaskAction -Execute 'powershell.exe' "
            "-Argument ('-NoProfile -ExecutionPolicy Bypass -WindowStyle Hidden -File ' "
            "+ $selfCopy)",
            "    $principal = New-ScheduledTaskPrincipal -UserId 'SYSTEM' "
            "-LogonType ServiceAccount -RunLevel Highest",
            "    Register-ScheduledTask -TaskName $task -Action $action "
            "-Principal $principal -Force | Out-Null",
            "    if (Get-ScheduledTask -TaskName $task -ErrorAction SilentlyContinue) {",
            "        Start-ScheduledTask -TaskName $task",
            "        Start-Sleep -Seconds 2",
            "        $deadline = (Get-Date).AddMinutes(45)",
            "        do {",
            "            Start-Sleep -Seconds 3",
            "            $state = [string](Get-ScheduledTask -TaskName $task "
            "-ErrorAction SilentlyContinue).State",
            "        } while ((Get-Date) -lt $deadline -and "
            "($state -eq 'Running' -or $state -eq 'Queued'))",
            "        Unregister-ScheduledTask -TaskName $task -Confirm:$false",
            "        exit 0",
            "    }",
            "}",
            "",
            "",
            "function Find-DriveFile([string]$Name) {",
            "    Get-PSDrive -PSProvider FileSystem | ForEach-Object {",
            "        $candidate = Join-Path $_.Root $Name",
            "        if (Test-Path $candidate) { $candidate }",
            "    } | Select-Object -First 1",
            "}",
            "",
            "function Test-GuestService([string]$Name) {",
            "    return [bool](Get-Service -Name $Name -ErrorAction SilentlyContinue)",
            "}",
            "",
            'Set-Content -Path $log -Value "Starting guest tools install."',
            "",
            '$tools = Find-DriveFile "virtio-win-guest-tools.exe"',
            "if (-not $tools) {",
            '    Write-GuestLog "virtio-win-guest-tools.exe was not found on any drive."',
            "    exit 0",
            "}",
            "$root = Split-Path -Parent $tools",
            "",
            'if (-not (Test-GuestService "spice-agent")) {',
            "    & $tools /install /quiet /norestart ACCEPTEULA=1 /log $log",
            '    Write-GuestLog ("guest-tools exit=" + $LASTEXITCODE)',
            "} else {",
            '    Write-GuestLog "Guest tools are already installed."',
            "}",
            "",
            'if ((-not (Test-GuestService "VioGpuSrv")) -and (Test-GuestService "spice-agent")) {',
            '    $msi = Join-Path $root "%s"'
            % (
                "virtio-win-gt-x64.msi"
                if windows_driver_folder(arch) != "ARM64"
                else "virtio-win-gt-arm64.msi"
            ),
            "    if (Test-Path $msi) {",
            "        $msiArgs = @(",
            '            "/i", $msi, "/qn", "/norestart",',
            '            "ADDLOCAL=FE_viogpudo_service", "REBOOT=ReallySuppress",',
            '            "/l*v", $msiLog',
            "        )",
            "        $proc = Start-Process -FilePath msiexec.exe -ArgumentList $msiArgs "
            "-Wait -PassThru",
            '        Write-GuestLog ("viogpu service msi exit=" + $proc.ExitCode)',
            "    }",
            "}",
            "",
            'if (-not (Test-GuestService "VioGpuSrv")) {',
            '    $tag = "w10"',
            '    if ([Environment]::OSVersion.Version.Build -ge 22000) { $tag = "w11" }',
            '    $src = Join-Path $root ("viogpudo\\" + $tag + "\\%s")'
            % windows_driver_folder(arch),
            '    $svc = Join-Path $src "vgpusrv.exe"',
            '    $helper = Join-Path $src "viogpuap.exe"',
            "    if ((Test-Path $svc) -and (Test-Path $helper)) {",
            '        Copy-Item $svc "C:\\Windows\\System32\\vgpusrv.exe" -Force',
            '        Copy-Item $helper "C:\\Windows\\System32\\viogpuap.exe" -Force',
            '        & "C:\\Windows\\System32\\vgpusrv.exe" -i',
            '        Write-GuestLog "Registered VioGpu Resolution Service from the driver folder."',
            "    } else {",
            '        Write-GuestLog "vgpusrv.exe was not found on the virtio-win ISO."',
            "    }",
            "}",
            "",
            'if (Test-GuestService "VioGpuSrv") {',
            "    try {",
            "        Restart-Service -Name VioGpuSrv -Force -ErrorAction Stop",
            '        Write-GuestLog "VioGpu Resolution Service restarted."',
            "    } catch {",
            "        try {",
            "            Start-Service -Name VioGpuSrv -ErrorAction Stop",
            '            Write-GuestLog "VioGpu Resolution Service started."',
            "        } catch {",
            '            Write-GuestLog ("Could not start VioGpu Resolution Service: " + $_)',
            "        }",
            "    }",
            "}",
            "",
        ]
    )


def guest_tools_install_command():
    # FirstLogonCommands run as command lines, not batch files, so a for-loop
    # there must use %d rather than %%d. Keep this under
    # FIRST_LOGON_COMMAND_MAX. The cmd and ps1 on the answer-file ISO do the
    # install. Guest tools must not run during specialize: that pass is still
    # Windows Setup, and a driver install or reboot there can leave Setup in
    # the unexpected-restart error loop.
    letters = " ".join(DRIVE_LETTERS)
    command = 'cmd /c "for %d in ({}) do @if exist %d:\\{} call %d:\\{}"'.format(
        letters, FIRST_LOGON_SCRIPT, FIRST_LOGON_SCRIPT
    )
    if len(command) > FIRST_LOGON_COMMAND_MAX:
        raise RuntimeError("Windows first-logon command is too long.")
    return command


def _first_logon_xml():
    return """                <FirstLogonCommands>
                    <SynchronousCommand wcm:action="add">
                        <Order>1</Order>
                        <CommandLine>%s</CommandLine>
                        <Description>Install guest tools</Description>
                    </SynchronousCommand>
                </FirstLogonCommands>""" % _xml(
        guest_tools_install_command()
    )


def generate_first_logon_script():
    letters = " ".join(DRIVE_LETTERS)
    return "\n".join(
        [
            "@echo off",
            "setlocal",
            "set LOG=%s" % GUEST_TOOLS_LOG,
            "for %%d in ({}) do (".format(letters),
            "  if exist %%d:\\{} (".format(FIRST_LOGON_PS1),
            "    powershell.exe -NoProfile -ExecutionPolicy Bypass -WindowStyle Hidden "
            '-File "%%d:\\{}"'.format(FIRST_LOGON_PS1),
            "    goto :done",
            "  )",
            ")",
            "for %%d in ({}) do (".format(letters),
            "  if exist %%d:\\virtio-win-guest-tools.exe (",
            '    start /wait "" %%d:\\virtio-win-guest-tools.exe /install /quiet /norestart '
            'ACCEPTEULA=1 /log "%LOG%"',
            "    goto :done",
            "  )",
            ")",
            'echo virtio-win-guest-tools.exe was not found on any drive.> "%LOG%"',
            ":done",
            "endlocal",
            "",
        ]
    )


def generate_autounattend_xml(options):
    """
    Build an autounattend.xml document for Windows 10 or 11 Easy Mode.

    options keys:
      os_name, edition, product_key, username, password, hostname,
      unattended, create_account_during_setup, locale, arch
    """
    os_name = options.get("os_name") or "win10"
    edition = options.get("edition") or EDITION_PRO
    unattended = bool(options.get("unattended", True))
    create_account = bool(options.get("create_account_during_setup"))
    username = options.get("username") or default_windows_username()
    password = options.get("password") or ""
    hostname = _hostname_from_vm_name(options.get("hostname") or "windows")
    lang = options.get("locale") or host_ui_language()
    arch = windows_unattend_arch(options.get("arch") or "amd64")
    product_key = options.get("product_key") or ""

    parts = [
        '<?xml version="1.0" encoding="utf-8"?>',
        '<unattend xmlns="urn:schemas-microsoft-com:unattend">',
        '    <settings pass="windowsPE">',
        '            <component name="Microsoft-Windows-International-Core-WinPE" %s>'
        % _component_attrs(arch),
        "                <SetupUILanguage>",
        "                    <UILanguage>%s</UILanguage>" % _xml(lang),
        "                </SetupUILanguage>",
        "                <InputLocale>%s</InputLocale>" % _xml(lang),
        "                <SystemLocale>%s</SystemLocale>" % _xml(lang),
        "                <UILanguage>%s</UILanguage>" % _xml(lang),
        "                <UserLocale>%s</UserLocale>" % _xml(lang),
        "            </component>",
        '            <component name="Microsoft-Windows-PnpCustomizationsWinPE" %s>'
        % _component_attrs(arch),
        _driver_paths_xml(os_name, arch),
        "            </component>",
    ]
    setup = _setup_component_xml(os_name, edition, product_key, arch, unattended)
    if setup:
        parts.append(setup)
    parts.append("    </settings>")

    if unattended:
        specialize = [
            '    <settings pass="specialize">',
            '            <component name="Microsoft-Windows-Shell-Setup" %s>'
            % _component_attrs(arch),
            "                <ComputerName>%s</ComputerName>" % _xml(hostname),
            "            </component>",
        ]
        if not create_account:
            specialize.extend(
                [
                    '            <component name="Microsoft-Windows-Deployment" %s>'
                    % _component_attrs(arch),
                    "                <RunSynchronous>",
                    '                    <RunSynchronousCommand wcm:action="add">',
                    "                        <Order>1</Order>",
                    "                        <Path>reg add "
                    "HKLM\\SOFTWARE\\Microsoft\\Windows\\CurrentVersion\\OOBE "
                    "/v BypassNRO /t REG_DWORD /d 1 /f</Path>",
                    "                    </RunSynchronousCommand>",
                    "                </RunSynchronous>",
                    "            </component>",
                ]
            )
        specialize.append("    </settings>")
        parts.extend(specialize)
        parts.extend(
            [
                '    <settings pass="oobeSystem">',
                _oobe_xml(username, password, create_account, arch),
                "    </settings>",
            ]
        )
    else:
        parts.extend(
            [
                '    <settings pass="oobeSystem">',
                '            <component name="Microsoft-Windows-Shell-Setup" %s>'
                % _component_attrs(arch),
                _first_logon_xml(),
                "            </component>",
                "    </settings>",
            ]
        )

    parts.append("</unattend>")
    parts.append("")
    return "\n".join(parts)


def virtio_win_cache_path(guest):
    scratchdir = InstallerTreeMedia.make_scratchdir(guest)
    return os.path.join(scratchdir, VIRTIO_WIN_FILENAME)


def virtio_win_is_cached(path):
    try:
        return os.path.isfile(path) and os.path.getsize(path) >= MIN_VIRTIO_WIN_BYTES
    except OSError:
        return False


def _check_install_cancelled(cancel_check):
    if cancel_check and cancel_check():
        raise InstallCancelled(_tr("Virtual machine creation was cancelled."))


def download_virtio_win(guest, meter=None, cancel_check=None):
    dest = virtio_win_cache_path(guest)
    if virtio_win_is_cached(dest):
        log.debug("Reusing cached virtio-win ISO at %s", dest)
        return dest

    meter = progress.ensure_meter(meter)
    meter.start(_tr("Downloading Windows virtio drivers"), None)
    tmp = None
    response = None
    try:
        _check_install_cancelled(cancel_check)
        os.makedirs(os.path.dirname(dest), exist_ok=True)
        response = requests.get(VIRTIO_WIN_URL, stream=True, timeout=(30, 60))
        response.raise_for_status()
        size = response.headers.get("Content-Length")
        size = int(size) if size and size.isdigit() else None
        meter.start(_tr("Downloading Windows virtio drivers"), size)

        fd, tmp = tempfile.mkstemp(
            prefix="virtio-win-", suffix=".iso.part", dir=os.path.dirname(dest)
        )
        read = 0
        with os.fdopen(fd, "wb") as out:
            for chunk in response.iter_content(chunk_size=1024 * 256):
                _check_install_cancelled(cancel_check)
                if not chunk:
                    continue
                out.write(chunk)
                read += len(chunk)
                meter.update(read)
        meter.end()
        if read < MIN_VIRTIO_WIN_BYTES:
            raise RuntimeError(_tr("The virtio-win driver download was incomplete."))
        os.replace(tmp, dest)
        tmp = None
        try:
            os.chmod(dest, 0o644)
        except OSError:
            log.debug("Could not chmod virtio-win ISO", exc_info=True)
        return dest
    except InstallCancelled:
        raise
    except Exception as e:
        raise RuntimeError(
            _tr("The Windows virtio driver ISO could not be downloaded: %s") % e
        ) from e
    finally:
        if response is not None:
            try:
                response.close()
            except Exception:
                log.debug("Could not close virtio-win download", exc_info=True)
        if tmp and os.path.exists(tmp):
            try:
                os.unlink(tmp)
            except OSError:
                pass


def build_unattended_iso(guest, xml_text, script_text=None, arch=None):
    scratchdir = InstallerTreeMedia.make_scratchdir(guest)
    workdir = tempfile.mkdtemp(prefix="winunattend-", dir=scratchdir)
    try:
        xml_path = os.path.join(workdir, "autounattend.xml")
        script_path = os.path.join(workdir, FIRST_LOGON_SCRIPT)
        ps1_path = os.path.join(workdir, FIRST_LOGON_PS1)
        with open(xml_path, "w", encoding="utf-8") as fh:
            fh.write(xml_text)
        with open(script_path, "w", encoding="utf-8", newline="\r\n") as fh:
            fh.write(script_text or generate_first_logon_script())
        with open(ps1_path, "w", encoding="utf-8", newline="\r\n") as fh:
            fh.write(generate_guest_tools_script(arch))
        iso = perform_cdrom_injections([xml_path, script_path, ps1_path], scratchdir)
        try:
            os.chmod(iso, 0o644)
        except OSError:
            log.debug("Could not chmod unattended ISO", exc_info=True)
        return iso
    finally:
        shutil.rmtree(workdir, ignore_errors=True)


def _retarget_disks(guest):
    used = []
    for disk in guest.devices.disk:
        disk.target = None
        disk.address.clear()
        disk.generate_target(used, guest)
        used.append(disk.target)


def force_windows_storage_layout(guest):
    cd_bus = windows_cdrom_bus(guest)
    for disk in guest.devices.disk:
        if disk.device == "disk":
            disk.bus = "virtio"
        elif disk.is_cdrom():
            disk.bus = cd_bus
    _retarget_disks(guest)


def force_windows_nic(guest):
    for nic in guest.devices.interface:
        nic.model = "virtio"


def add_sata_cdrom(guest, path):
    return add_windows_cdrom(guest, path)


def add_windows_cdrom(guest, path):
    disk = virtinst.DeviceDisk(guest.conn)
    disk.device = disk.DEVICE_CDROM
    disk.bus = windows_cdrom_bus(guest)
    disk.set_source_path(path)
    disk.sync_path_props()
    disk.set_defaults(guest)
    disk.bus = windows_cdrom_bus(guest)
    guest.add_device(disk)
    _retarget_disks(guest)
    return disk


def attach_windows_install_media(guest, unattend_iso, virtio_iso):
    force_windows_storage_layout(guest)
    if unattend_iso:
        add_windows_cdrom(guest, unattend_iso)
    if virtio_iso:
        add_windows_cdrom(guest, virtio_iso)
    force_windows_storage_layout(guest)


def is_unattended_iso_path(path):
    if not path:
        return False
    name = os.path.basename(path)
    return name.startswith(UNATTEND_ISO_MARKER) and name.endswith(UNATTEND_ISO_SUFFIX)


def eject_unattended_iso(vm, unattend_iso):
    if not vm or not unattend_iso:
        return
    for disk in vm.xmlobj.devices.disk:
        if disk.is_cdrom() and disk.get_source_path() == unattend_iso:
            vm.define_disk(disk, do_hotplug=vm.is_active(), path=None)
            return


def _allow_qemu_search(guest, path):
    """
    Let the host QEMU user search the directories leading to generated media.
    """
    if not path:
        return
    try:
        searchdata = virtinst.DeviceDisk.check_path_search(guest.conn, path)
        if searchdata.fixlist:
            virtinst.DeviceDisk.fix_path_search(searchdata)
    except Exception:
        log.debug("Could not adjust search permissions for %s", path, exc_info=True)


def prepare_windows_install_media(guest, options, meter=None, cancel_check=None):
    virtio_iso = download_virtio_win(guest, meter=meter, cancel_check=cancel_check)
    _check_install_cancelled(cancel_check)
    options = dict(options or {})
    if not options.get("arch") and getattr(guest, "os", None) is not None:
        options["arch"] = guest.os.arch
    xml_text = generate_autounattend_xml(options)
    unattend_iso = build_unattended_iso(guest, xml_text, arch=options.get("arch"))
    _allow_qemu_search(guest, virtio_iso)
    _allow_qemu_search(guest, unattend_iso)
    attach_windows_install_media(guest, unattend_iso, virtio_iso)
    return unattend_iso, virtio_iso
