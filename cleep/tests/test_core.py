#!/usr/bin/env python
# -*- coding: utf-8 -*-

import copy
import io
import logging
import os
import time
import unittest
from threading import Event
from unittest.mock import ANY, MagicMock, Mock, patch

from gevent import sleep

from cleep.common import MessageResponse
from cleep.core import (
    Cleep,
    CleepExternalBus,
    CleepModule,
    CleepRemoteAccessModule,
    CleepRenderer,
    CleepResources,
    CleepRpcWrapper,
)
from cleep.exception import InvalidParameter, MissingParameter, NoMessageAvailable
from cleep.libs.drivers.driver import Driver
from cleep.libs.internals.rendererprofile import RendererProfile
from cleep.libs.internals.resource_catalog import make_session
from cleep.libs.internals.taskfactory import TaskFactory
from cleep.libs.tests.common import get_log_level
from cleep.libs.tests.lib import TestLib

LOG_LEVEL = get_log_level()


def _pull_no_message(*_args, **_kwargs):
    """
    Bus pull stub that yields under gevent.

    Raising NoMessageAvailable immediately turns BusClient.run into a tight
    loop and starves the main greenlet (freeze around test_start_stop on RPi).
    """
    sleep(0.05)
    raise NoMessageAvailable()


def _stop_module(module, timeout=2.0):
    """Stop a BusClient module and wait for its thread/greenlet to exit."""
    if not module:
        return
    module.stop()
    if module.is_alive():
        module.join(timeout=timeout)


def _attach_filesystem_scoped(mock_fs):
    """Make a Mock cleep_filesystem support CleepFilesystem.scoped()."""
    from cleep.libs.internals.cleepfilesystem import (
        CleepFilesystem,
        ScopedCleepFilesystem,
    )

    def _scoped(module_name, allowed_roots=(), policy=CleepFilesystem.POLICY_WARN):
        return ScopedCleepFilesystem(mock_fs, module_name, allowed_roots, policy)

    mock_fs.scoped = _scoped
    return mock_fs


class DummyCleep(Cleep):
    CONFIG_DIR = ""
    MODULE_VERSION = "6.6.6"
    MODULE_NAME = "dummycleep"

    def __init__(self, bootstrap, debug_enabled=False, sentry_dsn=None, default_config=None, with_config=True):
        if sentry_dsn:
            setattr(self, "MODULE_SENTRY_DSN", sentry_dsn)
        if default_config:
            setattr(self, "DEFAULT_CONFIG", default_config)
        if with_config:
            setattr(self, "MODULE_CONFIG_FILE", "test.conf")
        Cleep.__init__(self, bootstrap, debug_enabled)

        self.stop_called = False
        self.on_event_called = False

    def _on_stop(self):
        self.stop_called = True

    def on_event(self, event):
        self.on_event_called = True

    def my_command(self, param):
        pass


class DummyDriver(Driver):
    def __init__(self, dtype, dname):
        Driver.__init__(self, dtype, dname)
        self.is_registered = False

    def _on_registered(self):
        self.is_registered = True


