#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""Functional tests: Fstab ↔ /etc/fstab (real system file)."""

import logging
import unittest

import pytest

from cleep.libs.configs.fstab import Fstab
from cleep.libs.tests.contracts import assert_fstab_mountpoint
from cleep.libs.tests.functional_helpers import cleep_filesystem, setup_functional
from cleep.libs.tests.lib import TestLib


@pytest.mark.functional
class FstabFunctionalTests(unittest.TestCase):

    def setUp(self):
        setup_functional(self)
        TestLib.require_path(Fstab.CONF)
        TestLib.require_binary("/sbin/blkid")
        self.conf = Fstab(cleep_filesystem(), backup=False)

    def test_get_mountpoints_contract(self):
        mountpoints = self.conf.get_mountpoints()
        logging.info("mountpoints=%s", mountpoints)
        self.assertIsInstance(mountpoints, dict)
        if not mountpoints:
            self.skipTest(
                "fstab has no parsable mountpoints "
                "(Docker stub or unsupported device keys — mount host /etc/fstab in CI)"
            )
        self.assertIn("/", mountpoints)
        for entry in mountpoints.values():
            assert_fstab_mountpoint(self, entry)
            self.assertIsInstance(entry["mounttype"], str)
            self.assertTrue(len(entry["mounttype"]) > 0)

    def test_get_all_devices(self):
        devices = self.conf.get_all_devices()
        logging.info("devices=%s", devices)
        self.assertIsInstance(devices, dict)
