#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""Functional tests: CmdlineTxt ↔ /boot[/firmware]/cmdline.txt (real system file)."""

import logging
import unittest

import pytest

from cleep.libs.configs.cmdlinetxt import CmdlineTxt
from cleep.libs.tests.functional_helpers import (
    cleep_filesystem,
    resolve_boot_file,
    setup_functional,
)
from cleep.libs.tests.lib import TestLib

_CMDLINE_NEEDLES = ("root=", "rootfstype=", "console=")


@pytest.mark.functional
class CmdlineTxtFunctionalTests(unittest.TestCase):

    def setUp(self):
        setup_functional(self)
        path = resolve_boot_file("cmdline.txt", needles=_CMDLINE_NEEDLES)
        stub = resolve_boot_file("cmdline.txt")
        TestLib.require_path_or_skip(
            self,
            path or stub or CmdlineTxt.CONF,
            "%s not present (Pi boot layout; mount host /boot or /boot/firmware in CI)"
            % (path or stub or CmdlineTxt.CONF),
        )
        if path is None:
            self.skipTest(
                "cmdline.txt present but missing boot tokens "
                "(empty stub — prefer mounting host /boot/firmware in CI)"
            )

        class _BootCmdline(CmdlineTxt):
            CONF = path

        # RO /boot mounts cannot create cmdline.backup.txt
        self.conf = _BootCmdline(cleep_filesystem(), backup=False)

    def test_exists_and_read_content(self):
        self.assertTrue(self.conf.exists())
        content = self.conf.get_content()
        logging.info("cmdline.txt=%r", content)
        self.assertIsInstance(content, list)
        joined = "".join(content).strip()
        self.assertTrue(len(joined) > 0)
        self.assertTrue(
            any(token in joined for token in _CMDLINE_NEEDLES),
            "cmdline.txt missing expected boot tokens",
        )

    def test_console_flag_is_bool(self):
        enabled = self.conf.is_console_enabled()
        logging.info("console enabled=%s", enabled)
        self.assertIsInstance(enabled, bool)