class TestsCleep(unittest.TestCase):

    DEFAULT_CONFIG = {
        "key": "value1",
        "list": ["list1", "list2"],
        "bool": True,
        "number": 123456,
        "dict": {
            "dict1": "value1",
        },
    }

    def setUp(self):
        TestLib()
        logging.basicConfig(level=LOG_LEVEL, format="%(asctime)s %(name)s:%(lineno)d %(levelname)s : %(message)s")

        self.config_file = None
        self.r = None

    def tearDown(self):
        _stop_module(self.r)
        if self.config_file and os.path.exists(self.config_file):
            os.remove(self.config_file)

    def _init_context(
        self,
        with_sentry=False,
        default_config=None,
        current_config=None,
        with_config=True,
        read_json_side_effect=None,
        write_json_side_effect=None,
        create_cleep=True,
    ):
        self.crash_report = Mock()
        self.crash_report.is_enabled.return_value = False
        self.crash_report.get_infos.return_value = {"libsversion": {}, "product": "DummyCleep", "productversion": "0.0.0"}

        self.cleep_filesystem = Mock()
        if current_config is not None:
            self.config_file = os.path.abspath("test.conf")
            with io.open(self.config_file, "w") as fd:
                fd.write("%s" % current_config)
            self.cleep_filesystem.read_json.return_value = copy.deepcopy(current_config)
        if read_json_side_effect:
            self.cleep_filesystem.read_json.side_effect = read_json_side_effect
        if write_json_side_effect:
            self.cleep_filesystem.write_json.side_effect = write_json_side_effect

        self.events_broker = Mock()
        self.drivers = Mock()
        self.app_stop_event = Event()
        self.app_stop_event.set()
        self.task_factory = TaskFactory({"app_stop_event": self.app_stop_event})

        internal_bus = MagicMock()
        internal_bus.pull = Mock(side_effect=_pull_no_message)

        self.bootstrap = {
            "internal_bus": internal_bus,
            "module_join_event": Mock(),
            "core_join_event": Mock(),
            "drivers": self.drivers,
            "cleep_filesystem": self.cleep_filesystem,
            "execution_step": Mock(),
            "events_broker": self.events_broker,
            "crash_report": self.crash_report,
            "test_mode": False,
            "external_bus": "testbusapp",
            "app_stop_event": self.app_stop_event,
            "task_factory": self.task_factory,
        }
        sentry_dsn = "https://8ba3f328a88a44b09zf18a02xf412612@sentry.io/1356005" if with_sentry else None

        if not create_cleep:
            return
        self.r = DummyCleep(
            self.bootstrap,
            debug_enabled=False,
            sentry_dsn=sentry_dsn,
            default_config=copy.deepcopy(default_config),
            with_config=with_config,
        )

    def test_debug_enabled(self):
        try:
            self._init_context(create_cleep=False)

            r = DummyCleep(self.bootstrap, debug_enabled=True)

            self.assertEqual(r.logger.getEffectiveLevel(), logging.DEBUG)
            self.assertTrue(r.is_debug_enabled())

        finally:
            # restore original log level
            r.logger.setLevel(logging.FATAL)

    def test_set_debug(self):
        try:
            self._init_context()
            r = DummyCleep(self.bootstrap, debug_enabled=False)

            self.assertFalse(r.is_debug_enabled())

            r.set_debug(True)
            self.assertTrue(r.is_debug_enabled())
            r.set_debug(False)
            self.assertFalse(r.is_debug_enabled())

        finally:
            r.logger.setLevel(LOG_LEVEL)

    def test_module_without_config(self):
        self._init_context(with_config=False)

        config = self.r._get_config()
        logging.debug("Config: %s" % config)

        self.assertIsNotNone(config)
        self.assertEqual(config, {})

    def test_config_without_file(self):
        self._init_context(default_config=self.DEFAULT_CONFIG)

        config = self.r._get_config()
        logging.debug("Config: %s" % config)

        self.assertIsNotNone(config)
        self.assertEqual(config, self.DEFAULT_CONFIG)

    def test_config_with_empty_file(self):
        self._init_context(default_config=self.DEFAULT_CONFIG, current_config={})

        config = self.r._get_config()
        logging.debug("Config: %s" % config)

        self.assertIsNotNone(config)
        self.assertEqual(config, self.DEFAULT_CONFIG)

    def test_config_with_invalid_file(self):
        self._init_context(default_config=self.DEFAULT_CONFIG, current_config="hello world")

        config = self.r._get_config()
        logging.debug("Config: %s" % config)

        self.assertIsNotNone(config)
        self.assertEqual(config, self.DEFAULT_CONFIG)

    def test_config_exception(self):
        self._init_context(
            default_config=self.DEFAULT_CONFIG, current_config={}, read_json_side_effect=Exception("Test exception")
        )

        config = self.r._get_config()
        logging.debug("Config: %s" % config)

        self.assertIsNotNone(config)
        self.assertEqual(config, self.DEFAULT_CONFIG)

    def test_update_config(self):
        self._init_context(default_config=self.DEFAULT_CONFIG, current_config={})

        self.assertTrue(
            self.r._update_config(
                {
                    "newfield": "newvalue",
                    "newvalue": 666,
                }
            )
        )

        config = self.r._get_config()
        logging.debug("Config: %s" % config)

        self.assertIsNotNone(config)
        self.assertTrue("newfield" in config)
        self.assertEqual(config["newfield"], "newvalue")
        self.assertTrue("newvalue" in config)
        self.assertEqual(config["newvalue"], 666)

    def test_update_config_invalid_params(self):
        self._init_context(default_config=self.DEFAULT_CONFIG, current_config={})

        with self.assertRaises(InvalidParameter) as cm:
            self.assertTrue(self.r._update_config(666))
        self.assertEqual(str(cm.exception), 'Parameter "config" must be a dict')

    def test_update_config_rollback(self):
        self._init_context(
            default_config=self.DEFAULT_CONFIG,
            current_config=self.DEFAULT_CONFIG,
            write_json_side_effect=Exception("Test exception"),
        )

        self.assertFalse(
            self.r._update_config(
                {
                    "newfield": "newvalue",
                    "newvalue": 666,
                }
            )
        )

        config = self.r._get_config()
        logging.debug("Config: %s" % config)

        self.assertEqual(config, self.DEFAULT_CONFIG)

    def test_update_config_without_config_file(self):
        self._init_context(with_config=False)

        with self.assertRaises(Exception) as cm:
            self.r._update_config(
                {
                    "newfield": "newvalue",
                    "newvalue": 666,
                }
            )
        self.assertEqual(str(cm.exception), "Module DummyCleep has no configuration file configured")

    def test_get_config_field(self):
        self._init_context(default_config=self.DEFAULT_CONFIG, current_config=self.DEFAULT_CONFIG)

        self.assertEqual(self.r._get_config_field("key"), self.DEFAULT_CONFIG["key"])
        self.assertEqual(self.r._get_config_field("list"), self.DEFAULT_CONFIG["list"])

    def test_get_config_field_invalid_field(self):
        self._init_context(default_config=self.DEFAULT_CONFIG, current_config=self.DEFAULT_CONFIG)

        with self.assertRaises(Exception) as cm:
            self.r._get_config_field("dummy")
        self.assertEqual(str(cm.exception), 'Unknown config field "dummy"')

    def test_has_config_field(self):
        self._init_context(default_config=self.DEFAULT_CONFIG, current_config=self.DEFAULT_CONFIG)

        self.assertTrue(self.r._has_config_field("key"))
        self.assertTrue(self.r._has_config_field("list"))
        self.assertFalse(self.r._has_config_field("dummy"))

    def test_set_config_field(self):
        self._init_context(default_config=self.DEFAULT_CONFIG, current_config=self.DEFAULT_CONFIG)

        self.assertTrue(self.r._set_config_field("key", "hello world"))

        config = self.r._get_config()
        logging.debug("Config: %s" % config)
        self.assertEqual(config["key"], "hello world")

    def test_set_config_field_invalid_field(self):
        self._init_context(default_config=self.DEFAULT_CONFIG, current_config=self.DEFAULT_CONFIG)

        with self.assertRaises(InvalidParameter) as cm:
            self.r._set_config_field("dummy", "hello world")
        self.assertEqual(str(cm.exception), 'Parameter "dummy" doesn\'t exist in config')

    def test_ensure_config_keys(self):
        self._init_context(default_config=self.DEFAULT_CONFIG, current_config=self.DEFAULT_CONFIG)

        self.r._ensure_config_keys({"key": "ignored", "missingkey": "default"})

        config = self.r._get_config()
        self.assertEqual(config["key"], self.DEFAULT_CONFIG["key"])
        self.assertEqual(config["missingkey"], "default")
        self.assertTrue(self.cleep_filesystem.write_json.called)

    def test_sentry_with_dsn(self):
        self._init_context(with_sentry=True)

        self.assertIsNotNone(self.r.crash_report)
        infos = self.r.crash_report.get_infos()
        logging.debug("Infos: %s" % infos)
        cr_infos = self.crash_report.get_infos()
        self.assertEqual(infos["product"], cr_infos["product"])
        self.assertEqual(infos["productversion"], cr_infos["productversion"])
        self.assertTrue(self.r.__class__.__name__.lower() in infos["libsversion"])
        self.assertEqual(infos["libsversion"][self.r.__class__.__name__.lower()], "6.6.6")

    def test_sentry_without_dsn(self):
        self._init_context()

        self.assertIsNotNone(self.r.crash_report)
        infos = self.r.crash_report.get_infos()
        logging.debug("Infos: %s" % infos)
        self.assertEqual(infos["product"], "CleepDevice")
        self.assertEqual(infos["productversion"], "0.0.0")

    @patch("cleep.core.CORE_MODULES", ["dummycleep"])
    def test_sentry_core_module(self):
        self._init_context()

        self.assertIsNotNone(self.r.crash_report)
        infos = self.r.crash_report.get_infos()
        logging.debug("Infos: %s" % infos)
        cr_infos = self.crash_report.get_infos()
        self.assertEqual(infos["product"], cr_infos["product"])
        self.assertEqual(infos["productversion"], cr_infos["productversion"])
        self.crash_report.add_module_version.assert_called_once_with("DummyCleep", "6.6.6")

    def test_register_driver(self):
        self._init_context()
        d = DummyDriver(Driver.DRIVER_AUDIO, "dummydriver")
        d.configure(
            {
                "cleep_filesystem": self.cleep_filesystem,
                "task_factory": self.task_factory,
            }
        )

        self.r._register_driver(d)

        self.drivers.register.assert_called_once_with(d)
        self.assertTrue(d.is_registered)

    def test_register_driver_invalid_parameters(self):
        self._init_context()

        with self.assertRaises(InvalidParameter) as cm:
            self.r._register_driver(Mock())
        self.assertEqual(str(cm.exception), "Driver must be instance of base Driver class")

    def test_get_drivers(self):
        self._init_context()

        self.r._get_drivers(Driver.DRIVER_AUDIO)

        self.drivers.get_drivers.assert_called_once_with(Driver.DRIVER_AUDIO)

    def test_get_unique_id(self):
        self._init_context()

        uid = self.r._get_unique_id()
        logging.debug("Id: %s" % uid)

        self.assertEqual(len(uid.split("-")), 5)

    def test_get_module_config(self):
        self._init_context(default_config=self.DEFAULT_CONFIG, current_config=self.DEFAULT_CONFIG)

        config = self.r.get_module_config()
        logging.debug("Config: %s" % config)
        self.assertEqual(config, self.DEFAULT_CONFIG)

    def test_get_module_name(self):
        self._init_context()

        self.assertEqual(self.r._get_module_name(), "dummycleep")

    def test_get_event(self):
        self._init_context()

        self.r._get_event("dummyevent")

        self.events_broker.get_event_instance.assert_called_once_with("dummyevent")

    def test_get_module_commands(self):
        self._init_context()

        commands = self.r.get_module_commands()
        logging.debug("Commands: %s" % commands)

        self.assertEqual(len(commands), 1)
        self.assertTrue("my_command" in commands)

    @patch("cleep.core.Cleep.send_command")
    def test_is_module_loaded_return_true(self, send_command_mock):
        self._init_context()
        send_command_mock.return_value = MessageResponse(error=False, data=True, message="")

        self.assertEqual(self.r.is_module_loaded("otherdummy"), True)

    @patch("cleep.core.Cleep.send_command")
    def test_is_module_loaded_return_false(self, send_command_mock):
        self._init_context()
        send_command_mock.return_value = MessageResponse(error=True, data=True, message="")

        self.assertEqual(self.r.is_module_loaded("otherdummy"), False)

    @patch("cleep.core.CORE_MODULES", ["dummycleep"])
    @patch("cleep.core.Cleep.send_command")
    def test_is_module_loaded_exception(self, send_command_mock):
        self._init_context()
        send_command_mock.side_effect = Exception("Test exception")

        res = self.r.is_module_loaded("otherdummy")

        self.assertFalse(res)
        self.assertTrue(self.crash_report.report_exception.called)

    def test_start_stop(self):
        self._init_context()

        self.r.start()
        sleep(0.5)
        self.r.stop()
        self.r.join(timeout=2.0)
        sleep(0.2)

        self.assertTrue(self.r.stop_called)
        self.assertFalse(self.r.is_alive())

    def test_on_event(self):
        self._init_context()

        self.r._on_event({"device_id": None, "event": "event.test.dummy", "params": {}})
        self.assertTrue(self.r.on_event_called)

    def test_check_parameters(self):
        self._init_context()

        # missing
        with self.assertRaises(MissingParameter) as cm:
            self.r._check_parameters([{"name": "param", "value": None, "type": str}])
        self.assertEqual(str(cm.exception), 'Parameter "param" is missing')
        # None allowed
        self.r._check_parameters([{"name": "param", "value": None, "type": str, "none": True}])

        # empty string
        with self.assertRaises(InvalidParameter) as cm:
            self.r._check_parameters([{"name": "param", "value": "", "type": str}])
        self.assertEqual(str(cm.exception), 'Parameter "param" is invalid (specified="")')
        # empty string allowed
        self.r._check_parameters([{"name": "param", "value": "", "type": str, "empty": True}])
        # empty flag for non string works
        self.r._check_parameters([{"name": "param", "value": True, "type": bool, "empty": True}])

        # invalid type
        with self.assertRaises(InvalidParameter) as cm:
            self.r._check_parameters([{"name": "param", "value": 123, "type": str}])
        self.assertEqual(str(cm.exception), 'Parameter "param" must be of type "str"')

        # invalid validator
        with self.assertRaises(InvalidParameter) as cm:
            self.r._check_parameters(
                [{"name": "param", "value": "1.1.1", "type": str, "validator": lambda val: val.count(".") == 3}]
            )
        self.assertEqual(str(cm.exception), 'Parameter "param" is invalid (specified="1.1.1")')
        # valid validator
        self.r._check_parameters(
            [{"name": "param", "value": "1.1.1.1", "type": str, "validator": lambda val: val.count(".") == 3}]
        )

    def test_send_command_to_peer(self):
        self._init_context()
        self.r.send_command = Mock()

        self.r.send_command_to_peer("command", "app", "123-456-789", {"param": "value"})

        self.r.send_command.assert_called_with(
            "send_command_to_peer",
            "testbusapp",
            {"command": "command", "to": "app", "peer_uuid": "123-456-789", "params": {"param": "value"}, "timeout": 5.0},
            5.0,
        )

    def test_send_command_to_peer_no_external_bus(self):
        self._init_context()
        self.r._external_bus_name = None

        resp = self.r.send_command_to_peer("command", "app", "123-456-789")

        self.assertDictEqual(
            resp.to_dict(),
            {
                "error": True,
                "message": "No external bus application installed",
                "data": None,
            },
        )

    def test_send_event_to_peer(self):
        self._init_context()
        self.r.send_command = Mock()

        self.r.send_event_to_peer("my.event.dummy", "123-456-789", {"param": "value"})

        self.r.send_command.assert_called_with(
            "send_event_to_peer",
            "testbusapp",
            {
                "event": "my.event.dummy",
                "peer_uuid": "123-456-789",
                "params": {"param": "value"},
            },
            3.0,
        )

    def test_send_event_to_peer_no_external_bus(self):
        self._init_context()
        self.r._external_bus_name = None

        resp = self.r.send_event_to_peer("my.dummy.event", "123-456-789")

        self.assertDictEqual(
            resp.to_dict(),
            {
                "error": True,
                "message": "No external bus application installed",
                "data": None,
            },
        )


class DummyCleepModule(CleepModule):
    CONFIG_DIR = ""
    MODULE_VERSION = "6.6.6"
    MODULE_NAME = "dummycleepmodule"

    def __init__(self, bootstrap, debug_enabled=False, sentry_dsn=None, default_config=None, with_config=True):
        if sentry_dsn:
            setattr(self, "MODULE_SENTRY_DSN", sentry_dsn)
        if default_config:
            setattr(self, "DEFAULT_CONFIG", default_config)
        if with_config:
            setattr(self, "MODULE_CONFIG_FILE", "test.conf")
        CleepModule.__init__(self, bootstrap, debug_enabled)

        self.stop_called = False
        self.on_event_called = False

    def _on_stop(self):
        self.stop_called = True

    def on_event(self, event):
        self.on_event_called = True

    def my_command(self, param):
        pass


