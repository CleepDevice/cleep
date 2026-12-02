#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""Fixture contract tests for Fstab parser (/etc/fstab)."""

import os
import tempfile
import unittest
from unittest.mock import Mock

from cleep.libs.configs.fstab import Fstab
from cleep.libs.internals.cleepfilesystem import CleepFilesystem
from cleep.libs.tests.contracts import assert_fstab_mountpoint, load_configs_fixture
from cleep.libs.tests.lib import TestLib


class FstabFixtureTests(unittest.TestCase):

    BLKID = {
        "/dev/mmcblk0p1": {
            "device": "/dev/mmcblk0p1",
            "uuid": "EBBA-157F",
            "type": "vfat",
            "partuuid": "b294e190-01",
        },
        "/dev/mmcblk0p2": {
            "device": "/dev/mmcblk0p2",
            "uuid": "b3ce35cd-ade9-4755-a4bb-1571e37fc1b9",
            "type": "ext4",
            "partuuid": "b294e190-02",
        },
    }

    def setUp(self):
        TestLib()
        self._tmpdir = tempfile.TemporaryDirectory()
        self.path = os.path.join(self._tmpdir.name, "fstab")
        with open(self.path, "w", encoding="utf-8") as fd:
            fd.write(load_configs_fixture("fstab"))
        self.fs = CleepFilesystem()
        self.fs.enable_write()
        self._orig_conf = Fstab.CONF
        Fstab.CONF = self.path
        self.f = Fstab(self.fs, False)
        blkid = Mock()
        blkid.get_devices.return_value = self.BLKID
        blkid.get_device_by_uuid.side_effect = lambda uuid: next(
            (d for d in self.BLKID.values() if d["uuid"] == uuid), None
        )
        blkid.get_device_by_partuuid.side_effect = lambda partuuid: next(
            (d for d in self.BLKID.values() if d["partuuid"] == partuuid), None
        )
        blkid.get_device.side_effect = lambda device: self.BLKID.get(device)
        self.f.blkid = blkid

    def tearDown(self):
        Fstab.CONF = self._orig_conf
        self._tmpdir.cleanup()

    def test_get_mountpoints_contract(self):
        mountpoints = self.f.get_mountpoints()
        self.assertGreaterEqual(len(mountpoints), 3)
        self.assertIn("/", mountpoints)
        self.assertIn("/home", mountpoints)
        self.assertIn("/media/usb0", mountpoints)
        self.assertIn("/media/test", mountpoints)
        for entry in mountpoints.values():
            assert_fstab_mountpoint(self, entry)
        self.assertTrue(mountpoints["/"]["local"])
        self.assertEqual(mountpoints["/"]["uuid"], "b8e3f3c7-6324-4f58-8009-eace60bda876")
        self.assertEqual(mountpoints["/"]["mounttype"], "ext4")
        self.assertFalse(mountpoints["/media/test"]["local"])
        self.assertEqual(mountpoints["/media/test"]["mounttype"], "nfs")
        self.assertEqual(mountpoints["/media/usb0"]["device"], "/dev/sdb1")


if __name__ == "__main__":
    unittest.main()
