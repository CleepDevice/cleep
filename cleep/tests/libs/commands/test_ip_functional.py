#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""Functional tests: Ip ↔ /sbin/ip (real binary)."""

import logging
import unittest

import pytest

from cleep.libs.commands.ip import Ip
from cleep.libs.tests.contracts import assert_ip_status_entry
from cleep.libs.tests.functional_helpers import setup_functional
from cleep.libs.tests.lib import TestLib


@pytest.mark.functional
class IpFunctionalTests(unittest.TestCase):

    def setUp(self):
        setup_functional(self)
        TestLib.require_binary("/sbin/ip")
        self.i = Ip()

    def test_is_installed_and_get_status(self):
        self.assertTrue(self.i.is_installed())
        status = self.i.get_status()
        logging.info(status)
        self.assertTrue(len(status) > 0, "ip addr returned no interfaces")
        self.assertNotIn("lo", status)
        for entry in status.values():
            assert_ip_status_entry(self, entry)
            # At least one of ipv4/ipv6 should be populated on a live iface.
            self.assertTrue(
                (entry["ipv4"] and len(str(entry["ipv4"])) > 0)
                or (entry["ipv6"] and len(str(entry["ipv6"])) > 0)
                or (entry["mac"] and len(str(entry["mac"])) > 0),
                "interface %s has no ipv4/ipv6/mac" % entry["interface"],
            )
