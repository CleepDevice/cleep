#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""Fixture contract tests for DhcpcdConf parser (/etc/dhcpcd.conf)."""

import os
import tempfile
import unittest

from cleep.libs.configs.dhcpcdconf import DhcpcdConf
from cleep.libs.internals.cleepfilesystem import CleepFilesystem
from cleep.libs.tests.contracts import assert_dhcpcd_interface, load_configs_fixture
from cleep.libs.tests.lib import TestLib


class DhcpcdConfFixtureTests(unittest.TestCase):

    def setUp(self):
        TestLib()
        self._tmpdir = tempfile.TemporaryDirectory()
        self.path = os.path.join(self._tmpdir.name, "dhcpcd.conf")
        with open(self.path, "w", encoding="utf-8") as fd:
            fd.write(load_configs_fixture("dhcpcd.conf"))
        self.fs = CleepFilesystem()
        self.fs.enable_write()
        self._orig_conf = DhcpcdConf.CONF
        DhcpcdConf.CONF = self.path
        self.conf = DhcpcdConf(self.fs, backup=False)

    def tearDown(self):
        DhcpcdConf.CONF = self._orig_conf
        self._tmpdir.cleanup()

    def test_get_configurations_contract(self):
        configurations = self.conf.get_configurations()
        self.assertIn("eth0", configurations)
        entry = configurations["eth0"]
        assert_dhcpcd_interface(self, entry)
        self.assertEqual(entry["ip_address"], "192.168.1.250")
        self.assertEqual(entry["netmask"], "255.255.255.0")
        self.assertEqual(entry["gateway"], "192.168.1.1")
        self.assertEqual(entry["dns_address"], "192.168.1.1")


if __name__ == "__main__":
    unittest.main()
