#!/usr/bin/env python
# -*- coding: utf-8 -*-

import logging
import os
import re
import time
from shutil import copy2

from cleep.exception import CommandError, InvalidParameter, MissingParameter
from cleep.libs.configs.config import Config


class EtcNetworkInterfaces(Config):
    """
    Helper class to update and read /etc/network/interfaces file.

    Note:
        http://elinux.org/Configuring_a_Static_IP_address_on_your_Raspberry_Pi
        https://help.ubuntu.com/lts/serverguide/network-configuration.html#ip-addressing
        https://unix.stackexchange.com/a/128662
        infos about inet default: https://wiki.debian.org/fr/WPA
    """

    CONF = "/etc/network/interfaces"

    CACHE_DURATION = 5.0

    # using bitmask: OPTION_AUTO + OPTION_HOTPLUG
    OPTION_NONE = 0
    OPTION_AUTO = 1
    OPTION_HOTPLUG = 2

    MODE_STATIC = "static"
    MODE_MANUAL = "manual"
    MODE_LOOPBACK = "loopback"
    MODE_DHCP = "dhcp"

    def __init__(self, cleep_filesystem, backup=True):
        """
        Constructor

        Args:
            cleep_filesystem (CleepFilesystem): CleepFilesystem instance
            backup (bool): True to enable backup
        """
        Config.__init__(self, cleep_filesystem, self.CONF, None, backup)

        # members
        self.__last_update = None
        self.__cache = None
        self.logger = logging.getLogger(self.__class__.__name__)
        # self.logger.setLevel(logging.DEBUG)

    def __append_option(self, option, lines, interface):
        """
        Append option line to specified list

        Args:
            option (string): interface option (none=0|auto=1|hotplug=2)
            lines (list): list of lines
            interface (string): interface name
        """
        if option == 0:
            lines.append("\n")
        if option & self.OPTION_AUTO == self.OPTION_AUTO:
            lines.append("auto %s\n" % interface)
        if option & self.OPTION_HOTPLUG == self.OPTION_HOTPLUG:
            lines.append("allow-hotplug %s\n" % interface)

    def get_configurations(self):
        """
        Return interfaces configurations

        Returns:
            dict: dict of configured interfaces::

                {
                    interface name (string): {
                        interface (string): interface name,
                        mode (string): iface mode,
                        address (string): ip address,
                        netmask (string): netmask address,
                        broadcast (string): broadcast address,
                        gateway (string): gateway address,
                        dnsnameservers (string): dns nameservers address,
                        dnsdomain (string): dns domain address,
                        hotplug (bool): True if hotplug interface,
                        auto (bool): True if auto option enabled,
                        wpaconf (string): wpa profile name
                    },
                    ...
                }

        """
        # check cache
        if self.__last_update is not None and (time.time() - self.__last_update) < self.CACHE_DURATION:
            return self.__cache

        entries = {}
        results = self.find(r"^\s*(?:iface\s*(\S+)\s*inet\s*(\S+))\s*$|^\s*(?:(\S+)\s(\S+))\s*$", re.UNICODE | re.MULTILINE)
        current_entry = None
        for group, groups in results:
            # init variables
            new_entry = None
            hotplug = False
            auto = False
            mode = None

            # filter none values
            groups = list(filter(None, groups))

            if group.startswith("allow-hotplug"):
                if groups[1] not in entries:
                    hotplug = True
                    new_entry = groups[1]
                else:
                    current_entry["hotplug"] = True

            elif group.startswith("allow-auto") or group.startswith("auto"):
                if groups[1] not in entries:
                    auto = True
                    new_entry = groups[1]
                else:  # pragma: no cover
                    current_entry["auto"] = True

            elif group.startswith("iface"):
                if groups[0] not in entries:
                    new_entry = groups[0]
                    mode = groups[1]
                else:
                    current_entry["mode"] = groups[1]

            elif current_entry is not None:
                if group.startswith("address"):
                    # format: X.X.X.X
                    current_entry["address"] = groups[1]
                if group.startswith("netmask"):
                    # format: X.X.X.X
                    current_entry["netmask"] = groups[1]
                if group.startswith("broadcast"):
                    # format: X.X.X.X
                    current_entry["broadcast"] = groups[1]
                if group.startswith("gateway"):
                    # format: X.X.X.X
                    current_entry["gateway"] = groups[1]
                if group.startswith("dns-nameservers"):
                    # format: server1 <server2>...
                    current_entry["dnsnameservers"] = groups[1]
                if group.startswith("dns-domain"):
                    # format: server1 <server2>...
                    current_entry["dnsdomain"] = groups[1]
                if group.startswith("wpa-conf") or group.startswith("wpa-roam"):
                    # format: <wpa_supplicant.conf path>
                    current_entry["wpaconf"] = groups[1]

            if new_entry is not None:
                # add new entry
                current_entry = {
                    "interface": new_entry,
                    "mode": mode,
                    "address": None,
                    "netmask": None,
                    "broadcast": None,
                    "gateway": None,
                    "dnsnameservers": None,
                    "dnsdomain": None,
                    "hotplug": hotplug,
                    "auto": auto,
                    "wpaconf": None,
                }
                entries[new_entry] = current_entry

        # handle cache
        self.logger.trace(entries)
        self.__cache = entries
        self.__last_update = time.time()

        return entries

    def get_configuration(self, interface):
        """
        Return specified interface configuration

        Args:
            interface (string): interface name

        Returns:
            dict: interface config (dict)
            None: if interface is not configured

        Raises:
            MissingParameter: if parameter is missing
        """
        # check params
        if interface is None or len(interface) == 0:
            raise MissingParameter('Parameter "interface" is missing')

        interfaces = self.get_configurations()
        if interface in interfaces:
            return interfaces[interface]

        return None

    def __delete_interface(self, interface, mode):
        """
        Delete static or manual interface

        Args:
            interface (dict): interface data as returned by get_configuration
            mode (string): type of configuration (static|manual)

        Returns:
            bool: True if interface is deleted, False otherwise

        Raises:
            MissingParameter
        """
        # check params
        if mode is None or len(mode) == 0:  # pragma: no cover
            raise MissingParameter('Parameter "mode" is missing')
        if mode not in (self.MODE_STATIC, self.MODE_MANUAL):  # pragma: no cover
            raise InvalidParameter(
                "Mode value is invalid (possible values are %s)" % "".join([self.MODE_STATIC, self.MODE_MANUAL])
            )

        # remove options
        if interface["auto"]:
            count = self.remove_pattern(r"^\s*auto\s*%s\s*" % interface["interface"])
            self.logger.debug("Removed %d line with auto option" % count)
            if count == 0:  # pragma: no cover
                self.logger.error("Unable to delete option auto for interface %s" % interface["interface"])
                return False
        if interface["hotplug"]:
            count = self.remove_pattern(r"^\s*allow-hotplug\s*%s\s*" % interface["interface"])
            self.logger.debug("Removed %d line with hotplug option" % count)
            if count == 0:  # pragma: no cover
                self.logger.error("Unable to delete option hotplug for interface %s" % interface["interface"])
                return False

        # remove static conf
        pattern = ""
        count = 0
        header = r"^\s*iface\s*%s\s*inet\s*%s\s*$" % (interface["interface"], mode)
        count += 1
        if interface["address"] is not None and len(interface["address"]) > 0:
            pattern += r"^\s*address\s%s\s*$|" % interface["address"]
            count += 1
        if interface["netmask"] is not None and len(interface["netmask"]) > 0:
            pattern += r"^\s*netmask\s%s\s*$|" % interface["netmask"]
            count += 1
        if interface["gateway"] is not None and len(interface["gateway"]) > 0:
            pattern += r"^\s*gateway\s%s\s*$|" % interface["gateway"]
            count += 1
        if interface["dnsdomain"] is not None and len(interface["dnsdomain"]) > 0:  # pragma: no cover
            pattern += r"^\s*dns-domain\s%s\s*$|" % interface["dnsdomain"]
            count += 1
        if interface["dnsnameservers"] is not None and len(interface["dnsnameservers"]) > 0:
            pattern += r"^\s*dns-nameservers\s%s\s*$|" % interface["dnsnameservers"]
            count += 1
        if interface["broadcast"] is not None and len(interface["broadcast"]) > 0:
            pattern += r"^\s*broadcast\s%s\s*$|" % interface["broadcast"]
            count += 1
        if interface["wpaconf"] is not None and len(interface["wpaconf"]) > 0:
            pattern += r"^\s*wpa-conf\s%s\s*$|" % interface["wpaconf"]
            pattern += r"^\s*wpa-roam\s%s\s*$|" % interface["wpaconf"]
            count += 1

        self.logger.debug("Pattern: %s" % pattern)
        res = self.remove_after(header, r"%s" % pattern[: len(pattern) - 1], count)
        self.logger.debug("Remove_after=%s count=%s" % (res, count))
        if res != count:  # pragma: no cover
            self.logger.debug(
                'It seems all interface "%s" configuration lines were not removed. File "%s" may be corrupted!'
                % (interface["interface"], self.CONF)
            )
            return False

        # handle cache
        self.__last_update = 0

        return True

    def __delete_dhcp_interface(self, interface):
        """
        Delete dhcp interface

        Args:
            interface (dict): interface data as returned by get_configuration

        Returns:
            bool: True if interface deleted
        """
        # remove options
        if interface["auto"]:
            count = self.remove_pattern(r"^\s*auto\s*%s\s*" % interface["interface"])
            if count == 1:
                self.logger.debug("Removed %d line with auto option" % count)

        if interface["hotplug"]:
            count = self.remove_pattern(r"^\s*allow-hotplug\s*%s\s*" % interface["interface"])
            self.logger.debug("Removed %d line with hotplug option" % count)
            if count == 0:  # pragma: no cover
                self.logger.error("Unable to delete option hotplug for interface %s" % interface["interface"])
                return False

        # remove dhcp conf
        pattern = r"^\s*iface\s*%s\s*inet dhcp\s*$" % interface["interface"]
        self.logger.trace("Pattern: %s" % pattern)
        count = self.remove_pattern(pattern)
        self.logger.debug("Removed %d line" % count)
        if count == 0:  # pragma: no cover
            self.logger.error("Unable to delete dhcp for interface %s" % interface["interface"])
            return False

        # handle cache
        self.__last_update = 0

        return True

    def delete_interface(self, interface_name):
        """
        Delete specified interface

        Args:
            interface_name (string): interface name

        Returns:
            bool: True if interface deleted
        """
        # get interface
        interface = self.get_configuration(interface_name)
        if interface is None:
            # interface not found
            return False

        # find interface mode
        if interface["mode"] == self.MODE_DHCP:
            return self.__delete_dhcp_interface(interface)
        elif interface["mode"] in (self.MODE_STATIC, self.MODE_MANUAL):
            return self.__delete_interface(interface, interface["mode"])
        else:
            # undeleteable interface (loopback) or unknown interface
            self.logger.warning(
                'Unable to delete specified interface "%s", interface is loopback or has invalid mode (%s).'
                % (interface_name, interface["mode"])
            )
            return False

    def add_default_interface(self):
        """
        Add default interface

        Returns
            bool: True if interface added successfully
        """
        # check if interface is not already configured (in that case delete it first)
        if self.get_configuration("default") is not None:
            raise InvalidParameter('Interface "default" is already configured')

        lines = []
        lines.append("\n")
        lines.append("iface default inet dhcp\n")

        # handle cache
        self.__last_update = 0

        return self.add_lines(lines)

    def add_static_interface(
        self, interface, option, address, gateway, netmask, dns_nameservers=None, dns_domain=None, broadcast=None, wpa_conf=None
    ):
        """
        Add new static or manual interface

        Args:
            interface (string): interface name
            option (int): interface option mask (none=0|hotplug=1|auto=2)
            address (string): ip address
            gateway (string): router ip address
            netmask (string): netmask
            dns_nameservers (string): domain name servers
            dns_domain (string): dns domain
            broadcast (string): broadcast ip address
            wpa_conf (string): wpa configuration (usually path to wpa_supplicant.conf file)

        Returns
            bool: True if interface added successfully

        Raises:
            MissingParameter, InvalidParameter
        """
        # check params
        if interface is None or len(interface) == 0:
            raise MissingParameter('Parameter "interface" is missing')
        if address is None or len(address) == 0:
            raise MissingParameter('Parameter "address" is missing')
        if gateway is None or len(gateway) == 0:
            raise MissingParameter('Parameter "gateway" is missing')
        if netmask is None or len(netmask) == 0:
            raise MissingParameter('Parameter "netmask" is missing')
        if option is None:
            raise MissingParameter('Parameter "option" is missing')
        if option not in range(0, self.OPTION_NONE + self.OPTION_AUTO + self.OPTION_HOTPLUG + 1):
            raise InvalidParameter('Parameter "option" is invalid')

        # check if interface is not already configured
        if self.get_configuration(interface) is not None:
            raise InvalidParameter('Interface "%s" is already configured' % interface)

        # add new configuration
        lines = []
        lines.append("\n")
        self.__append_option(option, lines, interface)
        lines.append("iface %s inet %s\n" % (interface, self.MODE_STATIC))
        lines.append("  address %s\n" % address)
        lines.append("  netmask %s\n" % netmask)
        lines.append("  gateway %s\n" % gateway)
        if dns_domain is not None and len(dns_domain) > 0:  # pragma: no cover
            lines.append("  dns-domain %s\n" % dns_domain)
        if dns_nameservers is not None and len(dns_nameservers) > 0:
            lines.append("  dns-nameservers %s\n" % dns_nameservers)
        if broadcast is not None and len(broadcast) > 0:
            lines.append("  broadcast %s\n" % broadcast)
        if wpa_conf is not None and len(wpa_conf) > 0:
            lines.append("  wpa-conf %s\n" % wpa_conf)

        # handle cache
        self.__last_update = 0

        return self.add_lines(lines)

    def add_dhcp_interface(self, interface, option):
        """
        Add dhcp interface

        Args:
            interface (string): interface name
            option (int): interface option mask (none=0|hotplug=1|auto=2)

        Returns:
            bool: True if interface added
        """
        # check params
        if interface is None or len(interface) == 0:
            raise MissingParameter('Parameter "interface" is missing')
        if option is None:
            raise MissingParameter('Parameter "option" is missing')
        if option not in range(0, self.OPTION_NONE + self.OPTION_AUTO + self.OPTION_HOTPLUG + 1):
            raise InvalidParameter('Parameter "option" is invalid')

        # check if interface is not already configured
        if self.get_configuration(interface) is not None:
            raise InvalidParameter('Interface "%s" is already configured' % interface)

        # add new configuration
        lines = []
        lines.append("\n")
        self.__append_option(option, lines, interface)
        lines.append("iface %s inet dhcp\n" % interface)

        return self.add_lines(lines)
