#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""Functional tests: Blkid ↔ /sbin/blkid (real binary)."""

import logging
import unittest

import pytest

from cleep.libs.commands.blkid import Blkid
from cleep.libs.tests.contracts import assert_blkid_entry
from cleep.libs.tests.functional_helpers import setup_functional
from cleep.libs.tests.lib import TestLib


@pytest.mark.functional
class BlkidFunctionalTests(unittest.TestCase):

    def setUp(self):
        setup_functional(self)
        TestLib.require_binary("/sbin/blkid")
        self.b = Blkid()

    def test_get_devices_and_lookups(self):
        devices = self.b.get_devices()
        logging.info(devices)
        self.assertTrue(len(devices) > 0, "blkid returned no devices")
        for device in devices.values():
            assert_blkid_entry(self, device)
        device = next(iter(devices.values()))
        self.assertEqual(self.b.get_device(device["device"]), device)
        self.assertEqual(self.b.get_device_by_uuid(device["uuid"]), device)
        if device["partuuid"]:
            self.assertEqual(self.b.get_device_by_partuuid(device["partuuid"]), device)
        self.assertIsNone(self.b.get_device_by_uuid("cleep-nonexistent-uuid"))
        self.assertIsNone(self.b.get_device("cleep_nonexistent_device"))
