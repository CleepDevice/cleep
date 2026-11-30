#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""Fixture contract tests for Ip parser (/sbin/ip addr)."""

import unittest
from unittest.mock import Mock

from cleep.libs.commands.ip import Ip
from cleep.libs.tests.contracts import (
    assert_ip_status_entry,
    command_result,
    load_commands_fixture,
)
from cleep.libs.tests.lib import TestLib


class IpFixtureTests(unittest.TestCase):

    def setUp(self):
        TestLib()
        self.i = Ip()
        self.i.command = Mock(return_value=command_result(load_commands_fixture("ip_addr.txt")))

    def test_get_status_contract(self):
        status = self.i.get_status()
        self.assertEqual(set(status.keys()), {"eth0", "wlan0"})
        self.assertNotIn("lo", status)
        for entry in status.values():
            assert_ip_status_entry(self, entry)

        self.assertEqual(status["eth0"]["ipv4"], "192.168.1.232")
        self.assertEqual(status["eth0"]["netmask"], "255.255.255.0")
        self.assertEqual(status["eth0"]["ipv6"], "fe80::c91d:2bd7:28ed:64ed")
        self.assertEqual(status["eth0"]["prefixlen"], 64)
        self.assertEqual(status["eth0"]["mac"], "b8:27:eb:72:9e:bf")

        self.assertEqual(status["wlan0"]["ipv4"], "192.168.1.245")
        self.assertEqual(status["wlan0"]["mac"], "b8:27:eb:27:cb:ea")


if __name__ == "__main__":
    unittest.main()
