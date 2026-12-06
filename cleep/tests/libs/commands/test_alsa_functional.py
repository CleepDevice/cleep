#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""Functional tests: Alsa ↔ /usr/bin/aplay, arecord, amixer (real binaries)."""

import logging
import unittest
from unittest.mock import Mock

import pytest

from cleep.libs.commands.alsa import Alsa
from cleep.libs.tests.contracts import assert_alsa_controls, assert_alsa_devices
from cleep.libs.tests.functional_helpers import setup_functional
from cleep.libs.tests.lib import TestLib


@pytest.mark.functional
class AlsaFunctionalTests(unittest.TestCase):

    def setUp(self):
        setup_functional(self)
        TestLib.require_binary("/usr/bin/aplay")
        TestLib.require_binary("/usr/bin/arecord")
        TestLib.require_binary("/usr/bin/amixer")
        self.a = Alsa(Mock())

    def test_get_playback_and_capture_devices(self):
        playback = self.a.get_playback_devices()
        capture = self.a.get_capture_devices()
        logging.info("playback=%s capture=%s", playback, capture)
        # Host may have no capture devices; playback usually has at least one card.
        assert_alsa_devices(self, playback)
        assert_alsa_devices(self, capture)
        for card in playback.values():
            self.assertIsInstance(card["name"], str)
            self.assertTrue(len(card["name"]) > 0)
            for sub in card["devices"].values():
                self.assertIsInstance(sub["cardid"], int)
                self.assertIsInstance(sub["deviceid"], int)

    def test_get_controls(self):
        simple = self.a.get_simple_controls()
        controls = self.a.get_controls()
        logging.info("simple=%s controls=%s", simple, controls)
        self.assertIsInstance(simple, list)
        for name in simple:
            self.assertIsInstance(name, str)
            self.assertTrue(len(name) > 0)
        assert_alsa_controls(self, controls)
