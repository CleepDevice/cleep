#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""Functional tests: EtcNetworkInterfaces ↔ /etc/network/interfaces (real system file)."""

import logging
import unittest

import pytest

from cleep.libs.configs.etcnetworkinterfaces import EtcNetworkInterfaces
from cleep.libs.tests.functional_helpers import cleep_filesystem, setup_functional
from cleep.libs.tests.lib import TestLib


@pytest.mark.functional
class EtcNetworkInterfacesFunctionalTests(unittest.TestCase):

    def setUp(self):
        setup_functional(self)
        TestLib.require_path(EtcNetworkInterfaces.CONF)
        self.conf = EtcNetworkInterfaces(cleep_filesystem(), backup=False)

    def test_exists_and_get_configurations(self):
        self.assertTrue(self.conf.exists())
        configurations = self.conf.get_configurations()
        logging.info("interfaces configurations=%s", configurations)
        self.assertIsInstance(configurations, dict)
