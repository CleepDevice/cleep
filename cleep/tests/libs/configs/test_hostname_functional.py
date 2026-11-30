#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""Functional tests: Hostname ↔ /etc/hostname (real system file)."""

import logging
import unittest

import pytest

from cleep.libs.configs.hostname import Hostname
from cleep.libs.tests.functional_helpers import cleep_filesystem, setup_functional
from cleep.libs.tests.lib import TestLib


@pytest.mark.functional
class HostnameFunctionalTests(unittest.TestCase):

    def setUp(self):
        setup_functional(self)
        TestLib.require_path(Hostname.CONF)
        self.conf = Hostname(cleep_filesystem(), backup=False)

    def test_get_hostname(self):
        hostname = self.conf.get_hostname()
        logging.info("hostname=%r", hostname)
        self.assertIsInstance(hostname, str)
        self.assertTrue(len(hostname.strip()) > 0)
        # Hostname tokens are single labels without whitespace.
        self.assertNotIn(" ", hostname.strip())
