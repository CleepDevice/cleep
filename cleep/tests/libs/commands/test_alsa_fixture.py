#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""Fixture contract tests for Alsa parsers (aplay / arecord / amixer)."""

import unittest
from unittest.mock import Mock

from cleep.libs.commands.alsa import Alsa
from cleep.libs.tests.common import get_log_level
from cleep.libs.tests.contracts import (
    assert_alsa_controls,
    assert_alsa_devices,
    command_result,
    load_commands_fixture,
)
from cleep.libs.tests.lib import TestLib

LOG_LEVEL = get_log_level()
PLAYBACK_PATTERN = ("Mono", r"\[(\d*)%\]")


class AlsaFixtureTests(unittest.TestCase):

    def setUp(self):
        TestLib()
        self.a = Alsa(Mock())

    def _mock_stdout(self, fixture_name):
        self.a.command = Mock(return_value=command_result(load_commands_fixture(fixture_name)))

    def test_playback_devices_bcm2835(self):
        self._mock_stdout("alsa_aplay_list_devices.txt")
        devices = self.a.get_playback_devices()
        assert_alsa_devices(self, devices, require_non_empty=True)
        self.assertEqual(devices[0]["name"], "ALSA")
        self.assertEqual(devices[0]["desc"], "bcm2835 ALSA")
        self.assertIn(0, devices[0]["devices"])
        self.assertIn(1, devices[0]["devices"])
        self.assertEqual(devices[0]["devices"][0]["name"], "bcm2835 ALSA")
        self.assertEqual(devices[0]["devices"][1]["name"], "bcm2835 IEC958/HDMI")

    def test_playback_devices_headphones_and_usb(self):
        self._mock_stdout("alsa_aplay_list_devices_headphones_usb.txt")
        devices = self.a.get_playback_devices()
        assert_alsa_devices(self, devices, require_non_empty=True)
        self.assertEqual(set(devices.keys()), {0, 1})
        self.assertEqual(devices[0]["name"], "Headphones")
        self.assertEqual(devices[1]["name"], "UACDemoV10")
        self.assertEqual(devices[1]["devices"][0]["desc"], "USB Audio")

    def test_capture_devices(self):
        self._mock_stdout("alsa_arecord_list_devices.txt")
        devices = self.a.get_capture_devices()
        assert_alsa_devices(self, devices, require_non_empty=True)
        self.assertEqual(devices[0]["name"], "IXP")
        self.assertEqual(devices[0]["devices"][0]["name"], "ATI IXP AC97")

    def test_simple_controls_and_controls(self):
        self._mock_stdout("alsa_amixer_scontrols.txt")
        self.assertEqual(self.a.get_simple_controls(), ["PCM"])

        self._mock_stdout("alsa_amixer_controls.txt")
        controls = self.a.get_controls()
        assert_alsa_controls(self, controls, require_non_empty=True)
        self.assertEqual(controls[0]["numid"], 3)
        self.assertEqual(controls[0]["iface"], "MIXER")
        self.assertEqual(controls[0]["name"], "PCM Playback Route")
        self.assertEqual({c["numid"] for c in controls}, {1, 2, 3})

    def test_get_volume_from_amixer_get(self):
        self._mock_stdout("alsa_amixer_get_pcm.txt")
        volume = self.a.get_volume("PCM", PLAYBACK_PATTERN)
        self.assertEqual(volume, 77)


if __name__ == "__main__":
    unittest.main()
