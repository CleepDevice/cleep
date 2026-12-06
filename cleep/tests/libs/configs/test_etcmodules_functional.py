#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""Functional tests: EtcModules ↔ /etc/modules (real system file)."""

import logging
import unittest

import pytest

from cleep.libs.configs.etcmodules import EtcModules
from cleep.libs.tests.functional_helpers import cleep_filesystem, setup_functional
from cleep.libs.tests.lib import TestLib


@pytest.mark.functional
class EtcModulesFunctionalTests(unittest.TestCase):

    def setUp(self):
        setup_functional(self)
        TestLib.require_path(EtcModules.CONF)
        self.conf = EtcModules(cleep_filesystem(), backup=False)

    def test_exists_and_module_queries_are_bool(self):
        self.assertTrue(self.conf.exists())
        onewire = self.conf.is_onewire_enabled()
        sound = self.conf.is_embedded_sound_enabled()
        logging.info("onewire=%s embedded_sound=%s", onewire, sound)
        self.assertIsInstance(onewire, bool)
        self.assertIsInstance(sound, bool)
