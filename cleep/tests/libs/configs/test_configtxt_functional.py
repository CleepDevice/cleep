#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""Functional tests: ConfigTxt ↔ /boot[/firmware]/config.txt (real system file)."""

import logging
import unittest

import pytest

from cleep.libs.configs.configtxt import ConfigTxt
from cleep.libs.tests.functional_helpers import (
    cleep_filesystem,
    resolve_boot_file,
    setup_functional,
)
from cleep.libs.tests.lib import TestLib

_CONFIG_NEEDLES = ("dtparam", "dtoverlay", "=")


@pytest.mark.functional
class ConfigTxtFunctionalTests(unittest.TestCase):

    def setUp(self):
        setup_functional(self)
        path = resolve_boot_file("config.txt", needles=_CONFIG_NEEDLES)
        stub = resolve_boot_file("config.txt")
        TestLib.require_path_or_skip(
            self,
            path or stub or ConfigTxt.CONF,
            "%s not present (Pi boot layout; mount host /boot or /boot/firmware in CI)"
            % (path or stub or ConfigTxt.CONF),
        )
        if path is None:
            self.skipTest(
                "config.txt present but empty of boot params "
                "(empty stub — prefer mounting host /boot/firmware in CI)"
            )

        class _BootConfig(ConfigTxt):
            CONF = path

        self.conf = _BootConfig(cleep_filesystem(), backup=False)

    def test_exists_and_read_content(self):
        self.assertTrue(self.conf.exists())
        content = self.conf.get_content()
        logging.info("config.txt lines=%s", len(content) if content else None)
        self.assertIsInstance(content, list)
        self.assertTrue(len(content) > 0)
        joined = "".join(content)
        # Raspberry Pi boot config markers commonly present after OS upgrades.
        self.assertTrue(
            any(token in joined for token in _CONFIG_NEEDLES),
            "config.txt content looks empty of boot params",
        )

    def test_audio_flag_is_bool(self):
        enabled = self.conf.is_audio_enabled()
        logging.info("audio enabled=%s", enabled)
        self.assertIsInstance(enabled, bool)
