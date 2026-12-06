#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""Fixture contract tests for ConfigTxt parser (/boot/config.txt)."""

import os
import tempfile
import unittest

from cleep.libs.configs.configtxt import ConfigTxt
from cleep.libs.internals.cleepfilesystem import CleepFilesystem
from cleep.libs.tests.contracts import load_configs_fixture
from cleep.libs.tests.lib import TestLib


class ConfigTxtFixtureTests(unittest.TestCase):

    def setUp(self):
        TestLib()
        self._tmpdir = tempfile.TemporaryDirectory()
        self.path = os.path.join(self._tmpdir.name, "config.txt")
        with open(self.path, "w", encoding="utf-8") as fd:
            fd.write(load_configs_fixture("config.txt"))
        self.fs = CleepFilesystem()
        self.fs.enable_write()
        self._orig_conf = ConfigTxt.CONF
        # Point parser at fixture without touching real /boot/config.txt
        ConfigTxt.CONF = self.path
        self.conf = ConfigTxt(self.fs, backup=False)

    def tearDown(self):
        ConfigTxt.CONF = self._orig_conf
        self._tmpdir.cleanup()

    def test_exists_content_and_audio_flag(self):
        self.assertTrue(self.conf.exists())
        content = "".join(self.conf.get_content())
        self.assertIn("dtparam=audio=on", content)
        self.assertTrue(self.conf.is_audio_enabled())


if __name__ == "__main__":
    unittest.main()