class TestsCleepModule(unittest.TestCase):

    DEFAULT_CONFIG = {
        "key": "value1",
        "list": ["list1", "list2"],
        "bool": True,
        "number": 123456,
        "dict": {
            "dict1": "value1",
        },
    }

    DEVICE1 = {"lastupdate": int(time.time()), "name": "dummydevice1", "value": 123456, "boolean": True, "common": "common"}
    DEVICE2 = {"name": "dummydevice2", "lastvalue": "hello world", "common": "common"}

    def setUp(self):
        TestLib()
        logging.basicConfig(level=LOG_LEVEL, format="%(asctime)s %(name)s:%(lineno)d %(levelname)s : %(message)s")

        self.config_file = None
        self.r = None

    def tearDown(self):
        _stop_module(getattr(self, "r", None))
        if getattr(self, "config_file", None) and os.path.exists(self.config_file):
            os.remove(self.config_file)

    def _init_context(
        self,
        with_sentry=False,
        default_config=None,
        current_config=None,
        with_config=True,
        read_json_side_effect=None,
        write_json_side_effect=None,
        with_delete_event=True,
    ):
        self.crash_report = Mock()
        self.crash_report.is_enabled.return_value = False
        self.crash_report.get_infos.return_value = {"libsversion": {}, "product": "DummyCleep", "productversion": "0.0.0"}

        self.cleep_filesystem = Mock()
        _attach_filesystem_scoped(self.cleep_filesystem)
        if current_config is not None:
            self.config_file = os.path.abspath("test.conf")
            with io.open(self.config_file, "w") as fd:
                fd.write("%s" % current_config)
            self.cleep_filesystem.read_json.return_value = copy.deepcopy(current_config)
        if read_json_side_effect:
            self.cleep_filesystem.read_json.side_effect = read_json_side_effect
        if write_json_side_effect:
            self.cleep_filesystem.write_json.side_effect = write_json_side_effect

        self.events_broker = Mock()
        self.delete_event = Mock()
        if with_delete_event:
            self.events_broker.get_event_instance.return_value = self.delete_event
        else:
            self.events_broker.get_event_instance.side_effect = Exception("Test exception")

        self.drivers = Mock()
        self.app_stop_event = Event()
        self.task_factory = TaskFactory({"app_stop_event": self.app_stop_event})
        self.app_stop_event.set()

        internal_bus = MagicMock()
        internal_bus.pull = Mock(side_effect=_pull_no_message)

        self.bootstrap = {
            "internal_bus": internal_bus,
            "module_join_event": Mock(),
            "core_join_event": Mock(),
            "drivers": self.drivers,
            "cleep_filesystem": self.cleep_filesystem,
            "execution_step": Mock(),
            "events_broker": self.events_broker,
            "crash_report": self.crash_report,
            "test_mode": False,
            "external_bus": "testbusapp",
            "app_stop_event": self.app_stop_event,
            "task_factory": self.task_factory,
        }
        sentry_dsn = "https://8ba3f328a88a44b09zf18a02xf412612@sentry.io/1356005" if with_sentry else None

        self.r = DummyCleepModule(
            self.bootstrap,
            debug_enabled=False,
            sentry_dsn=sentry_dsn,
            default_config=copy.deepcopy(default_config),
            with_config=with_config,
        )

    def test_default_app_paths(self):
        self._init_context()

        logging.debug(self.r.APP_STORAGE_PATH)
        logging.debug(self.r.APP_TMP_PATH)
        logging.debug(self.r.APP_ASSET_PATH)
        logging.debug(self.r.APP_BIN_PATH)
        logging.debug(self.r.APP_FIRMWARE_PATH)

        self.assertEqual(self.r.APP_STORAGE_PATH, "/var/opt/cleep/modules/storage/dummycleepmodule")
        self.assertEqual(self.r.APP_TMP_PATH, "/tmp/cleep/modules/dummycleepmodule")
        self.assertEqual(self.r.APP_ASSET_PATH, "/var/opt/cleep/modules/asset/dummycleepmodule")
        self.assertEqual(self.r.APP_BIN_PATH, "/var/opt/cleep/modules/bin/dummycleepmodule")
        self.assertEqual(
            self.r.APP_FIRMWARE_PATH,
            "/var/opt/cleep/modules/firmwares/dummycleepmodule",
        )

    def test_app_paths_for(self):
        from cleep.core import CleepModule

        self.assertDictEqual(
            CleepModule.app_paths_for("Ngrok"),
            {
                "APP_STORAGE_PATH": "/var/opt/cleep/modules/storage/ngrok",
                "APP_TMP_PATH": "/tmp/cleep/modules/ngrok",
                "APP_ASSET_PATH": "/var/opt/cleep/modules/asset/ngrok",
                "APP_BIN_PATH": "/var/opt/cleep/modules/bin/ngrok",
                "APP_FIRMWARE_PATH": "/var/opt/cleep/modules/firmwares/ngrok",
            },
        )

    def test_non_core_module_gets_scoped_filesystem(self):
        from cleep.libs.internals.cleepfilesystem import (
            CleepFilesystem,
            ScopedCleepFilesystem,
        )

        self._init_context()

        self.assertIsInstance(self.r.cleep_filesystem, ScopedCleepFilesystem)
        self.assertEqual(self.r.cleep_filesystem.path_policy, CleepFilesystem.POLICY_DENY)
        self.assertTrue(self.r.cleep_filesystem.underlying is self.cleep_filesystem)
        roots = self.r.cleep_filesystem.allowed_roots
        self.assertTrue(any(r.endswith("storage/dummycleepmodule") for r in roots))

    @patch("cleep.core.CORE_MODULES", ["dummycleepmodule"])
    def test_core_module_keeps_unrestricted_filesystem(self):
        from cleep.libs.internals.cleepfilesystem import ScopedCleepFilesystem

        self._init_context()

        self.assertFalse(isinstance(self.r.cleep_filesystem, ScopedCleepFilesystem))
        self.assertTrue(self.r.cleep_filesystem is self.cleep_filesystem)

    def test_devices_section_exists(self):
        self._init_context()

        config = self.r._get_config()
        logging.debug("Config: %s" % config)

        self.assertTrue("devices" in config)

    def test_get_device(self):
        self._init_context()

        device1 = self.r._add_device(copy.deepcopy(self.DEVICE1))

        found = self.r._get_device(device1["uuid"])
        self.assertEqual(found, device1)

        self.assertIsNone(self.r._get_device("786d1b69-a603-4eb8-9178-fed2a195a1ed"))

    def test_get_devices(self):
        self._init_context()

        device1 = self.r._add_device(copy.deepcopy(self.DEVICE1))
        device2 = self.r._add_device(copy.deepcopy(self.DEVICE2))

        devices = self.r._get_devices()
        logging.debug("Devices: %s" % devices)
        uuids = devices.keys()
        self.assertEqual(len(devices), 2)
        self.assertTrue(device1["uuid"] in uuids)
        self.assertTrue(device2["uuid"] in uuids)

    def test_get_device_count(self):
        self._init_context()

        device1 = self.r._add_device(copy.deepcopy(self.DEVICE1))
        device2 = self.r._add_device(copy.deepcopy(self.DEVICE2))

        self.assertEqual(self.r._get_device_count(), 2)

        self.r._delete_device(device1["uuid"])
        self.assertEqual(self.r._get_device_count(), 1)

    def test_get_env(self):
        self._init_context()

        env = self.r.get_env()
        logging.debug("Env: %s", env)

        self.assertDictEqual(
            env,
            {
                "APP_STORAGE_PATH": "/var/opt/cleep/modules/storage/dummycleepmodule",
                "APP_TMP_PATH": "/tmp/cleep/modules/dummycleepmodule",
                "APP_ASSET_PATH": "/var/opt/cleep/modules/asset/dummycleepmodule",
                "APP_BIN_PATH": "/var/opt/cleep/modules/bin/dummycleepmodule",
                "APP_FIRMWARE_PATH": "/var/opt/cleep/modules/firmwares/dummycleepmodule",
            },
        )

    def test_add_device(self):
        self._init_context()

        device1 = self.r._add_device(copy.deepcopy(self.DEVICE1))
        device2 = self.r._add_device(copy.deepcopy(self.DEVICE2))
        logging.debug("Device1: %s" % device1)
        logging.debug("Device2: %s" % device2)

        self.assertTrue("uuid" in device1)
        self.assertTrue(all(key in device1.keys() for key in self.DEVICE1.keys()))
        self.assertTrue("uuid" in device2)
        self.assertTrue(all(key in device2.keys() for key in self.DEVICE2.keys()))

        config = self.r._get_config()
        logging.debug("Config: %s" % config)

        self.assertEqual(config["devices"][device1["uuid"]], device1)
        self.assertEqual(config["devices"][device2["uuid"]], device2)

    def test_add_device_should_add_name_field(self):
        self._init_context()

        device3 = copy.deepcopy(self.DEVICE1)
        del device3["name"]
        device = self.r._add_device(device3)
        logging.debug("Device: %s" % device)

        self.assertTrue("name" in device)
        self.assertEqual(device["name"], "noname")

    def test_add_device_invalid_parameters(self):
        self._init_context()

        with self.assertRaises(InvalidParameter) as cm:
            self.r._add_device("hello")
        self.assertEqual(str(cm.exception), 'Parameter "data" must be a dict')

    def test_add_device_save_config_failed(self):
        self._init_context(write_json_side_effect=[True, True, Exception("Test exception")])

        self.assertIsNone(self.r._add_device(copy.deepcopy(self.DEVICE1)))

    def test_delete_device(self):
        self._init_context()

        device1 = self.r._add_device(copy.deepcopy(self.DEVICE1))
        uuid = device1["uuid"]
        self.assertTrue(self.r._delete_device(device1["uuid"]))

        self.delete_event.send.assert_called_with(device_id=uuid)

    def test_delete_device_without_event(self):
        self._init_context(with_delete_event=False)

        device1 = self.r._add_device(copy.deepcopy(self.DEVICE1))
        uuid = device1["uuid"]
        self.assertTrue(self.r._delete_device(device1["uuid"]))

        self.delete_event.send.assert_not_called()

    def test_delete_device_unknown_device(self):
        self._init_context()

        self.assertFalse(self.r._delete_device("786d1b69-a603-4eb8-9178-fed2a195a1ed"))
        self.delete_event.send.assert_not_called()

    def test_update_device(self):
        self._init_context()

        device1 = self.r._add_device(copy.deepcopy(self.DEVICE1))
        device1["value"] = 654321
        uuid = device1["uuid"]
        self.assertTrue(self.r._update_device(uuid, device1))

        device1 = self.r._get_device(uuid)
        logging.debug("Device1: %s" % device1)

        self.assertEqual(device1["value"], 654321)

    def test_update_device_unknown_device(self):
        self._init_context()

        device1 = self.r._add_device(copy.deepcopy(self.DEVICE1))
        self.assertFalse(self.r._update_device("786d1b69-a603-4eb8-9178-fed2a195a1ed", device1))

    def test_update_device_with_new_field(self):
        self._init_context()

        device1 = self.r._add_device(copy.deepcopy(self.DEVICE1))
        uuid = device1["uuid"]

        new_data = copy.deepcopy(device1)
        new_data["newfield"] = "duckduck"
        new_data["name"] = "newname"
        self.assertTrue(self.r._update_device(uuid, new_data))

        updated_device1 = self.r._get_device(uuid)
        logging.debug("Updated device1: %s" % updated_device1)
        self.assertFalse("newfield" in updated_device1)
        self.assertTrue("value" in updated_device1)
        self.assertTrue("lastupdate" in updated_device1)
        self.assertTrue("name" in updated_device1)
        self.assertEqual(updated_device1["name"], "newname")

    def test_update_device_do_not_alter_other_device(self):
        self._init_context()

        device1 = self.r._add_device(copy.deepcopy(self.DEVICE1))
        device2 = self.r._add_device(copy.deepcopy(self.DEVICE2))

        devices_before = self.r.get_module_devices()
        new_data = copy.deepcopy(device1)
        self.r._update_device(device1["uuid"], new_data)

        devices_after = self.r.get_module_devices()
        self.assertEqual(devices_before, devices_after)

    def test_update_device_invalid_parameters(self):
        self._init_context()

        with self.assertRaises(InvalidParameter) as cm:
            self.r._update_device("786d1b69-a603-4eb8-9178-fed2a195a1ed", "string")
        self.assertEqual(str(cm.exception), 'Parameter "data" must be a dict')

        with self.assertRaises(InvalidParameter) as cm:
            self.r._update_device("786d1b69-a603-4eb8-9178-fed2a195a1ed", True)

    def test_search_device(self):
        self._init_context()

        device1 = self.r._add_device(copy.deepcopy(self.DEVICE1))
        device2 = self.r._add_device(copy.deepcopy(self.DEVICE2))

        search = self.r._search_device("name", "dummydevice1")
        self.assertEqual(search, device1)

        search = self.r._search_device("value", 123456)
        self.assertEqual(search, device1)

        search = self.r._search_device("boolean", True)
        self.assertEqual(search, device1)

        search = self.r._search_device("lastvalue", "hello world")
        self.assertEqual(search, device2)

        self.assertIsNone(self.r._search_device("name", "a name"))

    def test_search_device_while_no_device(self):
        self._init_context()

        self.assertIsNone(self.r._search_device("name", "dummydevice1"))

    def test_search_devices(self):
        self._init_context()

        device1 = self.r._add_device(copy.deepcopy(self.DEVICE1))
        device2 = self.r._add_device(copy.deepcopy(self.DEVICE2))

        searches = self.r._search_devices("common", "common")
        logging.debug("Searches: %s" % searches)
        uuids = [d["uuid"] for d in searches]
        self.assertEqual(len(searches), 2)
        self.assertTrue(device1["uuid"] in uuids)
        self.assertTrue(device2["uuid"] in uuids)

    def test_search_devices_while_no_device(self):
        self._init_context()

        self.assertEqual(self.r._search_devices("common", "common"), [])

    def test_get_module_config(self):
        self._init_context(default_config=self.DEFAULT_CONFIG, current_config=self.DEFAULT_CONFIG)

        config = self.r.get_module_config()
        logging.debug("Config: %s" % config)
        self.assertEqual(config, self.DEFAULT_CONFIG)

    def test_get_module_commands(self):
        self._init_context()

        commands = self.r.get_module_commands()
        logging.debug("Commands: %s" % commands)

        self.assertEqual(len(commands), 1)
        self.assertTrue("my_command" in commands)

    def test_get_documentation(self):
        self._init_context()

        with patch("cleep.core.CleepDoc") as cleepdoc_mock:
            cleepdoc_mock.return_value.get_command_doc.return_value = "command doc"

            result = self.r.get_documentation()

            cleepdoc_mock.return_value.get_command_doc.assert_called_with(self.r.my_command)
            self.assertDictEqual(result, {"my_command": "command doc"})

    def test_get_documentation_use_cache(self):
        self._init_context()
        self.r._CleepModule__app_doc = "cached doc"

        result = self.r.get_documentation()

        self.assertEqual(result, "cached doc")

    def test_get_documentation_disable_cache(self):
        self._init_context()
        self.r._CleepModule__app_doc = "cached doc"

        with patch("cleep.core.CleepDoc") as cleepdoc_mock:
            cleepdoc_mock.return_value.get_command_doc.return_value = "command doc"

            result = self.r.get_documentation(no_cache=True)

            cleepdoc_mock.return_value.get_command_doc.assert_called_with(self.r.my_command)
            self.assertDictEqual(result, {"my_command": "command doc"})

    def test_check_documentation(self):
        self._init_context()

        with patch("cleep.core.CleepDoc") as cleepdoc_mock:
            cleepdoc_mock.return_value.is_command_doc_valid.return_value = "command validity"

            result = self.r.check_documentation()

            # Class attribute (unbound) is used so disk-reloaded classes validate
            # the same way as live instances.
            cleepdoc_mock.return_value.is_command_doc_valid.assert_called_with(self.r.__class__.my_command, False)
            self.assertDictEqual(result, {"my_command": "command validity"})

    def test_load_class_from_disk_for_doc_check_not_an_app(self):
        self._init_context()

        result = self.r._CleepModule__load_class_from_disk_for_doc_check()

        self.assertIs(result, DummyCleepModule)

    def test_load_class_from_disk_for_doc_check_reloads_from_disk(self):
        self._init_context()
        spec = Mock()
        fresh_module = Mock()
        fresh_module.DummyCleepModule = "fresh class"

        with (
            patch.object(DummyCleepModule, "__module__", "cleep.modules.dummy.dummy"),
            patch("inspect.getfile", return_value="/apps/dummy/dummy.pyc"),
            patch("importlib.util.spec_from_file_location", return_value=spec) as spec_mock,
            patch("importlib.util.module_from_spec", return_value=fresh_module) as module_mock,
        ):
            result = self.r._CleepModule__load_class_from_disk_for_doc_check()

        self.assertEqual(result, "fresh class")
        # .pyc is converted to source path
        self.assertEqual(spec_mock.call_args[0][1], "/apps/dummy/dummy.py")
        # Temp name stays under the app package so relative imports resolve.
        self.assertTrue(spec_mock.call_args[0][0].startswith("cleep.modules.dummy._cleep_doccheck_DummyCleepModule_"))
        module_mock.assert_called_once_with(spec)
        spec.loader.exec_module.assert_called_once_with(fresh_module)

    def test_load_class_from_disk_for_doc_check_source_path_kept(self):
        self._init_context()
        spec = Mock()

        with (
            patch.object(DummyCleepModule, "__module__", "cleep.modules.dummy"),
            patch("inspect.getfile", return_value="/apps/dummy/dummy.py"),
            patch("importlib.util.spec_from_file_location", return_value=spec) as spec_mock,
            patch("importlib.util.module_from_spec", return_value=Mock()),
        ):
            self.r._CleepModule__load_class_from_disk_for_doc_check()

        self.assertEqual(spec_mock.call_args[0][1], "/apps/dummy/dummy.py")

    def test_load_class_from_disk_for_doc_check_no_spec_falls_back(self):
        self._init_context()

        with (
            patch.object(DummyCleepModule, "__module__", "cleep.modules.dummy"),
            patch("inspect.getfile", return_value="/apps/dummy/dummy.py"),
            patch("importlib.util.spec_from_file_location", return_value=None),
        ):
            result = self.r._CleepModule__load_class_from_disk_for_doc_check()

        self.assertIs(result, DummyCleepModule)

    def test_load_class_from_disk_for_doc_check_no_loader_falls_back(self):
        self._init_context()
        spec = Mock()
        spec.loader = None

        with (
            patch.object(DummyCleepModule, "__module__", "cleep.modules.dummy"),
            patch("inspect.getfile", return_value="/apps/dummy/dummy.py"),
            patch("importlib.util.spec_from_file_location", return_value=spec),
        ):
            result = self.r._CleepModule__load_class_from_disk_for_doc_check()

        self.assertIs(result, DummyCleepModule)

    def test_load_class_from_disk_for_doc_check_exec_failure_falls_back(self):
        self._init_context()
        spec = Mock()
        spec.loader.exec_module.side_effect = Exception("Test exception")

        with (
            patch.object(DummyCleepModule, "__module__", "cleep.modules.dummy"),
            patch("inspect.getfile", return_value="/apps/dummy/dummy.py"),
            patch("importlib.util.spec_from_file_location", return_value=spec),
            patch("importlib.util.module_from_spec", return_value=Mock()),
        ):
            result = self.r._CleepModule__load_class_from_disk_for_doc_check()

        self.assertIs(result, DummyCleepModule)

    def test_check_documentation_uses_disk_class(self):
        self._init_context()
        disk_class = Mock()

        with (
            patch("cleep.core.CleepDoc") as cleepdoc_mock,
            patch.object(self.r, "_CleepModule__load_class_from_disk_for_doc_check", return_value=disk_class),
        ):
            cleepdoc_mock.return_value.is_command_doc_valid.return_value = "valid"

            result = self.r.check_documentation(with_details=True)

        cleepdoc_mock.return_value.is_command_doc_valid.assert_called_with(disk_class.my_command, True)
        self.assertDictEqual(result, {"my_command": "valid"})

    def test_send_command_advanced(self):
        self._init_context()
        resp = MessageResponse(error=False, data="response string", message="")
        self.r.send_command = Mock(return_value=resp)
        params = {"param1": "value1", "param2": 123}

        result = self.r.send_command_advanced("mycommand", "dummy", params)

        self.r.send_command.assert_called_with("mycommand", "dummy", params, 3.0)
        self.assertEqual(result, "response string")

    def test_send_command_advanced_when_error(self):
        self._init_context()
        resp = MessageResponse(error=True, data="response string", message="Fatal error")
        self.r.send_command = Mock(return_value=resp)
        self.r.logger.error = Mock()
        params = {"param1": "value1", "param2": 123}

        result = self.r.send_command_advanced("mycommand", "dummy", params)

        self.assertEqual(result, None)
        self.r.logger.error.assert_called_with(
            "Error occured executing command %s to %s: %s", "mycommand", "dummy", "Fatal error"
        )

    def test_send_command_advanced_when_error_with_raise_option(self):
        self._init_context()
        resp = MessageResponse(error=True, data="response string", message="Fatal error")
        self.r.send_command = Mock(return_value=resp)
        self.r.logger.error = Mock()
        params = {"param1": "value1", "param2": 123}

        with self.assertRaises(Exception) as cm:
            self.r.send_command_advanced("mycommand", "dummy", params, raise_exc=True)

        self.assertEqual(str(cm.exception), "Fatal error")
        self.r.logger.error.assert_called_with(
            "Error occured executing command %s to %s: %s", "mycommand", "dummy", "Fatal error"
        )


