# Copyright 2017 Red Hat, Inc.
#
# This work is licensed under the GNU GPLv2 or later.
# See the COPYING file in the top-level directory.

from ..xmlbuilder import XMLBuilder, XMLChildProperty, XMLProperty


XMLBuilder.register_namespace("qemu", "http://libvirt.org/schemas/domain/qemu/1.0")


class _XMLNSQemuArg(XMLBuilder):
    XML_NAME = "qemu:arg"

    value = XMLProperty("./@value")


class _XMLNSQemuEnv(XMLBuilder):
    XML_NAME = "qemu:env"

    name = XMLProperty("./@name")
    value = XMLProperty("./@value")


class DomainXMLNSQemu(XMLBuilder):
    """
    Class for generating <qemu:commandline> XML
    """

    XML_NAME = "qemu:commandline"
    _XML_PROP_ORDER = ["args", "envs"]

    args = XMLChildProperty(_XMLNSQemuArg)
    envs = XMLChildProperty(_XMLNSQemuEnv)


class _XMLNSQemuOverrideProperty(XMLBuilder):
    XML_NAME = "qemu:property"

    name = XMLProperty("./@name")
    type = XMLProperty("./@type")
    value = XMLProperty("./@value")


class _XMLNSQemuOverrideFrontend(XMLBuilder):
    XML_NAME = "qemu:frontend"

    properties = XMLChildProperty(_XMLNSQemuOverrideProperty)


class _XMLNSQemuOverrideDevice(XMLBuilder):
    XML_NAME = "qemu:device"

    alias = XMLProperty("./@alias")
    frontend = XMLChildProperty(_XMLNSQemuOverrideFrontend, is_single=True)


class DomainXMLNSQemuOverride(XMLBuilder):
    """
    Class for generating <qemu:override> XML
    """

    XML_NAME = "qemu:override"

    devices = XMLChildProperty(_XMLNSQemuOverrideDevice)

    def get_device(self, alias):
        for dev in self.devices:
            if dev.alias == alias:
                return dev
        return None

    def get_property(self, alias, name):
        dev = self.get_device(alias)
        if not dev:
            return None
        for prop in dev.frontend.properties:
            if prop.name == name:
                return prop
        return None

    def set_property(self, alias, name, proptype, value):
        dev = self.get_device(alias)
        if not dev:
            dev = self.devices.add_new()
            dev.alias = alias

        prop = self.get_property(alias, name)
        if value is None:
            if prop:
                dev.frontend.remove_child(prop)
            if not list(dev.frontend.properties):
                self.remove_child(dev)
            if not list(self.devices):
                self.clear()
            return

        if not prop:
            prop = dev.frontend.properties.add_new()
            prop.name = name
        prop.type = proptype
        prop.value = str(value)

    def clear_device(self, alias):
        dev = self.get_device(alias)
        if dev:
            self.remove_child(dev)
        if not list(self.devices):
            self.clear()
