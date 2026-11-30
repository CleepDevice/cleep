#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""Functional tests: Cmdline ↔ /proc/cmdline (real system file)."""

import logging
import unittest

import pytest

from cleep.libs.configs.cmdline import Cmdline
from cleep.libs.tests.functional_helpers import setup_functional
from cleep.libs.tests.lib import TestLib


@pytest.mark.functional
class CmdlineFunctionalTests(unittest.TestCase):

    def setUp(self):
        setup_functional(self)
        TestLib.require_path("/proc/cmdline")
        TestLib.require_binary("/bin/cat")
        TestLib.require_binary("/sbin/blkid")
        TestLib.require_binary("/bin/lsblk")
        self.cmdline = Cmdline()

    def test_get_root_drive_and_partition(self):
        drive = self.cmdline.get_root_drive()
        partition = self.cmdline.get_root_partition()
        logging.info("root drive=%r partition=%r", drive, partition)
        self.assertIsInstance(drive, str)
        self.assertTrue(len(drive) > 0)
        self.assertIsInstance(partition, str)
        self.assertTrue(len(partition) > 0)
        # Partition name should reference the drive (mmcblk0p2 / sda2 / nvme0n1p2).
        self.assertTrue(
            partition.startswith(drive) or drive in partition,
            "partition %r does not relate to drive %r" % (partition, drive),
        )
