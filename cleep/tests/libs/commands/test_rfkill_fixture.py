#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""Fixture contract tests for Rfkill parser (/usr/sbin/rfkill --json)."""

import unittest
from unittest.mock import Mock

from cleep.libs.commands.rfkill import Rfkill
from cleep.libs.tests.contracts import (
    assert_rfkill_entry,
    command_result,
    load_commands_fixture,
)
from cleep.libs.tests.lib import TestLib


class RfkillFixtureTests(unittest.TestCase):

    def setUp(self):
        TestLib()
        self.r = Rfkill()
        self.r.command = Mock(return_value=command_result(load_commands_fixture("rfkill.json")))

    def test_wifi_and_bluetooth_infos(self):
        wifi = self.r.get_wifi_infos()
        bluetooth = self.r.get_bluetooth_infos()
        assert_rfkill_entry(self, wifi)
        assert_rfkill_entry(self, bluetooth)
        self.assertEqual(
            wifi,
            {
                "device": "phy0",
                "id": 0,
                "desc": "Wireless LAN",
                "blocked": True,
            },
        )
        self.assertEqual(
            bluetooth,
            {
                "device": "hci0",
                "id": 1,
                "desc": "Bluetooth",
                "blocked": False,
            },
        )


if __name__ == "__main__":
    unittest.main()
