#!/usr/bin/env python
# -*- coding: utf-8 -*-

import json
import logging
import os
import shutil
import stat
import tempfile
import time
import unittest
from collections import OrderedDict
from unittest.mock import ANY, Mock, mock_open, patch

from boddle import boddle
from bottle import HTTPError, HTTPResponse

import cleep.rpcserver as rpcserver
from cleep.common import MessageRequest, MessageResponse
from cleep.exception import NoMessageAvailable
from cleep.libs.drivers.driver import Driver
from cleep.libs.tests.common import get_log_level
from cleep.libs.tests.lib import TestLib

LOG_LEVEL = get_log_level()


class DummyDriver(Driver):
    def __init__(self, processing=False, is_installed=False, is_installed_exception=False):
        self.__processing = processing
        self.__is_installed = is_installed
        self.__is_installed_exception = is_installed_exception

    def processing(self):
        return self.__processing

    def is_installed(self):
        if self.__is_installed_exception:
            raise Exception("Test exception")
        return self.__is_installed


class RpcServerTests(unittest.TestCase):

    DRIVERS = {"audio": {"driver1": DummyDriver(True, False), "driver2": DummyDriver(False, True)}, "gpio": {}}
    RENDERERS = {"module1": ["profile1"], "module2": ["profile1", "profile2"]}
    EVENTS = {
        "event1": {"modules": ["module1", "module2"], "profiles": ["profile1", "profile2"]},
        "event2": {"modules": [], "profiles": ["profile3"]},
    }
    MODULES = {
        "module1": {"name": "module1", "version": "0.0.0"},
        "module2": {"name": "module2", "version": "0.0.0"},
    }
    MODULES_CONFIGS = {
        "module1": {
            "key1": "vale1",
        },
        "module2": {
            "key2": "value2",
        },
    }
    DEVICES = {
        "module1": {
            "123-456-789": {"name": "device1"},
            "987-645-321": {"name": "device2"},
        },
        "module2": {"456-789-312": {"name": "device3"}},
    }

    def setUp(self):
        TestLib()
        logging.basicConfig(level=LOG_LEVEL, format="%(asctime)s %(name)s:%(lineno)d %(levelname)s : %(message)s")

    def tearDown(self):
        if rpcserver:
            rpcserver.sessions.clear()
            rpcserver.CLEEP_CACHE = None
            rpcserver.apps_ready = False
            rpcserver.cache_enabled = True
            rpcserver.asset_cache_bust = None
            rpcserver._gateway_handler = None
            rpcserver.local_socket_server = None

    def _init_context(
        self,
        push_return_value=None,
        push_side_effect=None,
        no_bus=False,
        is_subscribed_return_value=None,
        is_subscribed_side_effect=None,
        pull_return_value=None,
        pull_side_effect=None,
        get_drivers_side_effect=None,
        get_drivers_gpio_exception=False,
        debug_enabled=False,
        host="0.0.0.0",
        port=80,
        ssl_key=None,
        ssl_cert=None,
        exec_configure=True,
        apps_ready=True,
    ):
        self.crash_report = Mock()
        self.cleep_filesystem = Mock()
        self.internal_bus = Mock()
        if push_return_value is not None:
            self.internal_bus.push.return_value = push_return_value
        if push_side_effect is not None:
            self.internal_bus.push.side_effect = push_side_effect
        if pull_return_value is not None:
            self.internal_bus.pull.return_value = pull_return_value
        if pull_side_effect is not None:
            self.internal_bus.pull.side_effect = pull_side_effect
        if is_subscribed_return_value is not None:
            self.internal_bus.is_subscribed.return_value = is_subscribed_return_value
        if is_subscribed_side_effect is not None:
            self.internal_bus.is_subscribed.side_effect = is_subscribed_side_effect
        self.bootstrap = {
            "internal_bus": None if no_bus else self.internal_bus,
            "cleep_filesystem": self.cleep_filesystem,
            "crash_report": self.crash_report,
        }

        self.inventory = Mock()
        self.inventory.get_renderers.return_value = self.RENDERERS
        if get_drivers_side_effect is None:
            self.inventory.get_drivers.return_value = self.DRIVERS
            if get_drivers_gpio_exception:
                self.inventory.get_drivers.return_value["gpio"]["driverfailed"] = DummyDriver(is_installed_exception=True)
        else:
            self.inventory.get_drivers.side_effect = get_drivers_side_effect
        self.inventory.get_used_events.return_value = self.EVENTS
        self.inventory.get_modules.return_value = self.MODULES
        self.inventory.get_devices.return_value = self.DEVICES
        self.inventory.get_modules_configs.return_value = self.MODULES_CONFIGS

        rpc_config = {
            "host": host,
            "port": port,
            "ssl": True if ssl_key and ssl_cert else False,
            "ssl_key": ssl_key,
            "ssl_cert": ssl_cert,
        }

        if exec_configure:
            rpcserver.configure(rpc_config, self.bootstrap, self.inventory, debug_enabled)
            rpcserver.set_apps_ready(apps_ready)

    @patch("cleep.rpcserver.CleepConf")
    def test_load_auth_with_no_accounts_and_enabled(self, cleep_conf_mock):
        cleep_conf_mock.return_value.is_auth_enabled.return_value = True
        cleep_conf_mock.return_value.get_auth_accounts.return_value = {}
        self._init_context()

        with boddle():
            self.assertFalse(rpcserver.auth_enabled)

    @patch("cleep.rpcserver.CleepConf")
    def test_load_auth_with_accounts_and_disabled(self, cleep_conf_mock):
        cleep_conf_mock.return_value.is_auth_enabled.return_value = False
        cleep_conf_mock.return_value.get_auth_accounts.return_value = {
            "test": "9f86d081884c7d659a2feaa0c55ad015a3bf4f1b2b0b822cd15d6c15b0f00a08"
        }
        self._init_context()

        with boddle():
            self.assertFalse(rpcserver.auth_enabled)

    @patch("cleep.rpcserver.CleepConf")
    def test_load_auth_with_accounts_and_enabled(self, cleep_conf_mock):
        cleep_conf_mock.return_value.is_auth_enabled.return_value = True
        cleep_conf_mock.return_value.get_auth_accounts.return_value = {
            "test": "$5$rounds=535000$VeU5e79jNXnS3b4z$atnocFYx/vEmrv2KAiFvofeHLPu3ztVF0uI5SLUMuo2"
        }
        self._init_context()

        with boddle():
            self.assertTrue(rpcserver.auth_enabled)
            self.assertEqual(len(rpcserver.auth_accounts), 1)
            self.assertTrue("test" in rpcserver.auth_accounts)

    @patch("cleep.rpcserver.CleepConf")
    @patch("cleep.rpcserver.logging")
    def test_load_auth_failed(self, logging_mock, cleep_conf_mock):
        cleep_conf_mock.return_value.is_auth_enabled.side_effect = Exception("Test exception")
        logger_mock = Mock()
        logging_mock.getLogger = Mock(return_value=logger_mock)
        self._init_context()

        with boddle():
            # self.assertTrue(self.crash_report.report_exception.called)
            rpcserver.logger.exception.assert_called_with("Unable to load auth file. Auth disabled:")

    @patch("cleep.rpcserver.CleepConf")
    def test_check_auth(self, cleep_conf_mock):
        cleep_conf_mock.return_value.is_auth_enabled.return_value = True
        cleep_conf_mock.return_value.get_auth_accounts.return_value = {
            "test": "$5$rounds=535000$VeU5e79jNXnS3b4z$atnocFYx/vEmrv2KAiFvofeHLPu3ztVF0uI5SLUMuo2"
        }
        self._init_context()

        with boddle():
            self.assertEqual(len(rpcserver.sessions.keys()), 0)
            self.assertTrue(rpcserver.check_auth("test", "test"))
            self.assertEqual(len(rpcserver.sessions.keys()), 1)
            logging.debug("Sessions: %s" % type(rpcserver.sessions.keys()))
            session_key = list(rpcserver.sessions.keys())[0]
            old_time = rpcserver.sessions[session_key]

            # check it uses sessions
            time.sleep(1.0)
            self.assertTrue(rpcserver.check_auth("test", "test"))
            new_time = rpcserver.sessions[session_key]
            self.assertNotEqual(new_time, old_time)

    @patch("cleep.rpcserver.CleepConf")
    def test_check_auth_bad_password(self, cleep_conf_mock):
        cleep_conf_mock.return_value.is_auth_enabled.return_value = True
        cleep_conf_mock.return_value.get_auth_accounts.return_value = {
            "test": "$5$rounds=535000$tLWAIhyEYBj9JX8D$QqkTEqm9dpfz2.Fnu.C1QryHkav6lYu56/PbTb7sD3/"
        }
        self._init_context()

        with boddle():
            self.assertFalse(rpcserver.check_auth("test", "test"))

    @patch("cleep.rpcserver.CleepConf")
    def test_check_auth_invalid_password(self, cleep_conf_mock):
        cleep_conf_mock.return_value.is_auth_enabled.return_value = True
        cleep_conf_mock.return_value.get_auth_accounts.return_value = {"test": "Hkav6lYu56/PbTb7sD3/"}
        self._init_context()

        with boddle():
            self.assertFalse(rpcserver.check_auth("test", "test"))

    @patch("cleep.rpcserver.CleepConf")
    def test_check_auth_invalid_user(self, cleep_conf_mock):
        cleep_conf_mock.return_value.is_auth_enabled.return_value = True
        cleep_conf_mock.return_value.get_auth_accounts.return_value = {
            "test": "$5$rounds=535000$tLWAIhyEYBj9JX8D$QqkTEqm9dpfz2.Fnu.C1QryHkav6lYu56/PbTb7sD3/"
        }
        self._init_context()

        with boddle():
            self.assertFalse(rpcserver.check_auth("dummy", "test"))

    def test_start(self):
        self._init_context(apps_ready=False)

        with patch("cleep.rpcserver.server") as mock_server, patch("cleep.rpcserver._start_local_socket"):
            rpcserver.start()

            self.assertTrue(rpcserver.is_apps_ready())
            mock_server.start.assert_called()
            self.assertTrue(mock_server.serve_forever.called)
            mock_server.close.assert_called()
            mock_server.stop.assert_called()

    def test_start_listening_without_apps_ready(self):
        self._init_context(apps_ready=False)

        with patch("cleep.rpcserver.server") as mock_server, patch("cleep.rpcserver._start_local_socket") as mock_local:
            rpcserver.start_listening()

            self.assertFalse(rpcserver.is_apps_ready())
            mock_local.assert_called()
            mock_server.start.assert_called()
            mock_server.serve_forever.assert_not_called()

    def test_start_listening_not_configured(self):
        self._init_context(exec_configure=False)
        rpcserver.server = None

        with self.assertRaises(RuntimeError):
            rpcserver.start_listening()

    def test_set_apps_ready(self):
        self._init_context(apps_ready=False)
        self.assertFalse(rpcserver.is_apps_ready())
        rpcserver.set_apps_ready(True)
        self.assertTrue(rpcserver.is_apps_ready())
        rpcserver.set_apps_ready(False)
        self.assertFalse(rpcserver.is_apps_ready())

    def test_start_already_started(self):
        self._init_context()

        with patch("cleep.rpcserver.server") as mock_server, patch("cleep.rpcserver._start_local_socket"):
            mock_server.serve_forever.side_effect = OSError()
            with patch("cleep.rpcserver.logger.fatal") as mock_logger_fatal:
                rpcserver.start()

                mock_logger_fatal.assert_called_with("Cleep instance is already running")
                mock_server.close.assert_called()
                mock_server.stop.assert_called()
                self.crash_report.report_exception.assert_not_called()

    def test_start_ctrl_c(self):
        self._init_context()

        with patch("cleep.rpcserver.server") as mock_server, patch("cleep.rpcserver._start_local_socket"):
            mock_server.serve_forever.side_effect = KeyboardInterrupt()
            rpcserver.start()

            mock_server.close.assert_called()
            mock_server.stop.assert_called()
            self.crash_report.report_exception.assert_not_called()

    def test_start_exception(self):
        self._init_context()

        with patch("cleep.rpcserver.server") as mock_server, patch("cleep.rpcserver._start_local_socket"):
            mock_server.serve_forever.side_effect = Exception("Test error")
            with patch("cleep.rpcserver.logger.exception") as mock_logger_exception:
                rpcserver.start()

                mock_logger_exception.assert_called()
                mock_server.close.assert_called()
                mock_server.stop.assert_called()
                self.crash_report.report_exception.assert_called()

    def test_set_cache_control(self):
        self._init_context()

        with boddle():
            rpcserver.set_cache_control(True)
            self.assertTrue(rpcserver.cache_enabled)
            self.assertIsNone(rpcserver.asset_cache_bust)

            rpcserver.set_cache_control(False)
            self.assertFalse(rpcserver.cache_enabled)
            self.assertIsNotNone(rpcserver.asset_cache_bust)

            previous_bust = rpcserver.asset_cache_bust
            with patch("cleep.rpcserver.time.time", return_value=time.time() + 1):
                rpcserver.bump_asset_cache()
            self.assertFalse(rpcserver.cache_enabled)
            self.assertNotEqual(rpcserver.asset_cache_bust, previous_bust)

            rpcserver.set_cache_control(True)
            self.assertTrue(rpcserver.cache_enabled)
            self.assertIsNone(rpcserver.asset_cache_bust)

    def test_set_debug(self):
        self._init_context()

        with boddle():
            rpcserver.set_debug(True)
            self.assertEqual(rpcserver.debug_enabled, True)
            self.assertEqual(rpcserver.logger.getEffectiveLevel(), logging.DEBUG)
            self.assertTrue(rpcserver.is_debug_enabled())

            rpcserver.set_debug(False)
            self.assertEqual(rpcserver.debug_enabled, False)
            self.assertEqual(rpcserver.logger.getEffectiveLevel(), logging.getLogger().getEffectiveLevel())
            self.assertFalse(rpcserver.is_debug_enabled())

    @patch("cleep.rpcserver.pywsgi.WSGIServer")
    def test_configure(self, mock_wsgi):
        self._init_context(exec_configure=False)
        rpc_config = {
            "host": "1.2.3.4",
            "port": 123,
        }

        rpcserver.configure(rpc_config, self.bootstrap, self.inventory, False)

        mock_wsgi.assert_called_with(("1.2.3.4", 123), ANY, error_log=ANY, log=ANY, spawn=ANY)

    @patch("cleep.rpcserver.pywsgi.WSGIServer")
    def test_configure_with_default_config(self, mock_wsgi):
        self._init_context(exec_configure=False)

        rpcserver.configure({}, self.bootstrap, self.inventory, False)

        mock_wsgi.assert_called_with(("0.0.0.0", 80), ANY, error_log=ANY, log=ANY, spawn=ANY)

    @patch("cleep.rpcserver.pywsgi.WSGIServer")
    def test_configure_with_valid_ssl(self, mock_wsgi):
        self._init_context(exec_configure=False)
        rpc_config = {
            "host": "1.2.3.4",
            "port": 123,
            "ssl": True,
            "ssl_key": "mykey",
            "ssl_cert": "mycert",
        }

        rpcserver.configure(rpc_config, self.bootstrap, self.inventory, False)

        mock_wsgi.assert_called_with(
            ("1.2.3.4", 123),
            ANY,
            error_log=ANY,
            log=ANY,
            spawn=ANY,
            keyfile="mykey",
            certfile="mycert",
            do_handshake_on_connect=False,
        )

    @patch("cleep.rpcserver.pywsgi.WSGIServer")
    def test_configure_with_invalid_ssl(self, mock_wsgi):
        self._init_context(exec_configure=False)
        rpc_config = {
            "host": "1.2.3.4",
            "port": 123,
            "ssl": False,
            "ssl_key": "mykey",
            "ssl_cert": "mycert",
        }

        rpcserver.configure(rpc_config, self.bootstrap, self.inventory, False)

        mock_wsgi.assert_called_with(("1.2.3.4", 123), ANY, error_log=ANY, log=ANY, spawn=ANY)

    @patch("cleep.rpcserver.logging")
    def test_configure_debug_enabled(self, logging_mock):
        logger_mock = Mock()
        logging_mock.getLogger.return_value = logger_mock
        self._init_context(debug_enabled=True)

        with boddle():
            self.assertEqual(rpcserver.debug_enabled, True)
            self.assertTrue(rpcserver.is_debug_enabled())
            logger_mock.setLevel.assert_called()

    def test_configure_debug_disabled(self):
        self._init_context(debug_enabled=False)

        with boddle():
            self.assertEqual(rpcserver.debug_enabled, False)
            self.assertEqual(rpcserver.logger.getEffectiveLevel(), logging.getLogger().getEffectiveLevel())
            self.assertFalse(rpcserver.is_debug_enabled())

    def test_send_command(self):
        self._init_context()

        with boddle():
            # with timeout
            r = rpcserver.send_command(command="cmd", to="module", params={}, timeout=3.0)
            self.internal_bus.push.assert_called_once()
            args = self.internal_bus.push.call_args
            logging.debug("Args: %s" % str(args))
            self.assertTrue(isinstance(args[0][0], MessageRequest))
            self.assertEqual(len(args[0]), 2)
            self.assertEqual(args[0][1], 3.0)

            # without timeout
            self.internal_bus.push.reset_mock()
            r = rpcserver.send_command(command="cmd", to="module", params={})
            self.internal_bus.push.assert_called_once()
            args = self.internal_bus.push.call_args
            logging.debug("Args: %s" % str(args))
            self.assertTrue(isinstance(args[0][0], MessageRequest))
            self.assertEqual(len(args[0]), 1)

    def test_get_events(self):
        self._init_context()

        with boddle():
            e = rpcserver.get_events()
            logging.debug("Events: %s" % e)
            self.assertEqual(e, {"error": False, "message": "", "data": self.EVENTS})

    def test_get_commands(self):
        self._init_context()
        rpcserver.configure({}, self.bootstrap, self.inventory, False)
        commands = {"module1": ["command1"], "module2": ["command2", "command3"]}
        self.inventory.get_module_commands.return_value = commands

        with boddle():
            c = rpcserver.get_commands()
            logging.debug("Commands: %s", c)
            self.assertEqual(
                c,
                {
                    "error": False,
                    "message": "",
                    "data": commands,
                },
            )

    def test_check_app_documentation_with_valid_doc(self):
        self._init_context()
        rpcserver.configure({}, self.bootstrap, self.inventory, False)
        self.inventory.check_module_documentation.return_value = {"command": {"valid": True}}

        with boddle():
            resp = rpcserver.check_app_documentation("app")
            logging.debug("Resp: %s", resp)
            self.assertDictEqual(resp, {"error": False, "message": "", "data": {"command": {"valid": True}}})

    def test_check_app_documentation_with_exception(self):
        self._init_context()
        rpcserver.configure({}, self.bootstrap, self.inventory, False)
        self.inventory.check_module_documentation.side_effect = Exception("Error")

        with boddle():
            resp = rpcserver.check_app_documentation("app")
            logging.debug("Resp: %s", resp)

            self.assertDictEqual(resp, {"error": True, "message": "Error", "data": None})

    def test_check_app_documentation_with_invalid_doc(self):
        self._init_context()
        rpcserver.configure({}, self.bootstrap, self.inventory, False)
        self.inventory.check_module_documentation.return_value = {"command": {"valid": False}}

        with boddle():
            resp = rpcserver.check_app_documentation("app")
            logging.debug("Resp: %s", resp)
            self.assertDictEqual(
                resp, {"error": True, "message": "Invalid application documentation", "data": {"command": {"valid": False}}}
            )

    def test_get_app_documentation(self):
        self._init_context()
        rpcserver.configure({}, self.bootstrap, self.inventory, False)
        self.inventory.get_module_documentation.return_value = "documentation"

        with boddle():
            resp = rpcserver.get_app_documentation("app")
            logging.debug("Resp: %s", resp)
            self.assertDictEqual(resp, {"error": False, "message": "", "data": "documentation"})

    def test_get_app_documentation_with_exception(self):
        self._init_context()
        rpcserver.configure({}, self.bootstrap, self.inventory, False)
        self.inventory.get_module_documentation.side_effect = Exception("Error")

        with boddle():
            resp = rpcserver.get_app_documentation("app")
            logging.debug("Resp: %s", resp)
            self.assertDictEqual(resp, {"error": True, "message": "Error", "data": None})

    def test_modules(self):
        self._init_context()

        with boddle():
            m = rpcserver.get_modules()
            logging.debug("Modules: %s" % m)
            self.assertEqual(m, {"error": False, "message": "", "data": self.MODULES})
            self.assertTrue(self.inventory.get_modules.called)

    def test_devices(self):
        self._init_context()

        with boddle(method="POST"):
            resp = rpcserver.get_devices()
            self.assertEqual(resp, {"error": False, "message": "", "data": self.DEVICES})

    def test_renderers(self):
        self._init_context()

        with boddle(method="POST"):
            r = rpcserver.get_renderers()
            self.assertEqual(r, {"error": False, "message": "", "data": self.RENDERERS})

    def test_drivers(self):
        self._init_context()
        a1 = OrderedDict(
            {
                "drivertype": "audio",
                "processing": True,
                "drivername": "driver1",
                "installed": False,
            }
        )
        a2 = OrderedDict(
            {
                "drivertype": "audio",
                "processing": False,
                "drivername": "driver2",
                "installed": True,
            }
        )
        with boddle(method="POST"):
            resp = rpcserver.get_drivers()
            logging.debug("Resp: %s" % resp)
            self.assertEqual(len(resp["data"]), 2)
            self.assertTrue(resp["data"][0] in [a1, a2])
            self.assertTrue(resp["data"][1] in [a1, a2])

    def test_drivers_one_driver_exception(self):
        self._init_context(get_drivers_gpio_exception=True)

        with boddle(method="POST"):
            resp = rpcserver.get_drivers()
            logging.debug("Resp: %s" % resp)
            self.assertEqual(len(resp["data"]), 2)

    @patch("cleep.rpcserver.CleepConf")
    def test_reload_auth(self, cleep_conf_mock):
        is_auth_enabled_mock = Mock(return_value=True)
        cleep_conf_mock.return_value.is_auth_enabled = is_auth_enabled_mock
        cleep_conf_mock.return_value.get_auth_accounts.return_value = {
            "test": "$5$rounds=535000$tLWAIhyEYBj9JX8D$QqkTEqm9dpfz2.Fnu.C1QryHkav6lYu56/PbTb7sD3/"
        }
        self._init_context(get_drivers_gpio_exception=True)

        # Bypass auth decorator gate so reload body runs (configure already loaded once)
        rpcserver.auth_enabled = False
        with boddle():
            rpcserver.reload_auth()

        self.assertEqual(is_auth_enabled_mock.call_count, 2)

    @patch("cleep.rpcserver.bottle")
    def test_upload(self, mock_bottle):
        mock_bottle.request = Mock()
        mock_bottle.request.forms = {
            "command": "upload_command",
            "to": "dummymodule",
            "params": None,
        }
        mock_fileupload = Mock(filename="myfilename")
        mock_bottle.request.files = {
            "file": mock_fileupload,
        }
        original_sendcommand = rpcserver.send_command
        rpcserver.send_command = Mock()
        self._init_context()

        try:
            resp = rpcserver.exec_upload()

            saved_path = mock_fileupload.save.call_args[0][0]
            self.assertTrue(saved_path.startswith("/tmp/"))
            self.assertTrue(saved_path.endswith("_myfilename"))
            rpcserver.send_command.assert_called_with("upload_command", "dummymodule", {"filepath": saved_path}, 10.0)
        finally:
            rpcserver.send_command = original_sendcommand

    @patch("cleep.rpcserver.bottle")
    def test_upload_with_params(self, mock_bottle):
        mock_bottle.request = Mock()
        mock_bottle.request.forms = {
            "command": "upload_command",
            "to": "dummymodule",
            "params": {"key": "value"},
        }
        mock_fileupload = Mock(filename="myfilename")
        mock_bottle.request.files = {
            "file": mock_fileupload,
        }
        original_sendcommand = rpcserver.send_command
        rpcserver.send_command = Mock()
        self._init_context()

        try:
            resp = rpcserver.exec_upload()

            saved_path = mock_fileupload.save.call_args[0][0]
            self.assertTrue(saved_path.startswith("/tmp/"))
            self.assertTrue(saved_path.endswith("_myfilename"))
            rpcserver.send_command.assert_called_with(
                "upload_command",
                "dummymodule",
                {"filepath": saved_path, "key": "value"},
                10.0,
            )
        finally:
            rpcserver.send_command = original_sendcommand

    def test_upload_missing_params(self):
        self._init_context()

        with boddle():
            r = rpcserver.exec_upload()
            logging.debug("Response: %s" % r)
            self.assertEqual(r, {"message": "Missing parameters", "data": None, "error": True})

    @patch("cleep.rpcserver.bottle")
    @patch("cleep.rpcserver.os.path.exists")
    @patch("cleep.rpcserver.os.remove")
    def test_upload_file_already_exists(self, mock_osremove, mock_ospathexists, mock_bottle):
        mock_ospathexists.return_value = True
        mock_bottle.request = Mock()
        mock_bottle.request.forms = {
            "command": "upload_command",
            "to": "dummymodule",
            "params": None,
        }
        mock_fileupload = Mock(filename="myfilename")
        mock_fileupload.save.side_effect = Exception("Test exception")
        mock_bottle.request.files = {
            "file": mock_fileupload,
        }
        original_sendcommand = rpcserver.send_command
        rpcserver.send_command = Mock()
        self._init_context()

        try:
            resp = rpcserver.exec_upload()

            removed_path = mock_osremove.call_args[0][0]
            self.assertTrue(removed_path.startswith("/tmp/"))
            self.assertTrue(removed_path.endswith("_myfilename"))
        finally:
            rpcserver.send_command = original_sendcommand

    @patch("cleep.rpcserver.bottle")
    @patch("cleep.rpcserver.os.remove")
    def test_upload_missing_parameters(self, mock_osremove, mock_bottle):
        mock_bottle.request = Mock()
        mock_bottle.request.forms = {
            "to": "dummymodule",
            "params": None,
        }
        original_sendcommand = rpcserver.send_command
        rpcserver.send_command = Mock()
        self._init_context()

        try:
            resp = rpcserver.exec_upload()

            self.assertEqual(resp["error"], True)
            self.assertEqual(resp["message"], "Missing parameters")
            mock_osremove.assert_not_called()
        finally:
            rpcserver.send_command = original_sendcommand

    @patch("cleep.rpcserver.bottle")
    @patch("cleep.rpcserver.os.path.exists")
    @patch("cleep.rpcserver.os.remove")
    def test_upload_exception_with_file_deletion(self, mock_osremove, mock_ospathexists, mock_bottle):
        mock_ospathexists.return_value = True
        mock_bottle.request = Mock()
        mock_bottle.request.forms = {
            "command": "upload_command",
            "to": "dummymodule",
            "params": None,
        }
        mock_fileupload = Mock(filename="myfilename")
        mock_fileupload.save.side_effect = Exception("Test exception")
        mock_bottle.request.files = {
            "file": mock_fileupload,
        }
        original_sendcommand = rpcserver.send_command
        rpcserver.send_command = Mock()
        self._init_context()

        try:
            resp = rpcserver.exec_upload()
            logging.debug("Resp: %s", resp)

            self.assertEqual(resp["error"], True)
            self.assertEqual(resp["message"], "Test exception")
            removed_path = mock_osremove.call_args[0][0]
            self.assertTrue(removed_path.startswith("/tmp/"))
            self.assertTrue(removed_path.endswith("_myfilename"))
        finally:
            rpcserver.send_command = original_sendcommand

    def test_download_wo_params(self):
        message = MessageResponse(error=False, data={"filepath": "/tmp/123456789", "filename": "dummy.test"}, message=None)
        self._init_context(push_return_value=message)

        with boddle(query={"command": "cmd", "to": "dummy"}):
            resp = rpcserver.exec_download()
            logging.debug("Response: %s" % resp)
            args = self.internal_bus.push.call_args
            self.assertTrue(isinstance(args[0][0], MessageRequest))
            logging.debug("MessageRequest: %s" % args[0][0].to_dict())
            self.assertEqual(
                args[0][0].to_dict(), {"broadcast": False, "params": {}, "command": "cmd", "sender": "rpcserver", "to": "dummy"}
            )

    def test_download_w_params(self):
        message = MessageResponse(error=False, data={"filepath": "/tmp/123456789", "filename": "dummy.test"}, message=None)
        self._init_context(push_return_value=message)

        with boddle(query={"command": "cmd", "to": "dummy", "params": {"dummy": "value"}}):
            resp = rpcserver.exec_download()
            logging.debug("Response: %s" % resp)
            args = self.internal_bus.push.call_args
            self.assertTrue(isinstance(args[0][0], MessageRequest))
            logging.debug("MessageRequest: %s" % args[0][0].to_dict())
            self.assertEqual(
                args[0][0].to_dict(),
                {
                    "broadcast": False,
                    "params": {"params": "{'dummy': 'value'}"},
                    "command": "cmd",
                    "sender": "rpcserver",
                    "to": "dummy",
                },
            )

    def test_download_failed(self):
        self._init_context(push_return_value=MessageResponse(error=True, data=None, message="Command failed"))

        with boddle(query={"command": "cmd", "to": "dummy", "params": {"dummy": "value"}}):
            resp = rpcserver.exec_download()
            logging.debug("Response: %s" % resp)
            self.assertEqual(resp, {"message": "Command failed", "data": None, "error": True})

    def test_download_exception(self):
        self._init_context(push_side_effect=Exception("Test exception"))

        with boddle(query={"command": "cmd", "to": "dummy"}):
            resp = rpcserver.exec_download()
            logging.debug("Response: %s" % resp)
            self.assertEqual(resp, {"message": "Test exception", "data": None, "error": True})

    def test_command_get(self):
        return_value = MessageResponse(error=False, data={"key": "value"}, message=None)
        self._init_context(push_return_value=return_value)

        with boddle(method="GET", query={"command": "cmd", "to": "dummy", "params": json.dumps({"p1": "v1"}), "timeout": 3.0}):
            resp = rpcserver.exec_command()
            logging.debug("Response: %s" % resp)
            self.assertEqual(resp, return_value.to_dict())
            args = self.internal_bus.push.call_args
            logging.debug(args[0][0])
            self.assertEqual(args[0][0].params, {"p1": "v1"})
            self.assertEqual(args[0][0].sender, "rpcserver")

    def test_command_get_params_in_query(self):
        return_value = MessageResponse(error=False, data={"key": "value"}, message=None)
        self._init_context(push_return_value=return_value)

        with boddle(method="GET", query={"command": "cmd", "to": "dummy", "p1": "v1"}):
            resp = rpcserver.exec_command()
            logging.debug("Response: %s" % resp)
            self.assertEqual(resp, return_value.to_dict())
            args = self.internal_bus.push.call_args
            logging.debug(args[0][0])
            self.assertEqual(args[0][0].params, {"p1": "v1"})

    def test_command_get_failed(self):
        return_value = MessageResponse(error=True, data=None, message="Command failed")
        self._init_context(push_return_value=return_value)

        with boddle(method="GET", query={"command": "cmd", "to": "dummy", "params": {"p1": "v1"}}):
            resp = rpcserver.exec_command()
            logging.debug("Response: %s" % resp)
            self.assertEqual(resp, return_value.to_dict())

    def test_command_get_exception(self):
        self._init_context(push_side_effect=Exception("Test exception"))

        with boddle(method="GET", query={"command": "cmd", "to": "dummy", "params": {"p1": "v1"}}):
            resp = rpcserver.exec_command()
            logging.debug("Response: %s" % resp)
            self.assertEqual(resp, {"message": "Test exception", "data": None, "error": True})

    def test_command_post(self):
        return_value = MessageResponse(error=False, data={"key": "value"}, message=None)
        self._init_context(push_return_value=return_value)

        with boddle(method="POST", json={"command": "cmd", "to": "dummy", "params": {"p1": "v1"}, "timeout": 3.0}):
            resp = rpcserver.exec_command()
            logging.debug("Response: %s" % resp)
            self.assertEqual(resp, return_value.to_dict())
            args = self.internal_bus.push.call_args
            logging.debug(args[0][0])
            self.assertEqual(args[0][0].params, {"p1": "v1"})
            self.assertEqual(args[0][0].sender, "rpcserver")

    def test_command_post_no_params(self):
        return_value = MessageResponse(error=False, data={"key": "value"}, message=None)
        self._init_context(push_return_value=return_value)

        with boddle(method="POST", json={"command": "cmd", "to": "dummy"}):
            resp = rpcserver.exec_command()
            logging.debug("Response: %s" % resp)
            self.assertEqual(resp, return_value.to_dict())
            args = self.internal_bus.push.call_args
            logging.debug(args[0][0])
            self.assertEqual(args[0][0].sender, "rpcserver")

    def test_command_post_not_json(self):
        return_value = MessageResponse(error=False, data={"key": "value"}, message=None)
        self._init_context(push_return_value=return_value)

        with boddle(method="POST", query={"command": "cmd", "to": "dummy", "params": {"p1": "v1"}}):
            resp = rpcserver.exec_command()
            logging.debug("Response: %s" % resp)
            self.assertEqual(resp, {"message": "Invalid payload, json required.", "data": None, "error": True})

    def test_command_post_failed(self):
        return_value = MessageResponse(error=True, data=None, message="Command failed")
        self._init_context(push_return_value=return_value)

        with boddle(method="POST", json={"command": "cmd", "to": "dummy", "params": {"p1": "v1"}}):
            resp = rpcserver.exec_command()
            logging.debug("Response: %s" % resp)
            self.assertEqual(resp, return_value.to_dict())

    def test_command_post_exception(self):
        self._init_context(push_side_effect=Exception("Test exception"))

        with boddle(method="POST", json={"command": "cmd", "to": "dummy", "params": {"p1": "v1"}}):
            resp = rpcserver.exec_command()
            logging.debug("Response: %s" % resp)
            self.assertEqual(resp, {"message": "Test exception", "data": None, "error": True})

    def test_config(self):
        self._init_context()

        with boddle():
            resp = rpcserver.get_config()
            logging.debug("Resp: %s" % resp)
            config = resp["data"]
            self.assertTrue("modules" in config)
            for module_name, module in config["modules"].items():
                self.assertTrue("config" in module)
            self.assertTrue("events" in config)
            self.assertTrue("renderers" in config)
            self.assertTrue("devices" in config)
            self.assertTrue("drivers" in config)
            self.assertIsNotNone(config["modules"])
            self.assertIsNotNone(config["events"])
            self.assertIsNotNone(config["renderers"])
            self.assertIsNotNone(config["devices"])
            self.assertIsNotNone(config["drivers"])

            self.assertEqual(self.inventory.get_modules.call_count, 1)

    @patch("json.dumps")
    def test_config_exception(self, json_dumps_mock):
        self._init_context()
        # keep original function to restore it after test execution (there is only one rpcserver instance)
        get_devices_from_inventory = rpcserver.get_devices_from_inventory

        try:
            rpcserver.get_devices_from_inventory = Mock(side_effect=Exception("Test exception"))

            with boddle():
                resp = rpcserver.get_config()
                logging.debug("Resp: %s" % resp)
                self.assertIsNone(resp["data"])
        finally:
            rpcserver.get_devices_from_inventory = get_devices_from_inventory

    def test_config_use_cache(self):
        self._init_context()

        with boddle():
            rpcserver.get_config()
            rpcserver.get_config()
            self.assertEqual(self.inventory.get_modules.call_count, 1)

    def test_get_remote_access_urls(self):
        self._init_context()

        with boddle():
            rpcserver.get_remote_access_urls()
            self.assertTrue(self.inventory.get_remote_access_urls.called)

    def test_registerpoll(self):
        self._init_context()

        with boddle():
            resp = json.loads(rpcserver.registerpoll())
            logging.debug("Resp: %s" % resp)
            self.assertTrue("pollKey" in resp)
            self.assertIsNotNone(resp["pollKey"])
            self.internal_bus.add_subscription.assert_called_once()

    def test_poll_no_pollkey(self):
        self._init_context()

        with boddle(json={}):
            resp = rpcserver.poll()
            logging.debug("Resp: %s" % resp)
            self.assertEqual(resp, {"message": "Polling key is missing", "data": None, "error": True})

    def test_poll_no_bus(self):
        self._init_context(no_bus=True)

        with boddle(json={}):
            resp = rpcserver.poll()
            logging.debug("Resp: %s" % resp)
            self.assertEqual(resp, {"message": "Bus not available", "data": None, "error": True})

    def test_poll_not_registered(self):
        self._init_context(is_subscribed_return_value=False)

        with boddle(json={"pollKey": "123-456-789"}):
            resp = rpcserver.poll()
            logging.debug("Resp: %s" % resp)
            self.assertEqual(resp, {"message": "Client not registered", "data": None, "error": True})

    def test_poll(self):
        pull_resp = {"message": "hello world"}
        self._init_context(pull_return_value=pull_resp)

        with boddle(json={"pollKey": "123-456-789"}):
            resp = rpcserver.poll()
            logging.debug("Poll response: %s", resp)
            logging.debug("Resp: %s" % resp)
            self.assertEqual(resp["data"], pull_resp["message"])
            self.assertEqual(resp["message"], "")

    def test_poll_no_message_available(self):
        pull_resp = {"message": "hello world"}
        self._init_context(pull_side_effect=NoMessageAvailable())

        with boddle(json={"pollKey": "123-456-789"}):
            resp = rpcserver.poll()
            logging.debug("Resp: %s" % resp)
            self.assertEqual(resp["data"], None)
            self.assertEqual(resp["message"], "No message available")

    def test_poll_exception(self):
        pull_resp = {"message": "hello world"}
        self._init_context(pull_side_effect=Exception("Test exception"))

        with boddle(json={"pollKey": "123-456-789"}):
            resp = rpcserver.poll()
            logging.debug("Resp: %s" % resp)
            self.assertEqual(resp["data"], None)
            self.assertEqual(resp["message"], "Internal error")

    def test_rpc_wrapper(self):
        self._init_context()

        with boddle(query={"p1": "v1", "p2": "v2"}):
            rpcserver.rpc_wrapper("")
            self.assertTrue(self.inventory.rpc_wrapper.called)

    @patch("cleep.rpcserver.bottle.static_file")
    def test_default(self, static_file_mock):
        self._init_context()
        static_file_mock.return_value = HTTPResponse(body="ok", status=200)

        with boddle():
            d = rpcserver.default("index.html")
            logging.debug("Default: %s" % type(d))
            self.assertTrue(isinstance(d, HTTPResponse))
            logging.debug("%s" % d.status)
            self.assertEqual(d.status, "200 OK")
            static_file_mock.assert_called_with("index.html", rpcserver.HTML_DIR)

    @patch("cleep.rpcserver.bottle.static_file")
    def test_index(self, static_file_mock):
        self._init_context()
        static_file_mock.return_value = HTTPResponse(body="ok", status=200)

        with boddle():
            i = rpcserver.index()
            logging.debug("Index: %s" % type(i))
            self.assertTrue(isinstance(i, HTTPResponse))
            logging.debug("%s" % i.status)
            self.assertEqual(i.status, "200 OK")
            static_file_mock.assert_called_with("index.html", rpcserver.HTML_DIR)

    def test_index_busts_assets_when_cache_disabled(self):
        self._init_context()
        html = (
            "<html><head></head><body>"
            '<script src="js/app.js?cleepversion"></script>'
            '<link rel="stylesheet" href="css/cleep.css?v1.2.3"/>'
            "</body></html>"
        )
        rpcserver.set_cache_control(False)
        bust = rpcserver.asset_cache_bust

        with (
            patch("builtins.open", mock_open(read_data=html)),
            patch("cleep.rpcserver.bottle.static_file") as static_file_mock,
            boddle(),
        ):
            body = rpcserver.index()

        static_file_mock.assert_not_called()
        self.assertIn('window.__CLEEP_ASSET_BUST__="%s"' % bust, body)
        self.assertIn("js/app.js?_=%s" % bust, body)
        self.assertIn("css/cleep.css?_=%s" % bust, body)
        self.assertNotIn("cleepversion", body)

    def test_authenticate(self):
        self._init_context()

        auth_enabled_restore = rpcserver.auth_enabled
        try:
            with boddle():
                rpcserver.auth_enabled = True
                c = rpcserver.get_config()
                logging.debug("Config: %s" % type(c))
                self.assertTrue(isinstance(c, HTTPError))
                logging.debug("%s" % c.status)
                self.assertEqual(c.status, "401 Unauthorized")

        finally:
            rpcserver.auth_enabled = auth_enabled_restore

    def test_authenticate_ignores_x_forwarded_for(self):
        """Spoofed X-Forwarded-For must not bypass auth."""
        self._init_context()
        auth_enabled_restore = rpcserver.auth_enabled
        try:
            rpcserver.auth_enabled = True
            with boddle(headers={"X-Forwarded-For": "127.0.0.1"}):
                rpcserver.bottle.request.environ["REMOTE_ADDR"] = "10.0.0.8"
                resp = rpcserver.get_config()
                self.assertTrue(isinstance(resp, HTTPError))
                self.assertEqual(resp.status, "401 Unauthorized")
        finally:
            rpcserver.auth_enabled = auth_enabled_restore

    def test_authenticate_requires_auth_from_localhost(self):
        self._init_context()
        auth_enabled_restore = rpcserver.auth_enabled
        try:
            rpcserver.auth_enabled = True
            with boddle():
                rpcserver.bottle.request.environ["REMOTE_ADDR"] = "127.0.0.1"
                resp = rpcserver.get_config()
                self.assertTrue(isinstance(resp, HTTPError))
                self.assertEqual(resp.status, "401 Unauthorized")
        finally:
            rpcserver.auth_enabled = auth_enabled_restore

    def test_authenticate_trusts_local_socket(self):
        self._init_context()
        auth_enabled_restore = rpcserver.auth_enabled
        try:
            rpcserver.auth_enabled = True
            with boddle():
                rpcserver.bottle.request.environ["cleep.local_socket"] = True
                rpcserver.bottle.request.environ["REMOTE_ADDR"] = ""
                resp = rpcserver.get_config()
                self.assertFalse(isinstance(resp, HTTPError))
                self.assertFalse(resp["error"])
        finally:
            rpcserver.auth_enabled = auth_enabled_restore

    def test_doc_routes_require_auth(self):
        self._init_context()
        auth_enabled_restore = rpcserver.auth_enabled
        try:
            rpcserver.auth_enabled = True
            with boddle():
                resp = rpcserver.get_app_documentation("app")
                self.assertTrue(isinstance(resp, HTTPError))
                self.assertEqual(resp.status, "401 Unauthorized")
            with boddle():
                resp = rpcserver.check_app_documentation("app")
                self.assertTrue(isinstance(resp, HTTPError))
                self.assertEqual(resp.status, "401 Unauthorized")
        finally:
            rpcserver.auth_enabled = auth_enabled_restore

    def test_local_socket_serves_without_password(self):
        self._init_context()
        auth_enabled_restore = rpcserver.auth_enabled
        socket_path = os.path.join("/tmp", "cleep-rpc-test-%s.sock" % os.getpid())
        path_restore = rpcserver.LOCAL_SOCKET_PATH
        rpcserver.LOCAL_SOCKET_PATH = socket_path
        rpcserver.auth_enabled = True
        self.inventory.get_apps_health.return_value = {}
        self.inventory.get_module_documentation.return_value = "documentation"
        try:
            rpcserver._start_local_socket()
            mode = os.stat(socket_path).st_mode & 0o777
            self.assertEqual(mode, 0o600)

            def _get(path):
                from gevent import socket as gsocket

                client = gsocket.socket(gsocket.AF_UNIX, gsocket.SOCK_STREAM)
                client.connect(socket_path)
                client.sendall(("GET %s HTTP/1.1\r\nHost: localhost\r\nConnection: close\r\n\r\n" % path).encode())
                data = b""
                while True:
                    chunk = client.recv(4096)
                    if not chunk:
                        break
                    data += chunk
                client.close()
                return data

            from gevent import spawn

            health = spawn(_get, "/health")
            health.join(timeout=5)
            self.assertFalse(health.exception)
            self.assertIn(b"200", health.value.split(b"\r\n", 1)[0])

            doc = spawn(_get, "/doc/app")
            doc.join(timeout=5)
            self.assertFalse(doc.exception)
            self.assertIn(b"200", doc.value.split(b"\r\n", 1)[0])
            self.assertIn(b"documentation", doc.value)
        finally:
            rpcserver._stop_local_socket()
            rpcserver.LOCAL_SOCKET_PATH = path_restore
            rpcserver.auth_enabled = auth_enabled_restore

    def test_safe_upload_filename_strips_path(self):
        self._init_context()
        name = rpcserver._safe_upload_filename("../../etc/passwd")
        self.assertFalse(name.startswith("."))
        self.assertNotIn("/", name)
        self.assertNotIn("..", name)
        self.assertTrue(name.endswith("_passwd"))

    def test_invalidate_config_cache(self):
        self._init_context()
        with boddle():
            rpcserver.get_config()
            self.assertIsNotNone(rpcserver.CLEEP_CACHE)
            rpcserver.invalidate_config_cache()
            self.assertIsNone(rpcserver.CLEEP_CACHE)
            rpcserver.get_config()
            self.assertEqual(self.inventory.get_modules.call_count, 2)

    def test_registerpoll_requires_auth_when_enabled(self):
        self._init_context()
        auth_enabled_restore = rpcserver.auth_enabled
        try:
            rpcserver.auth_enabled = True
            with boddle():
                resp = rpcserver.registerpoll()
                self.assertTrue(isinstance(resp, HTTPError))
                self.assertEqual(resp.status, "401 Unauthorized")
        finally:
            rpcserver.auth_enabled = auth_enabled_restore

    def _request(self, path, remote_addr, local_socket=False, method="GET"):
        from io import BytesIO

        environ = {
            "REQUEST_METHOD": method,
            "PATH_INFO": path,
            "QUERY_STRING": "",
            "SERVER_NAME": "localhost",
            "SERVER_PORT": "80",
            "SERVER_PROTOCOL": "HTTP/1.1",
            "wsgi.version": (1, 0),
            "wsgi.url_scheme": "http",
            "wsgi.input": BytesIO(),
            "wsgi.errors": BytesIO(),
            "wsgi.multithread": False,
            "wsgi.multiprocess": False,
            "wsgi.run_once": False,
            "REMOTE_ADDR": remote_addr,
            "CONTENT_LENGTH": "0",
        }
        if local_socket:
            environ["cleep.local_socket"] = True
        captured = {}

        def start_response(status, headers, exc_info=None):
            captured["status"] = status
            captured["headers"] = headers

        body = b"".join(rpcserver.app(environ, start_response))
        return captured["status"], body

    @patch("cleep.rpcserver.netifaces.ifaddresses")
    @patch("cleep.rpcserver.netifaces.interfaces", return_value=["eth0"])
    def test_restrict_allows_loopback(self, interfaces_mock, ifaddresses_mock):
        self._init_context()
        ifaddresses_mock.return_value = {
            rpcserver.netifaces.AF_INET: [{"addr": "192.168.1.10", "mask": "255.255.255.0"}],
        }
        self.inventory.get_apps_health.return_value = {}

        with boddle():
            rpcserver.bottle.request.environ["REMOTE_ADDR"] = "127.0.0.1"
            self.assertIsNone(rpcserver.restrict_to_local_network())
            rpcserver.bottle.request.environ["REMOTE_ADDR"] = "::1"
            self.assertIsNone(rpcserver.restrict_to_local_network())

        status, body = self._request("/health", "127.0.0.1")
        self.assertTrue(status.startswith("200"))
        self.assertIn(b"core_ok", body)

    @patch("cleep.rpcserver.netifaces.ifaddresses")
    @patch("cleep.rpcserver.netifaces.interfaces", return_value=["eth0"])
    def test_restrict_allows_lan_address(self, interfaces_mock, ifaddresses_mock):
        self._init_context()
        ifaddresses_mock.return_value = {
            rpcserver.netifaces.AF_INET: [
                {"addr": "192.168.1.10", "mask": "255.255.255.0"},
                {"addr": "10.1.1.1"},
            ],
            rpcserver.netifaces.AF_INET6: [
                {
                    "addr": "fe80::1%eth0",
                    "mask": "ffff:ffff:ffff:ffff::",
                }
            ],
        }

        self.assertTrue(rpcserver.source_is_on_local_network("192.168.1.50"))
        self.assertTrue(rpcserver.source_is_on_local_network("fe80::abcd"))
        self.assertFalse(rpcserver.source_is_on_local_network("10.1.1.5"))

        with boddle():
            rpcserver.bottle.request.environ["REMOTE_ADDR"] = "192.168.1.50"
            self.assertIsNone(rpcserver.restrict_to_local_network())

    @patch("cleep.rpcserver.netifaces.ifaddresses")
    @patch("cleep.rpcserver.netifaces.interfaces", return_value=["eth0"])
    def test_restrict_rejects_external_address(self, interfaces_mock, ifaddresses_mock):
        self._init_context()
        ifaddresses_mock.return_value = {
            rpcserver.netifaces.AF_INET: [{"addr": "192.168.1.10", "mask": "255.255.255.0"}],
        }
        self.inventory.get_apps_health.return_value = {}

        with boddle():
            rpcserver.bottle.request.environ["REMOTE_ADDR"] = "8.8.8.8"
            with self.assertRaises(HTTPError) as cm:
                rpcserver.restrict_to_local_network()
            self.assertEqual(cm.exception.status, "403 Forbidden")

        status, body = self._request("/health", "8.8.8.8")
        self.assertTrue(status.startswith("403"))
        self.assertNotIn(b"core_ok", body)
        self.assertFalse(self.inventory.get_apps_health.called)

    @patch("cleep.rpcserver.netifaces.ifaddresses")
    @patch("cleep.rpcserver.netifaces.interfaces", return_value=["eth0"])
    def test_restrict_allows_unix_socket(self, interfaces_mock, ifaddresses_mock):
        self._init_context()
        ifaddresses_mock.return_value = {
            rpcserver.netifaces.AF_INET: [{"addr": "192.168.1.10", "mask": "255.255.255.0"}],
        }
        self.inventory.get_apps_health.return_value = {}

        with boddle():
            rpcserver.bottle.request.environ["cleep.local_socket"] = True
            rpcserver.bottle.request.environ["REMOTE_ADDR"] = "8.8.8.8"
            self.assertIsNone(rpcserver.restrict_to_local_network())

        status, body = self._request("/health", "", local_socket=True)
        self.assertTrue(status.startswith("200"))
        self.assertIn(b"core_ok", body)

    @patch("cleep.rpcserver.netifaces.ifaddresses")
    @patch("cleep.rpcserver.netifaces.interfaces", return_value=["eth0"])
    def test_health_while_starting(self, interfaces_mock, ifaddresses_mock):
        self._init_context(apps_ready=False)
        ifaddresses_mock.return_value = {
            rpcserver.netifaces.AF_INET: [{"addr": "192.168.1.10", "mask": "255.255.255.0"}],
        }

        status, body = self._request("/health", "127.0.0.1")
        self.assertTrue(status.startswith("503"))
        data = json.loads(body)
        self.assertTrue(data["starting"])
        self.assertFalse(data["ready"])
        self.assertFalse(self.inventory.get_apps_health.called)

    @patch("cleep.rpcserver.netifaces.ifaddresses")
    @patch("cleep.rpcserver.netifaces.interfaces", return_value=["eth0"])
    def test_api_gated_while_starting(self, interfaces_mock, ifaddresses_mock):
        self._init_context(apps_ready=False)
        ifaddresses_mock.return_value = {
            rpcserver.netifaces.AF_INET: [{"addr": "192.168.1.10", "mask": "255.255.255.0"}],
        }

        status, body = self._request("/modules", "127.0.0.1", method="POST")
        self.assertTrue(status.startswith("503"))
        data = json.loads(body)
        self.assertTrue(data["error"])
        self.assertEqual(data["message"], "Cleep is starting")
        self.assertTrue(data["data"]["starting"])
        self.assertFalse(self.inventory.get_modules.called)

    @patch("cleep.rpcserver.netifaces.ifaddresses")
    @patch("cleep.rpcserver.netifaces.interfaces", return_value=["eth0"])
    def test_static_allowed_while_starting(self, interfaces_mock, ifaddresses_mock):
        self._init_context(apps_ready=False)
        ifaddresses_mock.return_value = {
            rpcserver.netifaces.AF_INET: [{"addr": "192.168.1.10", "mask": "255.255.255.0"}],
        }

        with patch("cleep.rpcserver.bottle.static_file", return_value="index") as static_file_mock:
            status, body = self._request("/", "127.0.0.1")
            self.assertTrue(status.startswith("200"))
            static_file_mock.assert_called()

    def test_request_allowed_while_starting_helpers(self):
        self._init_context(apps_ready=False)
        with boddle(method="GET", path="/health"):
            self.assertTrue(rpcserver._request_allowed_while_starting())
        with boddle(method="GET", path="/js/app.js"):
            self.assertTrue(rpcserver._request_allowed_while_starting())
        with boddle(method="GET", path="/doc/app"):
            self.assertFalse(rpcserver._request_allowed_while_starting())
        with boddle(method="GET", path="/download/x"):
            self.assertFalse(rpcserver._request_allowed_while_starting())
        with boddle(method="GET", path="/firmware/demo/x.zip"):
            self.assertFalse(rpcserver._request_allowed_while_starting())
        with boddle(method="POST", path="/command"):
            self.assertFalse(rpcserver._request_allowed_while_starting())

    @patch("cleep.rpcserver.bottle.static_file")
    @patch("cleep.rpcserver.os.path.isfile")
    @patch("cleep.rpcserver.os.path.realpath")
    def test_get_firmware(self, realpath_mock, isfile_mock, static_file_mock):
        self._init_context()
        root = "/var/opt/cleep/modules/firmwares/demo"
        full = root + "/demo_pico_w_v1.0.0.zip"
        realpath_mock.side_effect = [root, full]
        isfile_mock.return_value = True
        static_file_mock.return_value = "file-body"

        with boddle(method="GET", path="/firmware/demo/demo_pico_w_v1.0.0.zip"):
            resp = rpcserver.get_firmware("demo", "demo_pico_w_v1.0.0.zip")

        self.assertEqual(resp, "file-body")
        static_file_mock.assert_called_once_with(
            filename="demo_pico_w_v1.0.0.zip",
            root=root,
            download=True,
        )

    def test_get_firmware_rejects_bad_app_name(self):
        self._init_context()
        with boddle(method="GET", path="/firmware/BadApp/x.zip"):
            with self.assertRaises(HTTPError):
                rpcserver.get_firmware("BadApp", "x.zip")

    def test_get_firmware_rejects_bad_filename(self):
        self._init_context()
        with boddle(method="GET", path="/firmware/demo/evil.txt"):
            with self.assertRaises(HTTPError):
                rpcserver.get_firmware("demo", "evil.txt")

    @patch("cleep.rpcserver.os.path.isfile")
    @patch("cleep.rpcserver.os.path.realpath")
    def test_get_firmware_missing_file(self, realpath_mock, isfile_mock):
        self._init_context()
        root = "/var/opt/cleep/modules/firmwares/demo"
        full = root + "/missing.zip"
        realpath_mock.side_effect = [root, full]
        isfile_mock.return_value = False

        with boddle(method="GET", path="/firmware/demo/missing.zip"):
            with self.assertRaises(HTTPError):
                rpcserver.get_firmware("demo", "missing.zip")

    @patch("cleep.rpcserver.bottle")
    def test_upload_missing_file_key(self, mock_bottle):
        mock_bottle.request = Mock()
        mock_bottle.request.forms = {"command": "upload_command", "to": "dummymodule"}
        mock_bottle.request.files = {}
        original_sendcommand = rpcserver.send_command
        rpcserver.send_command = Mock()
        self._init_context()

        try:
            resp = rpcserver.exec_upload()

            self.assertTrue(resp["error"])
            self.assertEqual(resp["message"], "Missing upload file")
            rpcserver.send_command.assert_not_called()
        finally:
            rpcserver.send_command = original_sendcommand

    def test_register_and_unregister_gateway_handler(self):
        handler = Mock()
        other = Mock()

        rpcserver.register_gateway_handler(handler)
        self.assertIs(rpcserver._gateway_handler, handler)

        rpcserver.unregister_gateway_handler(other)
        self.assertIs(rpcserver._gateway_handler, handler)

        rpcserver.unregister_gateway_handler(handler)
        self.assertIsNone(rpcserver._gateway_handler)

        rpcserver.register_gateway_handler(handler)
        rpcserver.unregister_gateway_handler()
        self.assertIsNone(rpcserver._gateway_handler)

    def test_prefix_length_variants(self):
        self.assertEqual(rpcserver._prefix_length(24), 24)
        self.assertEqual(rpcserver._prefix_length("16"), 16)
        self.assertEqual(rpcserver._prefix_length("ffff::/64"), 64)
        self.assertEqual(rpcserver._prefix_length("255.255.255.0"), 24)
        self.assertEqual(rpcserver._prefix_length("255.255.255.0/xyz"), 24)
        self.assertEqual(rpcserver._prefix_length("ffff:ffff:ffff:ffff::"), 64)
        self.assertEqual(rpcserver._prefix_length("ffff:ffff:ffff:ffff::%eth0"), 64)

    def test_prefix_length_invalid(self):
        self.assertIsNone(rpcserver._prefix_length("garbage"))
        self.assertIsNone(rpcserver._prefix_length("abc/xyz"))
        self.assertIsNone(rpcserver._prefix_length("zzzz::gg"))

    def test_prefix_length_bits_zero(self):
        self.assertEqual(rpcserver._prefix_length("0.0.0.0"), 0)
        self.assertEqual(rpcserver._prefix_length("::"), 0)

    def test_network_from_address(self):
        network = rpcserver._network_from_address({"addr": "192.168.1.10", "netmask": "255.255.255.0"})
        self.assertEqual(str(network), "192.168.1.0/24")
        network = rpcserver._network_from_address({"addr": "fe80::1%eth0", "mask": "ffff:ffff:ffff:ffff::"})
        self.assertEqual(str(network), "fe80::/64")

    def test_network_from_address_errors(self):
        self.assertIsNone(rpcserver._network_from_address({}))
        self.assertIsNone(rpcserver._network_from_address({"addr": "192.168.1.10"}))
        self.assertIsNone(rpcserver._network_from_address({"mask": "255.255.255.0"}))
        # invalid mask
        self.assertIsNone(rpcserver._network_from_address({"addr": "192.168.1.10", "mask": "garbage"}))
        # invalid address (ValueError building the interface)
        self.assertIsNone(rpcserver._network_from_address({"addr": "not-an-ip", "mask": "24"}))
        self.assertIsNone(rpcserver._network_from_address({"addr": "fe80::zz", "mask": "64"}))
        # prefix out of range
        self.assertIsNone(rpcserver._network_from_address({"addr": "192.168.1.10", "mask": "99"}))

    @patch("cleep.rpcserver.netifaces.interfaces")
    def test_interface_networks_interfaces_exception(self, interfaces_mock):
        self._init_context()
        interfaces_mock.side_effect = Exception("Test exception")

        self.assertEqual(rpcserver._interface_networks(), [])

    @patch("cleep.rpcserver.netifaces.ifaddresses")
    @patch("cleep.rpcserver.netifaces.interfaces", return_value=["bad0", "eth0"])
    def test_interface_networks_ifaddresses_exception(self, interfaces_mock, ifaddresses_mock):
        self._init_context()
        ifaddresses_mock.side_effect = [
            Exception("Test exception"),
            {
                rpcserver.netifaces.AF_INET: [
                    {"addr": "192.168.1.10", "netmask": "255.255.255.0"},
                    {"addr": "10.0.0.1"},
                ],
            },
        ]

        networks = rpcserver._interface_networks()

        self.assertEqual([str(network) for network in networks], ["192.168.1.0/24"])

    def test_interface_networks_without_logger(self):
        original_logger = rpcserver.logger
        rpcserver.logger = None
        try:
            with patch("cleep.rpcserver.netifaces.interfaces", side_effect=Exception("Test exception")):
                self.assertEqual(rpcserver._interface_networks(), [])
            with (
                patch("cleep.rpcserver.netifaces.interfaces", return_value=["eth0"]),
                patch("cleep.rpcserver.netifaces.ifaddresses", side_effect=Exception("Test exception")),
            ):
                self.assertEqual(rpcserver._interface_networks(), [])
        finally:
            rpcserver.logger = original_logger

    def test_parse_source_ip(self):
        self.assertIsNone(rpcserver._parse_source_ip(None))
        self.assertIsNone(rpcserver._parse_source_ip(""))
        self.assertIsNone(rpcserver._parse_source_ip("not-an-ip"))
        self.assertEqual(str(rpcserver._parse_source_ip(" 192.168.1.5 ")), "192.168.1.5")
        self.assertEqual(str(rpcserver._parse_source_ip("::ffff:192.168.1.5")), "192.168.1.5")

    @patch("cleep.rpcserver._interface_networks", return_value=[])
    def test_source_is_on_local_network_false(self, _interface_networks_mock):
        self.assertFalse(rpcserver.source_is_on_local_network(None))
        self.assertFalse(rpcserver.source_is_on_local_network("invalid"))
        self.assertTrue(rpcserver.source_is_on_local_network("127.0.0.1"))
        self.assertFalse(rpcserver.source_is_on_local_network("8.8.8.8"))

    def _gateway_gate(self, remote_addr, method="GET", path="/command", local_socket=False):
        with boddle(method=method, path=path):
            rpcserver.bottle.request.environ["REMOTE_ADDR"] = remote_addr
            if local_socket:
                rpcserver.bottle.request.environ["cleep.local_socket"] = True
            rpcserver._gateway_loopback_gate()

    def test_gateway_loopback_gate_without_handler(self):
        self._init_context()
        self._gateway_gate("127.0.0.1")

    def test_gateway_loopback_gate_local_socket(self):
        self._init_context()
        handler = Mock()
        rpcserver.register_gateway_handler(handler)

        self._gateway_gate("127.0.0.1", local_socket=True)

        handler.assert_not_called()

    def test_gateway_loopback_gate_non_loopback(self):
        self._init_context()
        handler = Mock()
        rpcserver.register_gateway_handler(handler)

        self._gateway_gate("192.168.1.10")
        self._gateway_gate("invalid")
        self._gateway_gate(None)

        handler.assert_not_called()

    def test_gateway_loopback_gate_health_bypass(self):
        self._init_context()
        handler = Mock()
        rpcserver.register_gateway_handler(handler)

        self._gateway_gate("127.0.0.1", method="GET", path="/health")

        handler.assert_not_called()

    def test_gateway_loopback_gate_handler_continues(self):
        self._init_context()
        handler = Mock(return_value=None)
        rpcserver.register_gateway_handler(handler)

        self._gateway_gate("127.0.0.1")
        # health probe bypass only applies to GET
        self._gateway_gate("::1", method="POST", path="/health")

        self.assertEqual(handler.call_count, 2)

    def test_gateway_loopback_gate_handler_response(self):
        self._init_context()
        handler = Mock(return_value=HTTPResponse(status=401, body="denied"))
        rpcserver.register_gateway_handler(handler)

        with self.assertRaises(HTTPResponse) as context:
            self._gateway_gate("127.0.0.1")

        self.assertEqual(context.exception.status_code, 401)
        handler.assert_called_once()

    def test_gateway_loopback_gate_handler_exception(self):
        self._init_context()
        handler = Mock(side_effect=Exception("Test exception"))
        rpcserver.register_gateway_handler(handler)

        with self.assertRaises(HTTPResponse) as context:
            self._gateway_gate("127.0.0.1")

        self.assertEqual(context.exception.status_code, 502)

    def test_gateway_loopback_gate_handler_exception_without_logger(self):
        self._init_context()
        handler = Mock(side_effect=Exception("Test exception"))
        rpcserver.register_gateway_handler(handler)
        original_logger = rpcserver.logger
        rpcserver.logger = None
        try:
            with self.assertRaises(HTTPResponse) as context:
                self._gateway_gate("127.0.0.1")
        finally:
            rpcserver.logger = original_logger

        self.assertEqual(context.exception.status_code, 502)

    def test_prune_expired_sessions(self):
        for index in range(70):
            rpcserver.sessions[f"expired-{index}"] = 10.0
        rpcserver.sessions["valid"] = 5000.0

        rpcserver._prune_expired_sessions(1000.0)

        self.assertEqual(list(rpcserver.sessions.keys()), ["valid"])

    def test_prune_expired_sessions_below_threshold(self):
        for index in range(10):
            rpcserver.sessions[f"expired-{index}"] = 10.0

        rpcserver._prune_expired_sessions(1000.0)

        self.assertEqual(len(rpcserver.sessions), 10)

    @patch("cleep.rpcserver.uptime.uptime", return_value=1000.0)
    def test_prune_expired_sessions_default_now(self, uptime_mock):
        for index in range(64):
            rpcserver.sessions[f"expired-{index}"] = 10.0
        rpcserver.sessions["valid"] = 5000.0

        rpcserver._prune_expired_sessions()

        uptime_mock.assert_called_once()
        self.assertEqual(list(rpcserver.sessions.keys()), ["valid"])

    def test_safe_upload_filename_missing(self):
        with self.assertRaises(ValueError) as context:
            rpcserver._safe_upload_filename(None)
        self.assertEqual(str(context.exception), "Missing upload filename")
        with self.assertRaises(ValueError):
            rpcserver._safe_upload_filename("")

    def test_safe_upload_filename_invalid(self):
        for filename in ("...", "dir/", "   ", "***"):
            with self.assertRaises(ValueError) as context:
                rpcserver._safe_upload_filename(filename)
            self.assertEqual(str(context.exception), "Invalid upload filename")

    def test_parse_upload_params_json_string(self):
        params = rpcserver._parse_upload_params(
            {"command": "cmd", "to": "module", "filename": "f", "params": '{"key": "value"}', "other": "ignored"}
        )
        self.assertEqual(params, {"key": "value"})

    def test_parse_upload_params_bad_json(self):
        self.assertEqual(rpcserver._parse_upload_params({"params": "{not json"}), {})
        self.assertEqual(rpcserver._parse_upload_params({"params": ""}), {})

    def test_parse_upload_params_non_dict(self):
        self.assertEqual(rpcserver._parse_upload_params({"params": "[1, 2]"}), {})
        self.assertEqual(rpcserver._parse_upload_params({"params": 12}), {})
        self.assertEqual(rpcserver._parse_upload_params({"params": {"a": 1}}), {"a": 1})

    def test_parse_upload_params_forms_fallback(self):
        params = rpcserver._parse_upload_params({"command": "cmd", "to": "module", "filename": "f", "key": "value"})
        self.assertEqual(params, {"key": "value"})

    @patch("cleep.rpcserver.bottle.static_file")
    @patch("cleep.rpcserver.os.path.isfile")
    @patch("cleep.rpcserver.os.path.realpath")
    def test_get_firmware_path_escape(self, realpath_mock, isfile_mock, static_file_mock):
        self._init_context()
        root = "/var/opt/cleep/modules/firmwares/demo"
        realpath_mock.side_effect = [root, "/etc/evil.zip"]
        isfile_mock.return_value = True

        with boddle(method="GET", path="/firmware/demo/evil.zip"):
            with self.assertRaises(HTTPError) as context:
                rpcserver.get_firmware("demo", "evil.zip")

        self.assertEqual(context.exception.status_code, 404)
        static_file_mock.assert_not_called()

    @patch("cleep.rpcserver.bottle.static_file")
    def test_default_serves_static_asset(self, static_file_mock):
        self._init_context()
        static_file_mock.return_value = HTTPResponse(body="ok", status=200)

        with boddle():
            resp = rpcserver.default("js/app.js")

            self.assertIs(resp, static_file_mock.return_value)
            static_file_mock.assert_called_once_with("js/app.js", rpcserver.HTML_DIR)
            self.assertEqual(rpcserver.bottle.response.get_header("Cache-Control"), "max-age=3600")

    @patch("cleep.rpcserver.bottle.static_file")
    def test_default_serves_static_asset_cache_disabled(self, static_file_mock):
        self._init_context()
        rpcserver.set_cache_control(False)

        with boddle():
            rpcserver.default("js/app.js")

            self.assertEqual(rpcserver.bottle.response.get_header("Pragma"), "no-cache")
            self.assertEqual(rpcserver.bottle.response.get_header("Expires"), "0")
            self.assertIn("no-store", rpcserver.bottle.response.get_header("Cache-Control"))

    def test_serve_index_html_desktop_inject(self):
        self._init_context()
        html = "<html><head></head><body></body></html>"

        with (
            patch("builtins.open", mock_open(read_data=html)),
            patch("cleep.rpcserver.bottle.static_file") as static_file_mock,
            boddle(headers={"X-Cleep-Desktop": "true"}),
        ):
            body = rpcserver._serve_index_html()

        static_file_mock.assert_not_called()
        self.assertIn("<head><script>window.__CLEEP_DESKTOP__=1;</script>", body)
        self.assertNotIn("__CLEEP_ASSET_BUST__", body)

    def test_serve_index_html_desktop_query(self):
        self._init_context()
        html = "<html><head></head><body></body></html>"

        with (
            patch("builtins.open", mock_open(read_data=html)),
            boddle(query={"cleepdesktop": "1"}),
        ):
            body = rpcserver._serve_index_html()

        self.assertIn("window.__CLEEP_DESKTOP__=1;", body)

    def test_serve_index_html_desktop_already_injected(self):
        self._init_context()
        html = "<html><head><script>window.__CLEEP_DESKTOP__=1;</script></head></html>"

        with (
            patch("builtins.open", mock_open(read_data=html)),
            boddle(headers={"X-Cleep-Desktop": "1"}),
        ):
            body = rpcserver._serve_index_html()

        self.assertEqual(body.count("window.__CLEEP_DESKTOP__"), 1)

    def test_stop_stops_servers_and_clears_apps_ready(self):
        self._init_context()
        server_mock = Mock()
        self.assertTrue(rpcserver.is_apps_ready())

        with (
            patch("cleep.rpcserver.server", server_mock),
            patch("cleep.rpcserver._stop_local_socket") as stop_local_socket_mock,
        ):
            rpcserver.stop()

        self.assertFalse(rpcserver.is_apps_ready())
        stop_local_socket_mock.assert_called_once()
        server_mock.close.assert_called_once()
        server_mock.stop.assert_called_once()

    def test_stop_without_server(self):
        self._init_context()

        with (
            patch("cleep.rpcserver.server", None),
            patch("cleep.rpcserver._stop_local_socket") as stop_local_socket_mock,
        ):
            rpcserver.stop()

        self.assertFalse(rpcserver.is_apps_ready())
        stop_local_socket_mock.assert_called_once()

    def test_start_local_socket_removes_stale_socket(self):
        self._init_context()
        directory = tempfile.mkdtemp(prefix="cleep-rpc-test-")
        socket_path = os.path.join(directory, "rpc.sock")
        with open(socket_path, "w", encoding="utf-8") as stale:
            stale.write("stale")

        try:
            with (
                patch("cleep.rpcserver.LOCAL_SOCKET_PATH", socket_path),
                patch("cleep.rpcserver.pywsgi.WSGIServer") as wsgi_mock,
            ):
                rpcserver._start_local_socket()

                listener = wsgi_mock.call_args[0][0]
                try:
                    self.assertTrue(stat.S_ISSOCK(os.stat(socket_path).st_mode))
                    self.assertEqual(os.stat(socket_path).st_mode & 0o777, 0o600)
                    wsgi_mock.return_value.start.assert_called_once()
                    self.assertIs(rpcserver.local_socket_server, wsgi_mock.return_value)
                finally:
                    listener.close()
        finally:
            shutil.rmtree(directory, ignore_errors=True)

    def test_start_local_socket_bind_failure(self):
        self._init_context()
        directory = tempfile.mkdtemp(prefix="cleep-rpc-test-")
        socket_path = os.path.join(directory, "rpc.sock")

        try:
            with (
                patch("cleep.rpcserver.LOCAL_SOCKET_PATH", socket_path),
                patch("cleep.rpcserver.socket.socket") as socket_mock,
                patch("cleep.rpcserver.pywsgi.WSGIServer") as wsgi_mock,
            ):
                socket_mock.return_value.bind.side_effect = OSError("Test exception")

                with self.assertRaises(OSError):
                    rpcserver._start_local_socket()

                socket_mock.return_value.close.assert_called_once()
                wsgi_mock.assert_not_called()
                self.assertIsNone(rpcserver.local_socket_server)
        finally:
            shutil.rmtree(directory, ignore_errors=True)

    def test_stop_local_socket_not_started(self):
        rpcserver.local_socket_server = None
        with patch("cleep.rpcserver.os.remove") as remove_mock:
            rpcserver._stop_local_socket()
        remove_mock.assert_not_called()

    def test_stop_local_socket_remove_oserror(self):
        self._init_context()
        server_mock = Mock()
        rpcserver.local_socket_server = server_mock
        logger_mock = Mock()

        with (
            patch("cleep.rpcserver.logger", logger_mock),
            patch("cleep.rpcserver.os.path.exists", return_value=True),
            patch("cleep.rpcserver.os.remove", side_effect=OSError("Test exception")) as remove_mock,
        ):
            rpcserver._stop_local_socket()

        server_mock.close.assert_called_once()
        server_mock.stop.assert_called_once()
        remove_mock.assert_called_once_with(rpcserver.LOCAL_SOCKET_PATH)
        logger_mock.exception.assert_called_once_with("Unable to remove local RPC socket")
        self.assertIsNone(rpcserver.local_socket_server)
