#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""Functional tests: WpaSupplicantConf ↔ wpa_supplicant files / wpa_passphrase."""

import logging
import os
import unittest

import pytest

from cleep.libs.configs.wpasupplicantconf import WpaSupplicantConf
from cleep.libs.tests.functional_helpers import cleep_filesystem, setup_functional
from cleep.libs.tests.lib import TestLib


@pytest.mark.functional
class WpaSupplicantConfFunctionalTests(unittest.TestCase):

    def setUp(self):
        setup_functional(self)
        TestLib.require_binary("/usr/bin/wpa_passphrase")
        self.conf = WpaSupplicantConf(cleep_filesystem(), backup=False)

    def test_get_configurations_contract(self):
        # Default conf may be absent on some images; missing path is a migration signal
        # only when Cleep expects wifi stack preinstalled.
        if not os.path.exists(WpaSupplicantConf.DEFAULT_CONF):
            raise AssertionError(
                "Required path missing (OS migration signal): %s"
                % WpaSupplicantConf.DEFAULT_CONF
            )
        configurations = self.conf.get_configurations()
        logging.info("wpa configurations=%s", configurations)
        self.assertIsInstance(configurations, dict)

    def test_wpa_passphrase_produces_psk(self):
        lines = self.conf.wpa_passphrase("cleep-functional-ssid", "cleep-functional-pass")
        logging.info("wpa_passphrase lines=%s", lines)
        self.assertTrue(any(line.strip().startswith("psk=") for line in lines))
