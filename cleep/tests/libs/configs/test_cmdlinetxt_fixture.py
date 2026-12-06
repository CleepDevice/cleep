#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""Fixture contract tests for CmdlineTxt parser (/boot/cmdline.txt)."""

import os
import tempfile
import unittest

from cleep.libs.configs.cmdlinetxt import CmdlineTxt
from cleep.libs.internals.cleepfilesystem import CleepFilesystem
from cleep.libs.tests.contracts import load_configs_fixture
from cleep.libs.tests.lib import TestLib


class CmdlineTxtFixtureTests(unittest.TestCase):

    def setUp(self):
        TestLib()
        self._tmpdir = tempfile.TemporaryDirectory()
        self.path = os.path.join(self._tmpdir.name, "cmdline.txt")
        with open(self.path, "w", encoding="utf-8") as fd:
            fd.write(load_configs_fixture("cmdline.txt"))
        self.fs = CleepFilesystem()
        self.fs.enable_write()
        self._orig_conf = CmdlineTxt.CONF
        CmdlineTxt.CONF = self.path
        self.conf = CmdlineTxt(self.fs)

    def tearDown(self):
        CmdlineTxt.CONF = self._orig_conf
        self._tmpdir.cleanup()

    def test_exists_content_and_console_flag(self):
        self.assertTrue(self.conf.exists())
        content = "".join(self.conf.get_content())
        self.assertIn("root=PARTUUID=b294e190-02", content)
        self.assertIn("rootfstype=ext4", content)
        self.assertIsInstance(self.conf.is_console_enabled(), bool)
        self.assertTrue(self.conf.is_console_enabled())


if __name__ == "__main__":
    unittest.main()