class DummyCleepRpcWrapper(CleepRpcWrapper):
    CONFIG_DIR = ""
    MODULE_VERSION = "6.6.6"
    MODULE_NAME = "dummycleeprpcwrapper"

    def __init__(self, bootstrap, debug_enabled=False, sentry_dsn=None):
        if sentry_dsn:
            setattr(self, "MODULE_SENTRY_DSN", sentry_dsn)
        CleepRpcWrapper.__init__(self, bootstrap, debug_enabled)

    def my_command(self):
        pass


class TestsCleepRpcWrapper(unittest.TestCase):

    DEFAULT_CONFIG = {
        "key": "value1",
        "list": ["list1", "list2"],
        "bool": True,
        "number": 123456,
        "dict": {
            "dict1": "value1",
        },
    }

    def setUp(self):
        TestLib()
        logging.basicConfig(level=LOG_LEVEL, format="%(asctime)s %(name)s:%(lineno)d %(levelname)s : %(message)s")

        self.r = None

    def tearDown(self):
        _stop_module(getattr(self, "r", None))

    def _init_context(self):
        self.crash_report = Mock()
        self.crash_report.is_enabled.return_value = False
        self.crash_report.get_infos.return_value = {"libsversion": {}, "product": "DummyCleep", "productversion": "0.0.0"}

        self.cleep_filesystem = Mock()
        self.events_broker = Mock()
        self.drivers = Mock()
        self.app_stop_event = Event()
        self.task_factory = TaskFactory({"app_stop_event": self.app_stop_event})
        self.app_stop_event.set()

        internal_bus = MagicMock()
        internal_bus.pull = Mock(side_effect=_pull_no_message)

        self.bootstrap = {
            "internal_bus": internal_bus,
            "module_join_event": Mock(),
            "core_join_event": Mock(),
            "drivers": self.drivers,
            "cleep_filesystem": self.cleep_filesystem,
            "execution_step": Mock(),
            "events_broker": self.events_broker,
            "crash_report": self.crash_report,
            "test_mode": False,
            "external_bus": "testbusapp",
            "task_factory": self.task_factory,
            "app_stop_event": self.app_stop_event,
        }
        sentry_dsn = "https://8ba3f328a88a44b09zf18a02xf412612@sentry.io/1356005"

        self.r = DummyCleepRpcWrapper(
            self.bootstrap,
            debug_enabled=False,
            sentry_dsn=sentry_dsn,
        )

    def test_rpcwrapper(self):
        try:
            self._init_context()
        except:
            logging.exception("Exception occured")
            self.fail("Should create CleepRpcWrapper without exception")

    def test_get_module_commands(self):
        self._init_context()

        commands = self.r.get_module_commands()
        logging.debug("Commands: %s" % commands)

        self.assertEqual(len(commands), 1)
        self.assertTrue("my_command" in commands)


