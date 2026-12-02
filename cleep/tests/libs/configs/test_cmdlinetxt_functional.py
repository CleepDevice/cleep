#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""Functional tests: CmdlineTxt ↔ /boot/cmdline.txt (real system file)."""

import logging
import unittest

import pytest

from cleep.libs.configs.cmdlinetxt import CmdlineTxt
from cleep.libs.tests.functional_helpers import cleep_filesystem, setup_functional
from cleep.libs.tests.lib import TestLib


@pytest.mark.functional
class CmdlineTxtFunctionalTests(unittest.TestCase):

    def setUp(self):
        setup_functional(self)
        TestLib.require_path_or_skip(
            self,
            CmdlineTxt.CONF,
            "%s not present (Pi boot layout; mount host /boot in CI)" % CmdlineTxt.CONF,
        )
        self.conf = CmdlineTxt(cleep_filesystem())

    def test_exists_and_read_content(self):
        self.assertTrue(self.conf.exists())
        content = self.conf.get_content()
        logging.info("cmdline.txt=%r", content)
        self.assertIsInstance(content, list)
        joined = "".join(content).strip()
        self.assertTrue(len(joined) > 0)
        self.assertTrue(
            "root=" in joined or "rootfstype=" in joined or "console=" in joined,
            "cmdline.txt missing expected boot tokens",
        )

    def test_console_flag_is_bool(self):
        enabled = self.conf.is_console_enabled()
        logging.info("console enabled=%s", enabled)
        self.assertIsInstance(enabled, bool)
