#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""Fixture contract tests for Lsblk parser (/bin/lsblk)."""

import unittest
from unittest.mock import Mock

from cleep.libs.commands.lsblk import Lsblk
from cleep.libs.tests.contracts import (
    assert_lsblk_entry,
    command_result,
    load_commands_fixture_lines,
)
from cleep.libs.tests.lib import TestLib


class LsblkFixtureTests(unittest.TestCase):

    def setUp(self):
        TestLib()
        self.l = Lsblk()
        self.l.command = Mock(
            return_value=command_result(load_commands_fixture_lines("lsblk.txt"))
        )

    def test_get_devices_infos_contract(self):
        infos = self.l.get_devices_infos()
        self.assertEqual(set(infos.keys()), {"mmcblk0", "sda"})
        self.assertIn("mmcblk0p1", infos["mmcblk0"])
        self.assertIn("mmcblk0p2", infos["mmcblk0"])
        self.assertIn("sda1", infos["sda"])
        self.assertIn("sda2", infos["sda"])
        for drive in infos.values():
            for name, entry in drive.items():
                assert_lsblk_entry(self, entry, name)

    def test_get_drives_and_partitions(self):
        drives = self.l.get_drives()
        partitions = self.l.get_partitions()
        self.assertEqual(set(drives.keys()), {"mmcblk0", "sda"})
        self.assertEqual(set(partitions.keys()), {"mmcblk0p1", "mmcblk0p2", "sda1", "sda2"})
        for entry in drives.values():
            assert_lsblk_entry(self, entry, "drive")
            self.assertFalse(entry["partition"])
        for entry in partitions.values():
            assert_lsblk_entry(self, entry, "part")
            self.assertTrue(entry["partition"])
        self.assertEqual(partitions["mmcblk0p1"]["mountpoint"], "/boot")
        self.assertEqual(partitions["mmcblk0p2"]["mountpoint"], "/")
        self.assertEqual(partitions["sda1"]["mountpoint"], "/boot/efi")
        self.assertEqual(self.l.get_device_infos("mmcblk0")["name"], "mmcblk0")
        self.assertEqual(self.l.get_device_infos("sda2")["name"], "sda2")
        self.assertIsNone(self.l.get_device_infos("no_such_disk"))


if __name__ == "__main__":
    unittest.main()
