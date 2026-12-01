#!/usr/bin/env python
# -*- coding: utf-8 -*-

import logging
import unittest
from unittest.mock import Mock, patch

from cleep.exception import InvalidParameter, MissingParameter
from cleep.libs.commands.wpacli import Wpacli
from cleep.libs.configs.wpasupplicantconf import WpaSupplicantConf
from cleep.libs.tests.common import get_log_level
from cleep.libs.tests.lib import TestLib

LOG_LEVEL = get_log_level()
LIST_NETWORKS = [
    "Selected interface 'p2p-dev-wlan0'",
    "network id / ssid / bssid / flags",
    "0   MyWifi    any",
]
LIST_NETWORKS_STATUS = [
    "Selected interface 'wlan0'",
    "network id / ssid / bssid / flags",
    "0   MyWifi    any    [CURRENT]",
    "1   OtherWifi    any    [DISABLED]",
    "2   ThirdWifi    aa:bb:cc:dd:ee:ff",
]
SCAN_NETWORKS = [
    "bssid / frequency / signal level / flags / ssid",
    "b6:39:56:76:d5:58   2472    -86 [WPA2-PSK-CCMP][WPS][ESS]   MyWifi",
]
OK = ["Selected interface 'wlan0'", "OK"]
FAIL = ["Selected interface 'wlan0'", "FAIL"]


def _res(stdout, returncode=0, error=False, killed=False):
    return {
        "returncode": returncode,
        "error": error,
        "killed": killed,
        "stdout": stdout,
        "stderr": [],
    }


