#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""Fixture contract tests for Blkid parser (/sbin/blkid)."""

import unittest
from unittest.mock import Mock

from cleep.libs.commands.blkid import Blkid
from cleep.libs.tests.contracts import assert_blkid_entry, load_commands_fixture_lines
from cleep.libs.tests.lib import TestLib


class BlkidFixtureTests(unittest.TestCase):

    def setUp(self):
        TestLib()
        self.b = Blkid()
        self.b.command = Mock(
            return_value={
                "killed": False,
                "error": False,
                "stdout": load_commands_fixture_lines("blkid.txt"),
            }
        )

    def test_get_devices_contract_and_lookups(self):
        devices = self.b.get_devices()
        self.assertEqual(len(devices), 2)
        self.assertIn("/dev/mmcblk0p1", devices)
        self.assertIn("/dev/mmcblk0p2", devices)
        # Whole-disk PTUUID-only line must not become a device entry.
        self.assertNotIn("/dev/mmcblk0", devices)

        boot = devices["/dev/mmcblk0p1"]
        root = devices["/dev/mmcblk0p2"]
        assert_blkid_entry(self, boot)
        assert_blkid_entry(self, root)
        self.assertEqual(boot["uuid"], "EBBA-157F")
        self.assertEqual(boot["type"], "vfat")
        self.assertEqual(boot["partuuid"], "b294e190-01")
        self.assertEqual(root["uuid"], "b3ce35cd-ade9-4755-a4bb-1571e37fc1b9")
        self.assertEqual(root["type"], "ext4")

        self.assertEqual(self.b.get_device("/dev/mmcblk0p1"), boot)
        self.assertEqual(self.b.get_device_by_uuid(boot["uuid"]), boot)
        self.assertEqual(self.b.get_device_by_partuuid(root["partuuid"]), root)
        self.assertIsNone(self.b.get_device_by_uuid("missing-uuid"))
        self.assertIsNone(self.b.get_device("/dev/missing"))


if __name__ == "__main__":
    unittest.main()