class DummyCleepResources(CleepResources):
    CONFIG_DIR = ""
    MODULE_VERSION = "6.6.6"
    MODULE_NAME = "dummycleepresources"

    MODULE_RESOURCES = {
        "audio.playback": {"permanent": False},
        "audio.capture": {"permanent": False},
    }

    def __init__(self, bootstrap, debug_enabled=False, sentry_dsn=None):
        if sentry_dsn:
            setattr(self, "MODULE_SENTRY_DSN", sentry_dsn)
        CleepResources.__init__(self, bootstrap, debug_enabled)

    def my_command(self):
        pass


class DummyPermanentCleepResources(DummyCleepResources):
    MODULE_NAME = "dummypermanentresources"

    MODULE_RESOURCES = {
        "audio.playback": {"permanent": False},
        "audio.capture": {"permanent": True},
        "audio.other": None,
    }


class TestsCleepResources(unittest.TestCase):

    DEFAULT_CONFIG = {
        "key": "value1",
        "list": ["list1", "list2"],
        "bool": True,
        "number": 123456,
        "dict": {
            "dict1": "value1",
        },
    }

    def setUp(self):
        TestLib()
        logging.basicConfig(level=LOG_LEVEL, format="%(asctime)s %(name)s:%(lineno)d %(levelname)s : %(message)s")

        self.r = None

    def tearDown(self):
        _stop_module(getattr(self, "r", None))

    def _init_context(self):
        self.crash_report = Mock()
        self.crash_report.is_enabled.return_value = False
        self.crash_report.get_infos.return_value = {"libsversion": {}, "product": "DummyCleep", "productversion": "0.0.0"}

        self.cleep_filesystem = Mock()
        _attach_filesystem_scoped(self.cleep_filesystem)
        self.events_broker = Mock()
        self.drivers = Mock()

        self.critical_resources = Mock()
        self.app_stop_event = Event()
        self.task_factory = TaskFactory({"app_stop_event": self.app_stop_event})
        self.app_stop_event.set()

        internal_bus = MagicMock()
        internal_bus.pull = Mock(side_effect=_pull_no_message)

        self.bootstrap = {
            "internal_bus": internal_bus,
            "module_join_event": Mock(),
            "core_join_event": Mock(),
            "drivers": self.drivers,
            "cleep_filesystem": self.cleep_filesystem,
            "execution_step": Mock(),
            "events_broker": self.events_broker,
            "crash_report": self.crash_report,
            "test_mode": False,
            "critical_resources": self.critical_resources,
            "external_bus": "testbusapp",
            "app_stop_event": self.app_stop_event,
            "task_factory": self.task_factory,
        }
        sentry_dsn = "https://8ba3f328a88a44b09zf18a02xf412612@sentry.io/1356005"

        self.r = DummyCleepResources(
            self.bootstrap,
            debug_enabled=False,
            sentry_dsn=sentry_dsn,
        )

    def test_cleep_resources(self):
        self._init_context()
        _r = CleepResources
        _r.MODULE_NAME = "cleepresources"
        r = _r(self.bootstrap, False)

        with self.assertRaises(NotImplementedError) as cm:
            r._resource_acquired("dummy")
        self.assertEqual(str(cm.exception), 'Method "_resource_acquired" must be implemented in "CleepResources"')

        with self.assertRaises(NotImplementedError) as cm:
            r._resource_needs_to_be_released("dummy")
        self.assertEqual(str(cm.exception), 'Method "_resource_needs_to_be_released" must be implemented in "CleepResources"')

    def test_get_module_commands(self):
        self._init_context()

        commands = self.r.get_module_commands()
        logging.debug("Commands: %s" % commands)

        self.assertEqual(len(commands), 1)
        self.assertTrue("my_command" in commands)

    def test_need_resource(self):
        self._init_context()

        self.r._need_resource("audio.playback")

        self.assertTrue(self.critical_resources.acquire.called)
        session = self.critical_resources.acquire.call_args[0][0]
        self.assertEqual(session.module_name, "dummycleepresources")
        self.assertEqual(session.resource_names, ("audio.playback",))

    def test_release_resource(self):
        self._init_context()

        self.r._release_resource("audio.playback")

        self.critical_resources.release_by_module.assert_called_with("dummycleepresources", "audio.playback")

    def test_get_resources(self):
        self._init_context()

        self.r._get_resources()

        self.critical_resources.get_resources.assert_called_with()

    def test_release_resource_session(self):
        self._init_context()
        session = make_session("dummycleepresources", "audio.playback")

        result = self.r._release_resource_session(session)

        self.critical_resources.release.assert_called_once_with(session)
        self.assertEqual(result, self.critical_resources.release.return_value)

    def test_register_resources_without_permanent(self):
        self._init_context()

        register = self.critical_resources.register
        register.assert_called_once()
        self.assertEqual(register.call_args[0][0], "dummycleepresources")
        self.assertEqual(register.call_args[1]["permanent_resources"], ())
        handlers = register.call_args[0][1]
        self.assertEqual(set(handlers.keys()), {"on_granted", "on_revoke_requested", "on_revoked", "on_denied"})

    def test_register_resources_with_permanent(self):
        self._init_context()
        self.critical_resources.register.reset_mock()

        r = DummyPermanentCleepResources(self.bootstrap, debug_enabled=False)
        self.addCleanup(_stop_module, r)

        self.critical_resources.register.assert_called_once()
        self.assertEqual(self.critical_resources.register.call_args[0][0], "dummypermanentresources")
        self.assertEqual(self.critical_resources.register.call_args[1]["permanent_resources"], ("audio.capture",))

    def test_register_resources_permanent_conflict_retries_without_permanent(self):
        self._init_context()
        self.critical_resources.register.reset_mock()
        self.critical_resources.register.side_effect = [
            Exception('Resource "audio.capture" already has permanent module "other"'),
            None,
        ]

        with patch("cleep.core.CrashReport.manual_report") as manual_report:
            r = DummyPermanentCleepResources(self.bootstrap, debug_enabled=False)
        self.addCleanup(_stop_module, r)

        self.assertEqual(self.critical_resources.register.call_count, 2)
        first, second = self.critical_resources.register.call_args_list
        self.assertEqual(first[1]["permanent_resources"], ("audio.capture",))
        self.assertEqual(second[1]["permanent_resources"], ())
        self.assertEqual(second[0][0], "dummypermanentresources")
        manual_report.assert_called_once_with(
            "Critical resource permanent conflict",
            {
                "module": "dummypermanentresources",
                "permanent_resources": ["audio.capture"],
                "error": ANY,
            },
        )

    def test_register_resources_permanent_conflict_without_crash_report(self):
        self._init_context()
        r = DummyPermanentCleepResources(self.bootstrap, debug_enabled=False)
        self.addCleanup(_stop_module, r)
        r.crash_report = None
        self.critical_resources.register.reset_mock()
        self.critical_resources.register.side_effect = [Exception("already has permanent module x"), None]

        r._CleepResources__register_resources()

        self.assertEqual(self.critical_resources.register.call_count, 2)
        self.assertEqual(self.critical_resources.register.call_args_list[-1][1]["permanent_resources"], ())

    def test_register_resources_other_error_raised(self):
        self._init_context()
        self.critical_resources.register.reset_mock()
        self.critical_resources.register.side_effect = Exception("boom")

        with self.assertRaises(Exception) as cm:
            DummyPermanentCleepResources(self.bootstrap, debug_enabled=False)

        self.assertEqual(str(cm.exception), "boom")
        self.assertEqual(self.critical_resources.register.call_count, 1)

    def test_on_resource_granted(self):
        self._init_context()
        self.r._resource_acquired = Mock()
        session = make_session("dummycleepresources", ["audio.playback", "audio.capture"])

        self.r._on_resource_granted(session)

        self.assertEqual(self.r._CleepResources__resource_sessions[session.session_id], session)
        self.assertEqual(self.r._resource_acquired.call_args_list, [(("audio.playback",),), (("audio.capture",),)])

    def test_on_resource_revoke_requested(self):
        self._init_context()
        self.r._resource_needs_to_be_released = Mock()
        session = make_session("othermodule", ["audio.playback", "audio.capture"])

        self.r._on_resource_revoke_requested(session)

        self.assertEqual(
            self.r._resource_needs_to_be_released.call_args_list,
            [(("audio.playback",),), (("audio.capture",),)],
        )

    def test_on_resource_revoked(self):
        self._init_context()
        self.r._resource_needs_to_be_released = Mock()
        session = make_session("dummycleepresources", "audio.playback")
        self.r._CleepResources__resource_sessions[session.session_id] = session

        self.r._on_resource_revoked(session, forced=True)

        self.assertNotIn(session.session_id, self.r._CleepResources__resource_sessions)
        self.r._resource_needs_to_be_released.assert_called_once_with("audio.playback")

    def test_on_resource_revoked_unknown_session(self):
        self._init_context()
        self.r._resource_needs_to_be_released = Mock()
        session = make_session("dummycleepresources", "audio.playback")

        self.r._on_resource_revoked(session)

        self.r._resource_needs_to_be_released.assert_called_once_with("audio.playback")

    def test_on_resource_denied(self):
        self._init_context()
        session = make_session("dummycleepresources", "audio.playback")

        with patch.object(self.r.logger, "warning") as warn:
            self.r._on_resource_denied(session, reason="busy")

        warn.assert_called_once_with("Resource acquire denied for %s (%s)", ("audio.playback",), "busy")


