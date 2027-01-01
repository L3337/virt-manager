# L3337 virt-manager UI design philosophy

**L3337 virt-manager** is a libvirt toolbox with a more modern UI and
simpler common workflows. The original virt-manager functionality and
workflows remain available.

## Goals

* Common tasks should be easy, with defaults that are hard to break.
* Original and advanced workflows remain available through Advanced Mode,
  Details, host tools, and XML editing.
* Stability comes before new features.
* The project is in maintenance mode. Work here is bug fixes and needed
  backports from original virt-manager.

## Common use

Easy Mode covers common VM creation. The manager window and VM window use
cleaned-up menus and controls. UI for common tasks should stay simple.

## Full virt-manager use

Advanced Mode is the original creation workflow. Details pages, host
management, and XML editing remain the path for low-level libvirt access.
Features that are risky, uncommon, or likely to fail should show a warning,
and may stay hidden until the user asks for them.

## Constraints

* The UI stays on GTK 3, because the SPICE and VNC console widgets currently
  require it. Features that GTK 3 cannot support are out of scope. A GTK 4
  port is not planned. A later rewrite may use other technology.
* The UI uses system themes and symbolic icons. Light and dark appearance
  follow the desktop. Custom theme engines are out of scope.
* Layouts should remain usable on modest host screens such as 720p or
  1366x768.
* The VM display should keep as much window space as practical.

## Judging a UI change

A UI change fits when it helps a common task, keeps original capability
reachable, fits GTK 3 and the current maintenance scope, and leaves the
product a libvirt toolbox with simplified common workflows.

## Non-goals

* A GTK 4 port
* Custom theming
* Hiding or removing original workflows
* Major disruptive UI features
