#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""Functional tests: CleepAudio ↔ /etc/modprobe.d/cleep-audio.conf."""

import logging
import os
import unittest

import pytest

from cleep.libs.configs.cleepaudio import CleepAudio
from cleep.libs.tests.functional_helpers import cleep_filesystem, setup_functional


@pytest.mark.functional
class CleepAudioFunctionalTests(unittest.TestCase):

    def setUp(self):
        setup_functional(self)
        self.conf = CleepAudio(cleep_filesystem(), backup=False)

    def test_exists_is_bool(self):
        exists = self.conf.exists()
        logging.info("cleep-audio.conf exists=%s", exists)
        self.assertIsInstance(exists, bool)

    def test_blacklist_query_when_present(self):
        if not os.path.exists(CleepAudio.CONF):
            self.skipTest(
                "%s not present (optional until audio modules are managed)"
                % CleepAudio.CONF
            )
        blacklisted = self.conf.is_module_blacklisted("snd-usb-audio")
        logging.info("snd-usb-audio blacklisted=%s", blacklisted)
        self.assertIsInstance(blacklisted, bool)