class WpacliTests(unittest.TestCase):
    def setUp(self):
        TestLib()
        logging.basicConfig(
            level=LOG_LEVEL, format="%(asctime)s %(name)s %(levelname)s : %(message)s"
        )
        self.w = Wpacli()

    def tearDown(self):
        pass

    def _mock_commands(self, mapping, default=None):
        """
        Mock self.w.command dispatching result on command substring (first match wins).
        Returns the mock to inspect calls.
        """
        if default is None:
            default = _res(OK)

        def fake_command(command, *args, **kwargs):
            for key, value in mapping.items():
                if key in command:
                    return value
            return default

        self.w.command = Mock(side_effect=fake_command)
        return self.w.command

    def _commands_called(self):
        return [call.args[0] for call in self.w.command.call_args_list]

    # ------------------------------------------------------------------ scan

    @patch("cleep.libs.commands.wpacli.sleep")
    def test_scan_networks(self, time_sleep_mock):
        self.w.command = Mock(return_value=_res(SCAN_NETWORKS))

        networks = self.w.scan_networks(interface="wlan0", duration=2.0)
        logging.debug(networks)

        self.assertEqual(
            networks,
            {
                "wlan0": {
                    "MyWifi": {
                        "interface": "wlan0",
                        "network": "MyWifi",
                        "encryption": "wpa2",
                        "signallevel": 17,
                    }
                }
            },
        )
        time_sleep_mock.assert_called_with(2.0)
        self.assertEqual(self.w.scanned_networks, networks)

    @patch("cleep.libs.commands.wpacli.sleep")
    def test_scan_networks_interface_none(self, time_sleep_mock):
        stdout = [
            "Selected interface 'wlan0'",
            "bssid / frequency / signal level / flags / ssid",
            "b6:39:56:76:d5:58   2472    -86 [WPA2-PSK-CCMP][WPS][ESS]   MyWifi",
            "Selected interface 'wlan1'",
            "bssid / frequency / signal level / flags / ssid",
            "b6:39:56:76:d5:59   2472    -50 [WEP][ESS]   OtherWifi",
        ]
        self._mock_commands({"scan_results": _res(stdout)})

        networks = self.w.scan_networks(interface=None, duration=1.0)
        logging.debug(networks)

        self.assertIn("wlan0", networks)
        self.assertIn("wlan1", networks)
        self.assertEqual(networks["wlan0"]["MyWifi"]["encryption"], "wpa2")
        self.assertEqual(networks["wlan1"]["OtherWifi"]["encryption"], "wep")
        # interface value is the given param
        self.assertIsNone(networks["wlan0"]["MyWifi"]["interface"])
        called = self._commands_called()
        self.assertIn("/sbin/wpa_cli scan", called)
        self.assertIn("/sbin/wpa_cli scan_results", called)
        time_sleep_mock.assert_called_with(1.0)

    @patch("cleep.libs.commands.wpacli.sleep")
    def test_scan_networks_interface_none_without_selected_interface(self, _sleep):
        # no "Selected interface" line and no interface: network is ignored
        self._mock_commands({"scan_results": _res(SCAN_NETWORKS)})

        networks = self.w.scan_networks(interface=None)

        self.assertEqual(networks, {})

    @patch("cleep.libs.commands.wpacli.sleep")
    def test_scan_networks_scan_results_failed(self, _sleep):
        self._mock_commands({"scan_results": _res([], returncode=1)})

        self.assertEqual(self.w.scan_networks(interface="wlan0"), {})

    @patch("cleep.libs.commands.wpacli.sleep")
    def test_scan_networks_signal_fallback(self, _sleep):
        self._mock_commands({"scan_results": _res(SCAN_NETWORKS)})

        with patch(
            "cleep.libs.commands.wpacli.Tools.dbm_to_percent",
            side_effect=Exception("Test error"),
        ):
            networks = self.w.scan_networks(interface="wlan0")

        # signal level is the raw int value since conversion failed
        self.assertEqual(networks["wlan0"]["MyWifi"]["signallevel"], -86)

    @patch("cleep.libs.commands.wpacli.sleep")
    def test_scan_networks_encryption_types(self, _sleep):
        stdout = [
            "bssid / frequency / signal level / flags / ssid",
            "b6:39:56:76:d5:01   2472    -50 [WPA2-PSK-CCMP][ESS]   Wpa2Net",
            "b6:39:56:76:d5:02   2472    -50 [WPA-PSK-TKIP][ESS]   WpaNet",
            "b6:39:56:76:d5:03   2472    -50 [WEP][ESS]   WepNet",
            "b6:39:56:76:d5:04   2472    -50 [ESS]   OpenNet",
        ]
        self._mock_commands({"scan_results": _res(stdout)})

        networks = self.w.scan_networks(interface="wlan0")["wlan0"]

        self.assertEqual(networks["Wpa2Net"]["encryption"], WpaSupplicantConf.ENCRYPTION_TYPE_WPA2)
        self.assertEqual(networks["WpaNet"]["encryption"], WpaSupplicantConf.ENCRYPTION_TYPE_WPA)
        self.assertEqual(networks["WepNet"]["encryption"], WpaSupplicantConf.ENCRYPTION_TYPE_WEP)
        self.assertEqual(
            networks["OpenNet"]["encryption"], WpaSupplicantConf.ENCRYPTION_TYPE_UNSECURED
        )

    # ------------------------------------------------------ configured networks

    def test_get_configured_networks(self):
        self.w.command = Mock(return_value=_res(LIST_NETWORKS))

        networks = self.w.get_configured_networks()
        logging.debug("networks=%s", networks)

        self.assertEqual(
            networks,
            {
                "MyWifi": {
                    "id": "0",
                    "ssid": "MyWifi",
                    "bssid": "any",
                    "status": 1,
                }
            },
        )

    def test_get_configured_networks_status(self):
        self.w.command = Mock(return_value=_res(LIST_NETWORKS_STATUS))

        networks = self.w.get_configured_networks()

        self.assertEqual(networks["MyWifi"]["status"], Wpacli.STATUS_CURRENT)
        self.assertEqual(networks["OtherWifi"]["status"], Wpacli.STATUS_DISABLED)
        self.assertEqual(networks["ThirdWifi"]["status"], Wpacli.STATUS_ENABLED)
        self.assertEqual(networks["ThirdWifi"]["bssid"], "aa:bb:cc:dd:ee:ff")
        self.assertEqual(self.w.configured_networks, networks)

    def test_get_configured_networks_command_failed(self):
        self.w.command = Mock(return_value=_res([], returncode=1, error=True))

        self.assertEqual(self.w.get_configured_networks(), {})

    # ---------------------------------------------------------- enable/disable

    def test_enable_network(self):
        self._mock_commands({"list_networks": _res(LIST_NETWORKS_STATUS)})

        self.assertTrue(self.w.enable_network("MyWifi"))

        called = self._commands_called()
        self.assertIn("/sbin/wpa_cli enable_network 0", called)
        self.assertIn("/sbin/wpa_cli save_config", called)

    def test_enable_network_failed(self):
        self._mock_commands(
            {"list_networks": _res(LIST_NETWORKS_STATUS), "enable_network": _res(FAIL)}
        )

        self.assertFalse(self.w.enable_network("MyWifi"))
        self.assertNotIn("/sbin/wpa_cli save_config", self._commands_called())

    def test_enable_network_command_error(self):
        self._mock_commands(
            {
                "list_networks": _res(LIST_NETWORKS_STATUS),
                "enable_network": _res([], returncode=1, error=True),
            }
        )

        self.assertFalse(self.w.enable_network("MyWifi"))

    def test_enable_network_unknown(self):
        self._mock_commands({"list_networks": _res(LIST_NETWORKS_STATUS)})

        self.assertFalse(self.w.enable_network("Unknown"))
        self.assertNotIn("/sbin/wpa_cli enable_network 0", self._commands_called())

    def test_disable_network(self):
        self._mock_commands({"list_networks": _res(LIST_NETWORKS_STATUS)})

        self.assertTrue(self.w.disable_network("OtherWifi"))

        called = self._commands_called()
        self.assertIn("/sbin/wpa_cli disable_network 1", called)
        self.assertIn("/sbin/wpa_cli save_config", called)

    def test_disable_network_failed(self):
        self._mock_commands(
            {"list_networks": _res(LIST_NETWORKS_STATUS), "disable_network": _res(FAIL)}
        )

        self.assertFalse(self.w.disable_network("MyWifi"))
        self.assertNotIn("/sbin/wpa_cli save_config", self._commands_called())

    def test_disable_network_unknown(self):
        self._mock_commands({"list_networks": _res(LIST_NETWORKS_STATUS)})

        self.assertFalse(self.w.disable_network("Unknown"))

    # ------------------------------------------------------------ remove/select

    def test_remove_network(self):
        self._mock_commands({"list_networks": _res(LIST_NETWORKS_STATUS)})

        self.assertTrue(self.w.remove_network("MyWifi"))

        called = self._commands_called()
        self.assertIn("/sbin/wpa_cli remove_network 0", called)
        self.assertIn("/sbin/wpa_cli save_config", called)

    def test_remove_network_failed(self):
        self._mock_commands(
            {"list_networks": _res(LIST_NETWORKS_STATUS), "remove_network": _res(FAIL)}
        )

        self.assertFalse(self.w.remove_network("MyWifi"))
        self.assertNotIn("/sbin/wpa_cli save_config", self._commands_called())

    def test_remove_network_unknown(self):
        self._mock_commands({"list_networks": _res(LIST_NETWORKS_STATUS)})

        self.assertFalse(self.w.remove_network("Unknown"))

    def test_select_network(self):
        self._mock_commands({"list_networks": _res(LIST_NETWORKS_STATUS)})

        self.assertTrue(self.w.select_network("OtherWifi"))

        called = self._commands_called()
        self.assertIn("/sbin/wpa_cli select_network 1", called)
        self.assertIn("/sbin/wpa_cli save_config", called)

    def test_select_network_failed(self):
        self._mock_commands(
            {"list_networks": _res(LIST_NETWORKS_STATUS), "select_network": _res(FAIL)}
        )

        self.assertFalse(self.w.select_network("MyWifi"))
        self.assertNotIn("/sbin/wpa_cli save_config", self._commands_called())

    def test_select_network_unknown(self):
        self._mock_commands({"list_networks": _res(LIST_NETWORKS_STATUS)})

        self.assertFalse(self.w.select_network("Unknown"))

    def test_configured_networks_refreshed_after_change(self):
        commands = self._mock_commands({"list_networks": _res(LIST_NETWORKS_STATUS)})

        self.assertTrue(self.w.enable_network("MyWifi"))
        # cache is invalidated after successful change: list is fetched again
        self.assertTrue(self.w.disable_network("MyWifi"))

        list_calls = [c for c in self._commands_called() if "list_networks" in c]
        self.assertEqual(len(list_calls), 2)
        self.assertTrue(commands.called)

    def test_configured_networks_cached(self):
        self._mock_commands({"list_networks": _res(LIST_NETWORKS_STATUS)})
        self.w.get_configured_networks()

        self.assertFalse(self.w.enable_network("Unknown"))

        list_calls = [c for c in self._commands_called() if "list_networks" in c]
        self.assertEqual(len(list_calls), 1)

    # -------------------------------------------------------------- add_network

    def test_add_network_invalid_params(self):
        with self.assertRaises(MissingParameter) as cm:
            self.w.add_network(None, "wpa2", "pwd")
        self.assertEqual(str(cm.exception), "Parameter network is missing")
        with self.assertRaises(MissingParameter):
            self.w.add_network("", "wpa2", "pwd")
        with self.assertRaises(MissingParameter) as cm:
            self.w.add_network("net", None, "pwd")
        self.assertEqual(str(cm.exception), "Parameter encryption is missing")
        with self.assertRaises(InvalidParameter) as cm:
            self.w.add_network("net", "bad", "pwd")
        self.assertEqual(str(cm.exception), "Parameter encryption is not valid")
        with self.assertRaises(MissingParameter) as cm:
            self.w.add_network("net", "wpa2", None)
        self.assertEqual(str(cm.exception), "Parameter password is missing")

    def test_add_network_success(self):
        self._mock_commands(
            {
                "list_networks": _res(LIST_NETWORKS_STATUS),
                "add_network": _res(["Selected interface 'wlan0'", "5"]),
            }
        )

        self.assertTrue(self.w.add_network("NewWifi", "wpa2", "secret", hidden=True))

        called = self._commands_called()
        self.assertIn("/sbin/wpa_cli set_network 5 ssid '\"NewWifi\"'", called)
        self.assertIn("/sbin/wpa_cli set_network 5 key_mgmt WPA-PSK WPA-EAP", called)
        self.assertIn("/sbin/wpa_cli set_network 5 psk '\"secret\"'", called)
        self.assertIn("/sbin/wpa_cli set_network 5 scan_ssid 1", called)

    def test_add_network_unsecured_no_password(self):
        self._mock_commands(
            {
                "list_networks": _res(LIST_NETWORKS_STATUS),
                "add_network": _res(["Selected interface 'wlan0'", "3"]),
            }
        )

        self.assertTrue(
            self.w.add_network("NewWifi", WpaSupplicantConf.ENCRYPTION_TYPE_UNSECURED, "")
        )

        called = self._commands_called()
        self.assertIn("/sbin/wpa_cli set_network 3 key_mgmt NONE", called)
        self.assertFalse([c for c in called if " psk " in c])
        self.assertFalse([c for c in called if "scan_ssid" in c])

    def test_add_network_already_configured(self):
        self._mock_commands({"list_networks": _res(LIST_NETWORKS_STATUS)})

        self.assertFalse(self.w.add_network("MyWifi", "wpa2", "secret"))
        self.assertNotIn("/sbin/wpa_cli add_network", self._commands_called())

    def test_add_network_invalid_network_id(self):
        self._mock_commands(
            {
                "list_networks": _res(LIST_NETWORKS_STATUS),
                "add_network": _res(["Selected interface 'wlan0'", "notanumber"]),
            }
        )

        self.assertFalse(self.w.add_network("NewWifi", "wpa2", "secret"))

    def test_add_network_command_failed(self):
        self._mock_commands(
            {
                "list_networks": _res(LIST_NETWORKS_STATUS),
                "add_network": _res([], returncode=1, error=True),
            }
        )

        self.assertFalse(self.w.add_network("NewWifi", "wpa2", "secret"))

    def _add_network_failing(self, failing_key):
        self._mock_commands(
            {
                "list_networks": _res(LIST_NETWORKS_STATUS),
                "add_network": _res(["Selected interface 'wlan0'", "5"]),
                failing_key: _res(FAIL),
            }
        )
        return self.w.add_network("NewWifi", "wpa2", "secret", hidden=True)

    def test_add_network_set_ssid_failed(self):
        self.assertFalse(self._add_network_failing("ssid"))
        self.assertNotIn("key_mgmt", " ".join(self._commands_called()))

    def test_add_network_set_encryption_failed(self):
        self.assertFalse(self._add_network_failing("key_mgmt"))
        self.assertNotIn(" psk ", " ".join(self._commands_called()))

    def test_add_network_set_password_failed(self):
        self.assertFalse(self._add_network_failing(" psk "))
        self.assertNotIn("scan_ssid", " ".join(self._commands_called()))

    def test_add_network_set_hidden_failed(self):
        self.assertFalse(self._add_network_failing("scan_ssid"))

    # ------------------------------------------------------- reconfigure/status

    @patch("cleep.libs.commands.wpacli.sleep")
    def test_reconfigure_interface(self, sleep_mock):
        self.w.command = Mock(return_value=_res(OK))

        self.assertTrue(self.w.reconfigure_interface("wlan0", pause=2.0))

        self.w.command.assert_called_with("/sbin/wpa_cli -i wlan0 reconfigure", timeout=10.0)
        sleep_mock.assert_called_with(2.0)

    @patch("cleep.libs.commands.wpacli.sleep")
    def test_reconfigure_interface_no_pause(self, sleep_mock):
        self.w.command = Mock(return_value=_res(OK))

        self.assertTrue(self.w.reconfigure_interface("wlan0", pause=0))

        sleep_mock.assert_not_called()

    @patch("cleep.libs.commands.wpacli.sleep")
    def test_reconfigure_interface_failed(self, sleep_mock):
        self.w.command = Mock(return_value=_res([], error=True))
        self.assertFalse(self.w.reconfigure_interface("wlan0"))

        self.w.command = Mock(return_value=_res([], killed=True))
        self.assertFalse(self.w.reconfigure_interface("wlan0"))

        sleep_mock.assert_not_called()

    def test_reconfigure_interface_invalid_params(self):
        with self.assertRaises(MissingParameter):
            self.w.reconfigure_interface(None)
        with self.assertRaises(MissingParameter):
            self.w.reconfigure_interface("")

    def test_get_status(self):
        stdout = [
            "Selected interface 'wlan0'",
            "bssid=b6:39:56:76:d5:58",
            "freq=2472",
            "ssid=MyWifi",
            "id=0",
            "wpa_state=COMPLETED",
            "ip_address=192.168.1.20",
        ]
        self.w.command = Mock(return_value=_res(stdout))

        status = self.w.get_status("wlan0")

        self.assertEqual(
            status,
            {
                "network": "MyWifi",
                "state": Wpacli.STATE_COMPLETED,
                "ipaddress": "192.168.1.20",
            },
        )
        self.w.command.assert_called_with("/sbin/wpa_cli -i wlan0 status", 2.0)

    def test_get_status_unknown_state(self):
        self.w.command = Mock(return_value=_res(["Selected interface 'wlan0'", "wpa_state=FOOBAR"]))

        status = self.w.get_status("wlan0")

        self.assertEqual(
            status, {"network": None, "state": Wpacli.STATE_UNKNOWN, "ipaddress": None}
        )

    def test_get_status_command_failed(self):
        self.w.command = Mock(return_value=_res([], returncode=1))

        status = self.w.get_status("wlan0")

        self.assertEqual(
            status, {"network": None, "state": Wpacli.STATE_UNKNOWN, "ipaddress": None}
        )

    # --------------------------------------------------------------- __command

    def test_command_killed(self):
        self.w.command = Mock(return_value=_res(OK, killed=True))

        self.assertFalse(self.w.reconfigure_interface("wlan0"))

    def test_command_other_result(self):
        # add_network returns id without OK/FAIL => other result path
        self._mock_commands(
            {
                "list_networks": _res(LIST_NETWORKS_STATUS),
                "add_network": _res(["Selected interface 'wlan0'", "7"]),
            }
        )

        self.assertTrue(self.w.add_network("NewWifi", "wpa2", "secret"))
        self.assertIn("/sbin/wpa_cli set_network 7 ssid '\"NewWifi\"'", self._commands_called())


if __name__ == "__main__":
    unittest.main()
