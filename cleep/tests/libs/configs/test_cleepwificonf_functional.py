#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""Functional tests: CleepWifiConf ↔ /boot/cleepwifi.conf (real system file)."""

import logging
import unittest

import pytest

from cleep.libs.configs.cleepwificonf import CleepWifiConf
from cleep.libs.tests.functional_helpers import setup_functional


@pytest.mark.functional
class CleepWifiConfFunctionalTests(unittest.TestCase):

    def setUp(self):
        setup_functional(self)
        self.conf = CleepWifiConf()

    def test_exists_is_bool(self):
        exists = self.conf.exists()
        logging.info("cleepwifi.conf exists=%s", exists)
        self.assertIsInstance(exists, bool)

    def test_parse_when_present(self):
        if not self.conf.exists():
            self.skipTest(
                "%s not present (optional first-boot wifi provisioning file)"
                % CleepWifiConf.CONF
            )
        configuration = self.conf.get_configuration()
        logging.info("cleepwifi.conf=%s", configuration)
        self.assertIsInstance(configuration, dict)
        for key in ("network", "password", "encryption", "hidden"):
            self.assertIn(key, configuration)
