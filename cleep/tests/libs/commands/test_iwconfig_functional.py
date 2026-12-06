#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""Functional tests: Iwconfig ↔ /sbin/iwconfig (real binary)."""

import logging
import unittest

import pytest

from cleep.libs.commands.iwconfig import Iwconfig
from cleep.libs.tests.functional_helpers import setup_functional
from cleep.libs.tests.lib import TestLib


@pytest.mark.functional
class IwconfigFunctionalTests(unittest.TestCase):

    def setUp(self):
        setup_functional(self)
        TestLib.require_binary("/sbin/iwconfig")
        self.i = Iwconfig()

    def test_get_interfaces_contract(self):
        interfaces = self.i.get_interfaces()
        logging.info(interfaces)
        self.assertIsInstance(interfaces, dict)
        for name, entry in interfaces.items():
            self.assertIsInstance(name, str)
            self.assertTrue(len(name) > 0)
            self.assertIsInstance(entry, dict)
            self.assertIn("network", entry)
