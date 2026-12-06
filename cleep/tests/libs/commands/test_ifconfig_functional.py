#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""Functional tests: Ifconfig ↔ netifaces (replaces /sbin/ifconfig parsing)."""

import logging
import unittest

import pytest

from cleep.libs.commands.ifconfig import Ifconfig
from cleep.libs.tests.contracts import assert_ifconfig_interface
from cleep.libs.tests.functional_helpers import setup_functional


@pytest.mark.functional
class IfconfigFunctionalTests(unittest.TestCase):

    def setUp(self):
        setup_functional(self)
        self.i = Ifconfig()

    def test_get_configurations_contract(self):
        interfaces = self.i.get_configurations()
        logging.info(interfaces)
        self.assertNotIn("lo", interfaces)
        self.assertGreaterEqual(len(interfaces), 1, "netifaces returned no interfaces")
        for entry in interfaces.values():
            assert_ifconfig_interface(self, entry)