class DummyCleepRenderer(CleepRenderer):
    CONFIG_DIR = ""
    MODULE_VERSION = "6.6.6"
    MODULE_NAME = "dummycleeprenderer"
    RENDERER_PROFILES = [RendererProfile]

    def __init__(self, bootstrap, debug_enabled=False, sentry_dsn=None):
        if sentry_dsn:
            setattr(self, "MODULE_SENTRY_DSN", sentry_dsn)
        CleepRenderer.__init__(self, bootstrap, debug_enabled)
        self.has_rendered = False

    def on_render(self, profile, params):
        self.has_rendered = True

    def my_command(self):
        pass


class TestsCleepRenderer(unittest.TestCase):

    DEFAULT_CONFIG = {
        "key": "value1",
        "list": ["list1", "list2"],
        "bool": True,
        "number": 123456,
        "dict": {
            "dict1": "value1",
        },
    }

    def setUp(self):
        TestLib()
        logging.basicConfig(level=LOG_LEVEL, format="%(asctime)s %(name)s:%(lineno)d %(levelname)s : %(message)s")

        self.r = None

    def tearDown(self):
        _stop_module(getattr(self, "r", None))

    def _init_context(self):
        self.crash_report = Mock()
        self.crash_report.is_enabled.return_value = False
        self.crash_report.get_infos.return_value = {"libsversion": {}, "product": "DummyCleep", "productversion": "0.0.0"}

        self.cleep_filesystem = Mock()
        _attach_filesystem_scoped(self.cleep_filesystem)
        self.events_broker = Mock()
        self.drivers = Mock()

        self.critical_resources = Mock()
        self.app_stop_event = Event()
        self.task_factory = TaskFactory({"app_stop_event": self.app_stop_event})
        self.app_stop_event.set()

        internal_bus = MagicMock()
        internal_bus.pull = Mock(side_effect=_pull_no_message)

        self.bootstrap = {
            "internal_bus": internal_bus,
            "module_join_event": Mock(),
            "core_join_event": Mock(),
            "drivers": self.drivers,
            "cleep_filesystem": self.cleep_filesystem,
            "execution_step": Mock(),
            "events_broker": self.events_broker,
            "crash_report": self.crash_report,
            "test_mode": False,
            "critical_resources": self.critical_resources,
            "external_bus": "testbusapp",
            "task_factory": self.task_factory,
            "app_stop_event": self.app_stop_event,
        }
        sentry_dsn = "https://8ba3f328a88a44b09zf18a02xf412612@sentry.io/1356005"

        self.r = DummyCleepRenderer(
            self.bootstrap,
            debug_enabled=False,
            sentry_dsn=sentry_dsn,
        )

    def test_cleep_renderer(self):
        self._init_context()
        _r = CleepRenderer
        _r.MODULE_NAME = "cleeprenderer"
        r = _r(self.bootstrap, False)

        with self.assertRaises(NotImplementedError) as cm:
            r.render("dummy", {})
        self.assertEqual(str(cm.exception), 'Method "on_render" must be implemented in "CleepRenderer"')

    def test_get_module_commands(self):
        self._init_context()

        commands = self.r.get_module_commands()
        logging.debug("Commands: %s" % commands)

        self.assertEqual(len(commands), 1)
        self.assertTrue("my_command" in commands)

    def test_get_renderer_config(self):
        self._init_context()

        renderer_config = self.r._get_renderer_config()
        logging.debug("Renderer config: %s" % renderer_config)
        self.assertTrue(isinstance(renderer_config, dict))
        self.assertTrue("profiles" in renderer_config)
        self.assertEqual(len(renderer_config), 1)
        self.assertEqual(len(self.r.profiles_types), 1)
        logging.debug("%s" % self.r.profiles_types)
        self.assertEqual(self.r.profiles_types[0], "RendererProfile")

    def test_get_renderer_config_no_member_declared(self):
        self._init_context()

        _r = CleepRenderer
        _r.MODULE_NAME = "cleeprenderer"
        original_profiles = _r.RENDERER_PROFILES
        try:
            # Class default is []; None simulates a subclass that omitted the member
            _r.RENDERER_PROFILES = None
            r = _r(self.bootstrap, False)
            with self.assertRaises(Exception) as cm:
                r._get_renderer_config()
            self.assertEqual(str(cm.exception), 'RENDERER_PROFILES is not defined in "CleepRenderer"')
        finally:
            _r.RENDERER_PROFILES = original_profiles

    def test_get_renderer_config_profiles_not_a_list(self):
        self._init_context()

        with patch.object(DummyCleepRenderer, "RENDERER_PROFILES", (RendererProfile,)):
            with self.assertRaises(Exception) as cm:
                self.r._get_renderer_config()

        self.assertEqual(str(cm.exception), 'RENDERER_PROFILES must be a list in "DummyCleepRenderer"')

    def test_render(self):
        self._init_context()
        p = RendererProfile()
        self.r._get_renderer_config()

        self.assertTrue(self.r.render(p, {}))
        self.assertTrue(self.r.has_rendered)

    def test_render_exception(self):
        self._init_context()
        p = RendererProfile()
        self.r.on_render = Mock(side_effect=Exception("Test exception"))
        self.r._get_renderer_config()

        self.assertFalse(self.r.render(p, {}))


class DummyCleepExternalBus(CleepExternalBus):
    CONFIG_DIR = ""
    MODULE_VERSION = "6.6.6"
    MODULE_NAME = "dummycleepexternalbus"
    RENDERER_PROFILES = [RendererProfile]

    def __init__(self, bootstrap, debug_enabled=False, sentry_dsn=None):
        if sentry_dsn:
            setattr(self, "MODULE_SENTRY_DSN", sentry_dsn)
        CleepExternalBus.__init__(self, bootstrap, debug_enabled)


class TestsCleepExternalBus(unittest.TestCase):

    DEFAULT_CONFIG = {
        "key": "value1",
        "list": ["list1", "list2"],
        "bool": True,
        "number": 123456,
        "dict": {
            "dict1": "value1",
        },
    }

    def setUp(self):
        TestLib()
        logging.basicConfig(level=LOG_LEVEL, format="%(asctime)s %(name)s:%(lineno)d %(levelname)s : %(message)s")

        self.r = None

    def tearDown(self):
        _stop_module(getattr(self, "r", None))

    def _init_context(self):
        self.crash_report = Mock()
        self.crash_report.is_enabled.return_value = False
        self.crash_report.get_infos.return_value = {"libsversion": {}, "product": "DummyCleep", "productversion": "0.0.0"}

        self.cleep_filesystem = Mock()
        _attach_filesystem_scoped(self.cleep_filesystem)
        self.events_broker = Mock()
        self.drivers = Mock()

        self.critical_resources = Mock()
        self.app_stop_event = Event()
        self.task_factory = TaskFactory({"app_stop_event": self.app_stop_event})
        self.app_stop_event.set()

        internal_bus = MagicMock()
        internal_bus.pull = Mock(side_effect=_pull_no_message)

        self.bootstrap = {
            "internal_bus": internal_bus,
            "module_join_event": Mock(),
            "core_join_event": Mock(),
            "drivers": self.drivers,
            "cleep_filesystem": self.cleep_filesystem,
            "execution_step": Mock(),
            "events_broker": self.events_broker,
            "crash_report": self.crash_report,
            "test_mode": False,
            "critical_resources": self.critical_resources,
            "external_bus": "testbusapp",
            "app_stop_event": self.app_stop_event,
            "task_factory": self.task_factory,
        }
        sentry_dsn = "https://8ba3f328a88a44b09zf18a02xf412612@sentry.io/1356005"

        self.c = DummyCleepExternalBus(
            self.bootstrap,
            debug_enabled=False,
            sentry_dsn=sentry_dsn,
        )

    def test_init(self):
        self._init_context()

        self.assertEqual(self.c._external_bus_name, "testbusapp")

    def test_send_command_to_peer(self):
        self._init_context()
        manual_response = Mock()
        self.c._send_command_to_peer = Mock()

        self.c.send_command_to_peer("command", "app", "123-456-789", {"param": "value"}, manual_response=manual_response)

        self.c._send_command_to_peer.assert_called_with("command", "app", "123-456-789", {"param": "value"}, 5.0, manual_response)

    def test_send_command_to_peer_not_implemented(self):
        self._init_context()

        with self.assertRaises(NotImplementedError) as cm:
            self.c.send_command_to_peer("command", "app", "123-456-789", {"param": "value"})
        self.assertEqual(str(cm.exception), '_send_command_to_peer function must be implemented in "DummyCleepExternalBus"')

    def test_send_event_to_peer(self):
        self._init_context()
        self.c._send_event_to_peer = Mock()

        self.c.send_event_to_peer("my.dummy.event", "123-456-789", {"param": "value"})

        self.c._send_event_to_peer.assert_called_with("my.dummy.event", "123-456-789", {"param": "value"})

    def test_send_event_to_peer_not_implemented(self):
        self._init_context()

        with self.assertRaises(NotImplementedError) as cm:
            self.c.send_event_to_peer("my.dummy.event", "123-456-789", {"param": "value"})
        self.assertEqual(str(cm.exception), '_send_event_to_peer function must be implemented in "DummyCleepExternalBus"')

    def test_get_peer_device_info(self):
        self._init_context()
        self.c.get_device_uuid = Mock(return_value="11111111-2222-3333-4444-555555555555")
        self.c.send_command = Mock(
            side_effect=[
                MessageResponse(error=False, data=True),
                MessageResponse(error=False, data={"ngrok": "https://dummy.ngrok.app"}),
            ]
        )

        info = self.c._get_peer_device_info()

        self.assertEqual(
            info,
            {
                "uuid": "11111111-2222-3333-4444-555555555555",
                "auth": True,
                "remoteaccess": {"ngrok": "https://dummy.ngrok.app"},
            },
        )
        self.c.send_command.assert_any_call("get_auth_enabled", "inventory", timeout=self.c.PEER_DEVICE_INFO_TIMEOUT)
        self.c.send_command.assert_any_call("get_remote_access_urls", "inventory", timeout=self.c.PEER_DEVICE_INFO_TIMEOUT)

    def test_get_peer_device_info_defaults_on_error(self):
        self._init_context()
        self.c.get_device_uuid = Mock(return_value=None)
        self.c.send_command = Mock(side_effect=Exception("Test exception"))

        info = self.c._get_peer_device_info()

        self.assertEqual(info, {"uuid": None, "auth": False, "remoteaccess": {}})


