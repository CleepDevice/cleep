#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""Functional tests: Lsblk ↔ /bin/lsblk (real binary)."""

import logging
import unittest

import pytest

from cleep.libs.commands.lsblk import Lsblk
from cleep.libs.tests.contracts import assert_lsblk_entry
from cleep.libs.tests.functional_helpers import setup_functional
from cleep.libs.tests.lib import TestLib


@pytest.mark.functional
class LsblkFunctionalTests(unittest.TestCase):

    def setUp(self):
        setup_functional(self)
        TestLib.require_binary("/bin/lsblk")
        self.l = Lsblk()

    def test_get_devices_infos_contract(self):
        infos = self.l.get_devices_infos()
        logging.info(infos)
        self.assertTrue(len(infos) > 0, "lsblk returned no drives")
        for drive in infos.values():
            self.assertTrue(len(drive) > 0)
            for name, entry in drive.items():
                assert_lsblk_entry(self, entry, name)
                self.assertIsInstance(entry["size"], int)
                self.assertIsInstance(entry["totalsize"], int)

    def test_get_drives_partitions_and_lookup(self):
        drives = self.l.get_drives()
        partitions = self.l.get_partitions()
        self.assertTrue(len(drives) > 0)
        self.assertTrue(len(partitions) > 0)
        for name, entry in drives.items():
            assert_lsblk_entry(self, entry, name)
            self.assertFalse(entry["partition"])
        for name, entry in partitions.items():
            assert_lsblk_entry(self, entry, name)
            self.assertTrue(entry["partition"])
        drive_name = next(iter(drives.keys()))
        part_name = next(iter(partitions.keys()))
        self.assertIsNotNone(self.l.get_device_infos(drive_name))
        self.assertIsNotNone(self.l.get_device_infos(part_name))
        self.assertIsNone(self.l.get_device_infos("cleep_nonexistent_disk_xyz"))
