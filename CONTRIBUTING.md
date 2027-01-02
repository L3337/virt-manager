# Contribute to L3337 virt-manager

## Contents

- [Run code from git](#run-code-from-git)
  - [Using Python venv for dependencies](#using-python-venv-for-dependencies)
  - [Fedora system packages](#fedora-system-packages)
  - [Debian and Ubuntu system packages](#debian-and-ubuntu-system-packages)
  - [Arch Linux system packages](#arch-linux-system-packages)
- [Bug reporting](#bug-reporting)
- [Writing patches](#writing-patches)
- [Submitting patches](#submitting-patches)
- [UI design](#ui-design)
- [Translations](#translations)
- [Bump the version](#bump-the-version)
- [Advanced testing](#advanced-testing)
  - [UI tests](#ui-tests)
- [Build the RPM](#build-the-rpm)
- [Build the Debian package](#build-the-debian-package)
- [Build the Flatpak](#build-the-flatpak)
- [Install with Meson](#install-with-meson)
- [Prerequisite software](#prerequisite-software)
- [Optional software](#optional-software)
- [Publishing a release](#publishing-a-release)

## Run code from git

Generally virt-* tools can be run straight from git. For example
for virt-manager:

```
git clone https://github.com/L3337/virt-manager
cd virt-manager
./virt-manager --debug
```

The other tools like `virt-install` should work similarly. Install
the dependencies first. Distro libraries that pip cannot provide are
listed below. User package install instructions are in
[INSTALL.md](INSTALL.md).

### Using Python venv for dependencies

`virt-manager` can be run from the source tree after its dependencies
are installed:

```sh
python3 -m venv venv
source venv/bin/activate
pip install -e .
./virt-manager --debug
```

`pip` installs the Python packages listed in [pyproject.toml](pyproject.toml)
and [requirements.txt](requirements.txt): PyGObject, libvirt-python,
requests, and argcomplete. Optional test tools are in
[requirements-dev.txt](requirements-dev.txt).

PyGObject and libvirt-python are published on PyPI as source packages, so
`pip install` compiles them. That build needs a C compiler and development
headers. If pip reports that a C or C++ compiler is missing, install the
build packages listed for your distro below and rerun `pip install -e .`.

Some dependencies cannot be installed with pip. Those are the GTK libraries
and GObject introspection typelibs that PyGObject loads at runtime, plus a
few system tools. Install the distro packages below before running
`pip install`.

The other git wrappers, `./virt-install`, `./virt-clone`, and `./virt-xml`,
work the same way.

The automated UI tests need additional distro packages, including dogtail,
Xvfb, and openbox. See the [UI tests](#ui-tests) section.

### Fedora system packages

Install the system libraries pip cannot provide, plus the compiler and
headers needed to build PyGObject and libvirt-python:

```sh
sudo dnf install \
  gtk3 libvirt-glib gtk-vnc2 spice-gtk3 vte291 gtksourceview4 \
  libosinfo python3-libxml2 dconf glib2 xorriso libvirt-client \
  gcc python3-devel pkgconf-pkg-config python3-docutils \
  gobject-introspection-devel cairo-gobject-devel libvirt-devel
```

To create and run local virtual machines, also install libvirt and QEMU:

```sh
sudo dnf install libvirt-daemon-kvm qemu-kvm libvirt-daemon-config-network
sudo systemctl enable --now virtqemud.socket
```

### Debian and Ubuntu system packages

Install the system libraries pip cannot provide, plus the compiler and
headers needed to build PyGObject and libvirt-python:

```sh
sudo apt install \
  gir1.2-gtk-3.0 gir1.2-libvirt-glib-1.0 gir1.2-libosinfo-1.0 \
  gir1.2-gtk-vnc-2.0 gir1.2-gtksource-4 gir1.2-vte-2.91 \
  gir1.2-spiceclientgtk-3.0 python3-libxml2 libosinfo-bin \
  libglib2.0-bin dconf-gsettings-backend xorriso libvirt-clients \
  gcc python3-dev pkg-config libgirepository-2.0-dev \
  libcairo2-dev libvirt-dev
```

On older Debian or Ubuntu releases, `libgirepository-2.0-dev` may be named
`libgirepository1.0-dev`.

### Arch Linux system packages

Install the system libraries pip cannot provide, plus the compiler and
headers needed to build PyGObject and libvirt-python:

```sh
sudo pacman -S \
  gtk3 libvirt-glib gtk-vnc spice-gtk vte3 gtksourceview4 \
  libosinfo python-libxml2 dconf glib2 libisoburn cpio \
  gcc pkgconf gobject-introspection cairo libvirt python-docutils
```

## Bug reporting

Bug reports should go to our [GitHub issue tracker](https://github.com/L3337/virt-manager/issues).

The bug tracker is for issues affecting the latest code only.
If you installed L3337 virt-manager from this project's Fedora,
Enterprise Linux, Debian, Ubuntu, or Flatpak packages, file the
bug here.

If you suspect the bug also affects upstream virt-manager code, please confirm
it by running the latest
[upstream](https://github.com/virt-manager/virt-manager) code using the steps
above.


## Writing patches

The following commands will be useful for anyone writing patches:

```sh
meson setup build
meson test -C build
```

Any patches shouldn't change the output of 'pytest' or 'pylint'. Depending
on what version of libvirt or pylint is installed, you may see some
pre-existing errors from these commands. The important thing is that
any changes you make do not add additional errors.

The 'test' command requires [`pylint`](https://github.com/PyCQA/pylint),
[`pycodestyle`](https://github.com/pycqa/pycodestyle) and
[`pytest`](https://github.com/pytest-dev/pytest/) to be installed.
If [`codespell`](https://github.com/codespell-project/codespell) is installed,
it will be invoked as well. These tools can be installed with
`pip install -r requirements-dev.txt`.

Patches to `virtinst/` code should ideally not regress code coverage
testing. Run `pytest --cov` to see a coverage report
before and after your contribution, and ensure no new lines show up.
Maintainers can help you out if you aren't sure how to test your code.

One useful way to manually test virt-manager's UI is using libvirt's
unit test driver. From the source directory, launch virt-manager like:
```sh
./virt-manager --connect test://$PWD/tests/testdriver.xml
```

This testdriver has many fake XML definitions that can be used to see each bit
of virt-manager's UI. It also enables testing the various wizards without
having to alter your host virt config.

The command line tools can be tested similarly. To run a virt-install
command that won't alter your host config, you can do:

```sh
./virt-install --connect test:///default --debug ...
```

`--connect test:///default` here is libvirt's built in unit test driver.

The L3337 virt-manager UI files are in the `ui/` directory.


## Submitting patches

The [L3337 virt-manager git repo](https://github.com/L3337/virt-manager) is
hosted on GitHub. All patches should be submitted there.


## UI design

If you are planning to add a feature to the L3337 virt-manager UI, please read
[DESIGN.md](DESIGN.md) first. Features that do not fit the goals specified in
that document may be rejected. If you are unsure if your feature is a good fit
for L3337 virt-manager, please open a [GitHub
issue](https://github.com/L3337/virt-manager/issues) before you start coding!


## Translations

Currently the fork has no translators, the new translations are somewhat out of
date and falling back to English in many instances.

If there is sufficient interest in providing translations, please submit a GitHub
issue and we will assist.

## Bump the version

The application version lives in [`meson.build`](meson.build):

```meson
project('virt-manager',
  version: 'NEW_VERSION',
```

Meson copies that value into the generated `virtinst/build.cfg` at configure
time. Installed builds, `--version`, the About dialog, debug logs, and
screenshot metadata all read `BuildConfig.version` from that file. The RPM
`Version:` field is `@VERSION@` in [`virt-manager.spec.in`](virt-manager.spec.in),
and Meson fills it from `meson.project_version()`.
[`packaging/rpm/build.sh`](packaging/rpm/build.sh) also reads the version from
`meson.build`. Flatpak and COPR builds run Meson on this tree, so they pick up
the same value.

Keep [`pyproject.toml`](pyproject.toml) in sync. That file is the pip package
version:

```toml
version = "NEW_VERSION"
```

The Debian package version comes from
[`packaging/debian/changelog`](packaging/debian/changelog), not from
`meson.build`. [`packaging/debian/build.sh`](packaging/debian/build.sh) uses
the Meson version only for the source directory name. `dpkg-buildpackage`
reads the `.deb` version from the top changelog entry, so a stale Debian
changelog still builds the previous package version.

When you bump the version, update these files together:

1. `meson.build` — canonical version
2. `pyproject.toml` — pip metadata
3. [`data/io.github.l3337.virt-manager.metainfo.xml.in`](data/io.github.l3337.virt-manager.metainfo.xml.in)
   — add a new `<release>` entry at the top of `<releases>`, with the new
   version and the release date. Keep later entries in reverse chronological
   order. Each new version must be greater than the previous one, because RPM,
   DNF, and Flatpak treat a lower number as a downgrade.
4. `virt-manager.spec.in` — add a `%changelog` entry for the new version.
   Leave `Version: @VERSION@` unchanged.
5. [`NEWS.md`](NEWS.md) — add a release section at the top
6. [`po/virt-manager.pot`](po/virt-manager.pot) — update `Project-Id-Version`
   in the header. Individual `.po` headers can wait for the next translation
   refresh.
7. [`packaging/debian/changelog`](packaging/debian/changelog) — add a new
   entry at the top for `NEW_VERSION-1`. Keep later entries. Use
   `unstable` as the distribution and `urgency=medium`, matching the
   existing entries:

```
l3337-virt-manager (NEW_VERSION-1) unstable; urgency=medium

  * Short summary of the release changes

 -- L3337 <L3337@noreply.github.com>  DDD, DD MMM YYYY HH:MM:SS +0000
```

   `unstable` is the Debian changelog distribution for this package. It is
   copied into the `.changes` file and does not choose the published APT
   suite. [`packaging/debian/publish.sh`](packaging/debian/publish.sh)
   publishes the `.deb` to the `stable` suite.

Do not edit generated files such as `virtinst/build.cfg` or `virt-manager.spec`.
Python code does not hard-code the application version.

After editing, search the tree for the old version string and confirm that the
remaining hits are historical notes, such as older `NEWS.md` sections or
earlier Debian changelog entries. `rg` skips gitignored packaging build
directories, so this search still covers `packaging/debian/changelog`:

```sh
rg -n "OLD_VERSION" --glob '!.git/**'
```

Then configure a build and check the generated files. If `build/` already
exists, add `--reconfigure`:

```sh
meson setup build -Dtests=disabled
grep '^version =' build/virtinst/build.cfg
grep '^Version:' build/virt-manager.spec
```

An installed or packaged build should print the new version:

```sh
virt-manager --version
```

A checkout run as `./virt-manager --version` prints an empty version until
Meson has generated `virtinst/build.cfg`. That file is a build product, not a
second place to store the version.


## Advanced testing

There's a few standalone specialty tests:

```sh
pytest --uitests                # dogtail UI test suite. This takes over your desktop
pytest tests/test_urls.py       # Test fetching media from live distro URLs
pytest tests/test_inject.py     # Test live virt-install --initrd-inject
```

To see full debug output from test runs, use
`pytest --capture=no --log-level=debug ...`

### UI tests

The UI tests in `tests/uitests` drive virt-manager through the
accessibility bus with dogtail. On Fedora, install the tools with:

```sh
sudo dnf install python3-dogtail xorg-x11-server-Xvfb openbox
```

`scripts/run-uitests.sh` runs the suite on a private 1920x1080 Xvfb
display, so it does not take over your desktop. It starts its own D-Bus
session, the AT-SPI services, and openbox, and it keeps settings in a
temporary directory. Extra arguments are passed to `pytest --uitests`:

```sh
scripts/run-uitests.sh                                  # Full UI suite
scripts/run-uitests.sh tests/uitests/test_manager.py    # One test file
scripts/run-uitests.sh -k testManagerWindowCleanup      # One test
```

The script uses `python3` from your `PATH`. That interpreter needs
PyGObject, libvirt-python, pytest, and dogtail. Set `PYTHON` to choose
another interpreter, for example `PYTHON=/usr/bin/python3 scripts/run-uitests.sh`.

The UI tests wait 0.4 seconds between input actions. Shorter delays make
menu clicks unreliable. This delay is set in
`tests/uitests/lib/_dogtailinit.py`.

Most UI tests use libvirt's test driver. Tests that need real
virtualization are skipped when their dependencies are missing:

| Tests | Skipped without | Fedora packages |
| --- | --- | --- |
| `test_inspection.py` | libguestfs Python bindings | `python3-libguestfs` |
| QEMU tests in `test_livetests.py` | A working `qemu:///system` connection with KVM | `libvirt-daemon-kvm` |
| LXC tests in `test_livetests.py` | A working `lxc:///` connection | `libvirt-daemon-lxc` |
| `testLiveHotplug`, `testLiveExternalSnapshots` | `qemu-img` | `qemu-img` |
| `testFirmwareRename` | UEFI firmware and an emulated TPM | `edk2-ovmf`, `swtpm-tools` |

For the live tests, enable the libvirt sockets with
`sudo systemctl enable --now virtqemud.socket virtlxcd.socket` and make
sure your user can manage those connections.

## Build the RPM

The Fedora and Enterprise Linux package is named `l3337-virt-manager`.
Build it from this checkout:

```sh
packaging/rpm/build.sh
sudo dnf install packaging/rpm/out/l3337-virt-manager-*.rpm
l3337-virt-manager
```

## Build the Debian package

Build the Debian package from this checkout:

```sh
sudo apt install debhelper dh-python gettext meson ninja-build python3-docutils dpkg-dev
packaging/debian/build.sh
sudo apt install ./packaging/debian/out/l3337-virt-manager_*.deb
l3337-virt-manager
```

## Build the Flatpak

Build and install the Flatpak from this checkout:

```sh
git submodule update --init --recursive
packaging/flatpak/build.sh
packaging/flatpak/install.sh
flatpak run io.github.l3337.virt-manager
```

The local repo contains only this app. `install.sh` adds the Flathub remote
if needed, installs `org.freedesktop.Platform` 26.08, and then installs
`io.github.l3337.virt-manager//stable`.

## Install with Meson

To install the software into `/usr/local` (usually), you can do:

```sh
meson setup build
meson install -C build
```

Meson also needs `gettext`, `python3-devel` or the distro equivalent, and
`python3-docutils` to build man pages.

## Prerequisite software

A detailed RPM dependency list can be found in
[virt-manager.spec.in](virt-manager.spec.in).

Minimum version requirements of major components:

   - gettext >= 0.19.6
   - python >= 3.11
   - gtk3 >= 3.22
   - libvirt-python >= 0.6.0
   - pygobject3 >= 3.31.3
   - libosinfo >= 0.2.10
   - gtksourceview >= 3

On Debian or Ubuntu based distributions, you need to install the
`gobject-introspection` bindings for some dependencies like `libvirt-glib`
and `libosinfo`. Look for package names that start with `'gir'`, for example
`gir1.2-libosinfo-1.0`.

## Optional software

`virt-manager` can optionally use [libguestfs](http://libguestfs.org/)
for inspecting the guests.  For this, `python-libguestfs` >= 1.22 is needed.

## Publishing a release

Push a `v*` tag that matches `meson.build`, for example `v5.1.1`.
`.github/workflows/publish-release.yml` then builds the Flatpak, RPMs, and
Debian package, publishes the Flatpak remote, Debian APT repository, and
RPM repositories to GitHub Pages, and creates the GitHub Release.

One-time setup before the first publish:

1. Enable GitHub Pages for this repository and set Source to GitHub Actions.
2. Run `packaging/flatpak/generate-signing-key.sh`.
3. Add repository secrets `FLATPAK_GPG_PRIVATE_KEY` and
   `FLATPAK_GPG_KEY_ID` from that key.
4. Run `packaging/debian/generate-signing-key.sh`.
5. Add repository secret `DEBIAN_GPG_PRIVATE_KEY` with the contents of
   `packaging/debian/signing/private.asc`, and secret `DEBIAN_GPG_KEY_ID`
   with the fingerprint printed by that script.
6. Run `packaging/rpm/generate-signing-key.sh`.
7. Add repository secret `RPM_GPG_PRIVATE_KEY` with the contents of
   `packaging/rpm/signing/private.asc`, and secret `RPM_GPG_KEY_ID`
   with the fingerprint printed by that script.
8. After a COPR project exists, optionally add `COPR_LOGIN` and
   `COPR_TOKEN` repository secrets so a release tag also starts a COPR
   rebuild.

To publish an existing tag again, run the Publish release workflow and
enter the tag name.