class DummyCleepRemoteAccessModule(CleepRemoteAccessModule):
    CONFIG_DIR = ""
    MODULE_VERSION = "6.6.6"
    MODULE_NAME = "dummycleepremoteaccess"

    def __init__(self, bootstrap, debug_enabled=False, sentry_dsn=None):
        if sentry_dsn:
            setattr(self, "MODULE_SENTRY_DSN", sentry_dsn)
        CleepRemoteAccessModule.__init__(self, bootstrap, debug_enabled)

    def get_remote_url_refresh(self):
        return None


class TestsCleepRemoteAccessModule(unittest.TestCase):

    def setUp(self):
        TestLib()
        logging.basicConfig(level=LOG_LEVEL, format="%(asctime)s %(name)s:%(lineno)d %(levelname)s : %(message)s")
        self.r = None

    def tearDown(self):
        _stop_module(getattr(self, "r", None))

    def _init_context(self):
        self.crash_report = Mock()
        self.crash_report.is_enabled.return_value = False
        self.crash_report.get_infos.return_value = {"libsversion": {}, "product": "DummyCleep", "productversion": "0.0.0"}
        self.app_stop_event = Event()
        self.task_factory = TaskFactory({"app_stop_event": self.app_stop_event})
        self.app_stop_event.set()
        internal_bus = MagicMock()
        internal_bus.pull = Mock(side_effect=_pull_no_message)
        self.bootstrap = {
            "internal_bus": internal_bus,
            "module_join_event": Mock(),
            "core_join_event": Mock(),
            "drivers": Mock(),
            "cleep_filesystem": _attach_filesystem_scoped(Mock()),
            "execution_step": Mock(),
            "events_broker": Mock(),
            "crash_report": self.crash_report,
            "test_mode": False,
            "critical_resources": Mock(),
            "external_bus": "testbusapp",
            "app_stop_event": self.app_stop_event,
            "task_factory": self.task_factory,
        }
        self.r = DummyCleepRemoteAccessModule(self.bootstrap, debug_enabled=False)

    def test_get_remote_url_refresh_default_none(self):
        self._init_context()

        self.assertIsNone(self.r.get_remote_url_refresh())

    def test_init_ensures_gateway_token_key_when_config_file(self):
        self._init_context()
        self.bootstrap["cleep_filesystem"].read_json.return_value = {}

        class DummyConfiguredRemoteAccess(DummyCleepRemoteAccessModule):
            MODULE_CONFIG_FILE = "test.conf"
            DEFAULT_CONFIG = {}

        with patch.object(CleepRemoteAccessModule, "_ensure_config_keys") as ensure_mock:
            r = DummyConfiguredRemoteAccess(self.bootstrap, debug_enabled=False)
        self.addCleanup(_stop_module, r)

        ensure_mock.assert_called_once_with({"gatewaytoken": None})

    def test_init_skips_gateway_token_key_without_config_file(self):
        with patch.object(CleepRemoteAccessModule, "_ensure_config_keys") as ensure_mock:
            self._init_context()

        ensure_mock.assert_not_called()

    def test_get_gateway_access_without_config_returns_none(self):
        # Dummy has no config file / gatewaytoken field
        self._init_context()
        self.assertIsNone(self.r.get_gateway_access())

    def test_get_gateway_peers_empty_without_cleepbus(self):
        self._init_context()
        self.r.get_device_uuid = Mock(return_value="11111111-2222-3333-4444-555555555555")
        self.r.send_command = Mock(return_value=MessageResponse(error=True, data=None, message="err"))
        self.assertEqual(self.r.get_gateway_peers(), [])

    def test_get_published_public_url_tracks_register(self):
        self._init_context()
        self.assertIsNone(self.r.get_published_public_url())
        urls = {"dummycleepremoteaccess": "http://remote.url"}
        resp = MessageResponse(
            error=False,
            data={"urls": urls, "changed": True},
            message="",
        )
        self.r.send_command = Mock(return_value=resp)
        self.r.get_gateway_peers = Mock(return_value=[])
        self.r.remote_access_update_event = Mock()

        self.assertTrue(self.r.register_remote_access_url("http://remote.url"))
        self.assertEqual(self.r.get_published_public_url(), "http://remote.url")

        resp2 = MessageResponse(
            error=False,
            data={"urls": {}, "changed": True},
            message="",
        )
        self.r.send_command = Mock(return_value=resp2)
        self.assertTrue(self.r.unregister_remote_access_url())
        self.assertIsNone(self.r.get_published_public_url())

    def test_get_remote_url_refresh_must_be_implemented(self):
        class IncompleteRemoteAccess(CleepRemoteAccessModule):
            CONFIG_DIR = ""
            MODULE_VERSION = "0.0.0"
            MODULE_NAME = "incomplete"

            def __init__(self, bootstrap):
                CleepRemoteAccessModule.__init__(self, bootstrap, False)

        self.crash_report = Mock()
        self.crash_report.is_enabled.return_value = False
        self.crash_report.get_infos.return_value = {"libsversion": {}, "product": "DummyCleep", "productversion": "0.0.0"}
        self.app_stop_event = Event()
        self.task_factory = TaskFactory({"app_stop_event": self.app_stop_event})
        self.app_stop_event.set()
        internal_bus = MagicMock()
        internal_bus.pull = Mock(side_effect=_pull_no_message)
        bootstrap = {
            "internal_bus": internal_bus,
            "module_join_event": Mock(),
            "core_join_event": Mock(),
            "drivers": Mock(),
            "cleep_filesystem": _attach_filesystem_scoped(Mock()),
            "execution_step": Mock(),
            "events_broker": Mock(),
            "crash_report": self.crash_report,
            "test_mode": False,
            "critical_resources": Mock(),
            "external_bus": "testbusapp",
            "app_stop_event": self.app_stop_event,
            "task_factory": self.task_factory,
        }
        module = IncompleteRemoteAccess(bootstrap)

        with self.assertRaises(NotImplementedError):
            module.get_remote_url_refresh()

    def test_register_remote_access_url(self):
        self._init_context()
        urls = {"dummycleepremoteaccess": "http://remote.url"}
        peers = [{"uuid": "peer-1", "hostname": "pi", "online": True}]
        resp = MessageResponse(
            error=False,
            data={"urls": urls, "changed": True},
            message="",
        )
        self.r.send_command = Mock(return_value=resp)
        self.r.get_gateway_peers = Mock(return_value=peers)
        self.r.remote_access_update_event = Mock()

        res = self.r.register_remote_access_url("http://remote.url")

        self.assertTrue(res)
        self.r.send_command.assert_called_with(
            "register_remote_access_url",
            "inventory",
            {
                "url": "http://remote.url",
            },
        )
        self.r.remote_access_update_event.send.assert_called_once_with(params={"urls": urls, "peers": peers})

    def test_register_remote_access_url_unchanged_skips_event(self):
        self._init_context()
        urls = {"dummycleepremoteaccess": "http://remote.url"}
        resp = MessageResponse(
            error=False,
            data={"urls": urls, "changed": False},
            message="",
        )
        self.r.send_command = Mock(return_value=resp)
        self.r.remote_access_update_event = Mock()

        res = self.r.register_remote_access_url("http://remote.url")

        self.assertTrue(res)
        self.assertFalse(self.r.remote_access_update_event.send.called)

    def test_register_remote_access_url_failure(self):
        self._init_context()
        resp = MessageResponse(error=True, data="response string", message="error")
        self.r.send_command = Mock(return_value=resp)
        self.r.remote_access_update_event = Mock()

        res = self.r.register_remote_access_url("http://remote.url")

        self.assertFalse(res)
        self.assertFalse(self.r.remote_access_update_event.send.called)

    def test_register_remote_access_url_exception(self):
        self._init_context()
        self.r.crash_report = self.crash_report
        self.r.send_command = Mock(side_effect=Exception("Test exception"))
        self.r.remote_access_update_event = Mock()

        res = self.r.register_remote_access_url("http://remote.url")

        self.assertFalse(res)
        self.crash_report.report_exception.assert_called()
        self.assertFalse(self.r.remote_access_update_event.send.called)

    def test_unregister_remote_access_url(self):
        self._init_context()
        peers = [{"uuid": "peer-1", "hostname": "pi", "online": True}]
        resp = MessageResponse(
            error=False,
            data={"urls": {}, "changed": True},
            message="",
        )
        self.r.send_command = Mock(return_value=resp)
        self.r.get_gateway_peers = Mock(return_value=peers)
        self.r.remote_access_update_event = Mock()

        res = self.r.unregister_remote_access_url()

        self.assertTrue(res)
        self.r.send_command.assert_called_with(
            "unregister_remote_access_url",
            "inventory",
        )
        self.r.remote_access_update_event.send.assert_called_once_with(params={"urls": {}, "peers": peers})

    def test_unregister_remote_access_url_unchanged_skips_event(self):
        self._init_context()
        resp = MessageResponse(
            error=False,
            data={"urls": {}, "changed": False},
            message="",
        )
        self.r.send_command = Mock(return_value=resp)
        self.r.remote_access_update_event = Mock()

        res = self.r.unregister_remote_access_url()

        self.assertTrue(res)
        self.assertFalse(self.r.remote_access_update_event.send.called)

    def test_unregister_remote_access_url_failure(self):
        self._init_context()
        resp = MessageResponse(error=True, data="response string", message="error")
        self.r.send_command = Mock(return_value=resp)
        self.r.remote_access_update_event = Mock()

        res = self.r.unregister_remote_access_url()

        self.assertFalse(res)
        self.assertFalse(self.r.remote_access_update_event.send.called)

    def test_unregister_remote_access_url_exception(self):
        self._init_context()
        self.r.crash_report = self.crash_report
        self.r.send_command = Mock(side_effect=Exception("Test exception"))
        self.r.remote_access_update_event = Mock()

        res = self.r.unregister_remote_access_url()

        self.assertFalse(res)
        self.crash_report.report_exception.assert_called()
        self.assertFalse(self.r.remote_access_update_event.send.called)

    def test_get_device_uuid(self):
        self._init_context()
        with patch("cleep.core.CleepConf") as cleep_conf_mock:
            cleep_conf_mock.return_value.get_device_uuid.return_value = "uuid-1234"

            self.assertEqual(self.r.get_device_uuid(), "uuid-1234")

        cleep_conf_mock.assert_called_once_with(self.r.cleep_filesystem)

    def test_gateway_token_generated_and_persisted(self):
        self._init_context()
        self.r._has_config_field = Mock(return_value=True)
        self.r._get_config_field = Mock(return_value=None)
        self.r._set_config_field = Mock(return_value=True)

        access = self.r.get_gateway_access()

        token = self.r._set_config_field.call_args[0][1]
        self.assertTrue(token)
        self.r._set_config_field.assert_called_once_with("gatewaytoken", token)
        self.assertEqual(
            access,
            {
                "token": token,
                "header_auth": "X-Cleep-Gateway-Auth",
                "header_target": "X-Cleep-Gateway-Target",
                "peers_path": "/gw/_peers",
            },
        )

    def test_gateway_token_returned_when_already_set(self):
        self._init_context()
        self.r._has_config_field = Mock(return_value=True)
        self.r._get_config_field = Mock(return_value="existing-token")
        self.r._set_config_field = Mock()

        self.assertEqual(self.r.get_gateway_access()["token"], "existing-token")
        self.assertFalse(self.r._set_config_field.called)

    def test_gateway_token_persist_failure(self):
        self._init_context()
        self.r._has_config_field = Mock(return_value=True)
        self.r._get_config_field = Mock(return_value=None)
        self.r._set_config_field = Mock(return_value=False)

        self.assertIsNone(self.r.get_gateway_access())

    def test_list_gateway_peers_filters_and_normalizes(self):
        self._init_context()
        self.r.get_device_uuid = Mock(return_value="self-uuid")
        peers_data = {
            "good-uuid": {
                "hostname": "pi",
                "ip": "192.168.1.10",
                "port": 80,
                "ssl": 1,
                "auth": 0,
                "online": True,
            },
            "desktop-uuid": {"hostname": "desktop", "cleepdesktop": True},
            "self-uuid": {"hostname": "me"},
            "garbage-uuid": "not-a-dict",
        }
        self.r.send_command = Mock(return_value=MessageResponse(error=False, data=peers_data, message=""))

        peers = self.r._list_gateway_peers()

        self.r.send_command.assert_called_once_with("get_peers", "cleepbus")
        self.assertEqual(
            peers,
            [
                {
                    "uuid": "good-uuid",
                    "hostname": "pi",
                    "ip": "192.168.1.10",
                    "port": 80,
                    "ssl": True,
                    "auth": False,
                    "online": True,
                    "cleepdesktop": False,
                }
            ],
        )

    def test_list_gateway_peers_without_self_uuid_keeps_all_peers(self):
        self._init_context()
        self.r.get_device_uuid = Mock(return_value=None)
        self.r.send_command = Mock(return_value=MessageResponse(error=False, data={"self-uuid": {"hostname": "me"}}, message=""))

        self.assertEqual(len(self.r._list_gateway_peers()), 1)

    def test_list_gateway_peers_bad_responses(self):
        self._init_context()
        self.r.get_device_uuid = Mock(return_value="self-uuid")
        for resp in (
            None,
            MessageResponse(error=True, data=None, message="err"),
            MessageResponse(error=False, data=["not", "a", "dict"], message=""),
        ):
            self.r.send_command = Mock(return_value=resp)
            self.assertEqual(self.r._list_gateway_peers(), [])

    def test_setup_lan_gateway_registers_handler_once(self):
        self._init_context()
        self.r._has_config_field = Mock(return_value=True)
        self.r._get_config_field = Mock(return_value="tok")
        self.r.get_device_uuid = Mock(return_value="self-uuid")
        handler = Mock()
        with (
            patch("cleep.libs.internals.gateway_proxy.build_gateway_handler", return_value=handler) as build,
            patch("cleep.rpcserver.register_gateway_handler") as register,
        ):
            self.r._setup_lan_gateway()
            self.r._setup_lan_gateway()

        build.assert_called_once()
        register.assert_called_once_with(handler)
        kwargs = build.call_args[1]
        self.assertEqual(kwargs["auth_header"], "X-Cleep-Gateway-Auth")
        self.assertEqual(kwargs["target_header"], "X-Cleep-Gateway-Target")
        self.assertEqual(kwargs["peers_path"], "/gw/_peers")
        self.assertEqual(kwargs["get_token"](), "tok")
        self.assertEqual(kwargs["get_self_uuid"](), "self-uuid")
        self.assertIs(kwargs["logger"], self.r.logger)
        self.assertFalse(kwargs["is_tunnel_open"]())
        self.r._CleepRemoteAccessModule__published_public_url = "http://remote.url"
        self.assertTrue(kwargs["is_tunnel_open"]())

    def test_setup_lan_gateway_token_missing(self):
        self._init_context()
        self.r._has_config_field = Mock(return_value=False)
        with (
            patch("cleep.libs.internals.gateway_proxy.build_gateway_handler") as build,
            patch("cleep.rpcserver.register_gateway_handler"),
        ):
            self.r._setup_lan_gateway()

        self.assertIsNone(build.call_args[1]["get_token"]())

    def test_teardown_lan_gateway_unregisters_handler(self):
        self._init_context()
        self.r._has_config_field = Mock(return_value=True)
        self.r._get_config_field = Mock(return_value="tok")
        handler = Mock()
        with (
            patch("cleep.libs.internals.gateway_proxy.build_gateway_handler", return_value=handler),
            patch("cleep.rpcserver.register_gateway_handler"),
            patch("cleep.rpcserver.unregister_gateway_handler") as unregister,
        ):
            self.r._setup_lan_gateway()
            self.r._teardown_lan_gateway()
            self.r._teardown_lan_gateway()

        unregister.assert_called_once_with(handler)

    def test_teardown_lan_gateway_without_setup_is_noop(self):
        self._init_context()
        with patch("cleep.rpcserver.unregister_gateway_handler") as unregister:
            self.r._teardown_lan_gateway()

        self.assertFalse(unregister.called)

    def test_on_stop_tears_down_gateway(self):
        self._init_context()
        self.r._teardown_lan_gateway = Mock()

        self.r._on_stop()

        self.r._teardown_lan_gateway.assert_called_once_with()

    def test_register_remote_access_url_payload_none(self):
        self._init_context()
        self.r.send_command = Mock(return_value=MessageResponse(error=False, data=None, message=""))
        self.r.get_gateway_peers = Mock(return_value=[])
        self.r.remote_access_update_event = Mock()

        self.assertTrue(self.r.register_remote_access_url("http://remote.url"))

        self.r.remote_access_update_event.send.assert_called_once_with(params={"urls": {}, "peers": []})

    def test_register_remote_access_url_payload_bad_urls_type(self):
        self._init_context()
        self.r.send_command = Mock(return_value=MessageResponse(error=False, data={"urls": ["bad"], "changed": True}, message=""))
        self.r.get_gateway_peers = Mock(return_value=[])
        self.r.remote_access_update_event = Mock()

        self.assertTrue(self.r.register_remote_access_url("http://remote.url"))

        self.r.remote_access_update_event.send.assert_called_once_with(params={"urls": {}, "peers": []})

    def test_register_remote_access_url_payload_bare_map(self):
        self._init_context()
        bare = {"dummycleepremoteaccess": "http://remote.url"}
        self.r.send_command = Mock(return_value=MessageResponse(error=False, data=bare, message=""))
        self.r.get_gateway_peers = Mock(return_value=[])
        self.r.remote_access_update_event = Mock()

        self.assertTrue(self.r.register_remote_access_url("http://remote.url"))

        self.r.remote_access_update_event.send.assert_called_once_with(params={"urls": bare, "peers": []})

    def test_register_remote_access_url_peers_none_omitted(self):
        self._init_context()
        self.r.send_command = Mock(
            return_value=MessageResponse(error=False, data={"urls": {"a": "b"}, "changed": True}, message="")
        )
        self.r.get_gateway_peers = Mock(return_value=None)
        self.r.remote_access_update_event = Mock()

        self.assertTrue(self.r.register_remote_access_url("http://remote.url"))

        self.r.remote_access_update_event.send.assert_called_once_with(params={"urls": {"a": "b"}})

    def test_register_remote_access_url_peers_failure_still_sends_event(self):
        self._init_context()
        self.r.send_command = Mock(
            return_value=MessageResponse(error=False, data={"urls": {"a": "b"}, "changed": True}, message="")
        )
        self.r.get_gateway_peers = Mock(side_effect=Exception("peers boom"))
        self.r.remote_access_update_event = Mock()

        self.assertTrue(self.r.register_remote_access_url("http://remote.url"))

        self.r.remote_access_update_event.send.assert_called_once_with(params={"urls": {"a": "b"}})

    def test_register_remote_access_url_event_send_failure_still_true(self):
        self._init_context()
        self.r.send_command = Mock(
            return_value=MessageResponse(error=False, data={"urls": {"a": "b"}, "changed": True}, message="")
        )
        self.r.get_gateway_peers = Mock(return_value=[])
        self.r.remote_access_update_event = Mock()
        self.r.remote_access_update_event.send.side_effect = Exception("send boom")

        self.assertTrue(self.r.register_remote_access_url("http://remote.url"))
        self.assertEqual(self.r.get_published_public_url(), "http://remote.url")
        self.assertFalse(self.crash_report.report_exception.called)
