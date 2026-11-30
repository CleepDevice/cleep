#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""Functional tests: DhcpcdConf ↔ /etc/dhcpcd.conf (real system file)."""

import logging
import unittest

import pytest

from cleep.libs.configs.dhcpcdconf import DhcpcdConf
from cleep.libs.tests.contracts import assert_dhcpcd_interface
from cleep.libs.tests.functional_helpers import cleep_filesystem, setup_functional
from cleep.libs.tests.lib import TestLib


@pytest.mark.functional
class DhcpcdConfFunctionalTests(unittest.TestCase):

    def setUp(self):
        setup_functional(self)
        TestLib.require_path(DhcpcdConf.CONF)
        self.conf = DhcpcdConf(cleep_filesystem(), backup=False)

    def test_exists_and_get_configurations(self):
        self.assertTrue(self.conf.exists())
        configurations = self.conf.get_configurations()
        logging.info("dhcpcd configurations=%s", configurations)
        self.assertIsInstance(configurations, dict)
        for entry in configurations.values():
            assert_dhcpcd_interface(self, entry)

    def test_is_installed_is_bool(self):
        installed = self.conf.is_installed()
        logging.info("dhcpcd installed/running=%s", installed)
        self.assertIsInstance(installed, bool)
