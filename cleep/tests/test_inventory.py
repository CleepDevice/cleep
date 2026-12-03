#!/usr/bin/env python
# -*- coding: utf-8 -*-

import io
import logging
import os
import shutil
import sys
import tempfile
import time
import unittest
import warnings
from threading import Event
from types import ModuleType
from unittest.mock import Mock, patch

from cleep.exception import InvalidParameter
from cleep.inventory import Inventory, resolve_app_filename
from cleep.libs.internals.taskfactory import TaskFactory
from cleep.libs.tests.common import get_log_level
from cleep.libs.tests.lib import TestLib

LOG_LEVEL = get_log_level()

warnings.filterwarnings("ignore", message="No source for code:")


class InventoryTests(unittest.TestCase):

    _ORIGINAL_IMPORT_PATH = Inventory.PYTHON_CLEEP_IMPORT_PATH
    _ORIGINAL_MODULES_PATH = Inventory.PYTHON_CLEEP_MODULES_PATH
    _ORIGINAL_SYNC_TIMEOUT = Inventory.MODULES_SYNC_TIMEOUT

    MODULE = """
from cleep.core import CleepModule, CleepRpcWrapper, CleepRenderer, CleepExternalBus

class %(module_name)s(%(inherit)s):
    MODULE_AUTHOR = 'Cleep'
    MODULE_VERSION = '0.0.0'
    MODULE_CATEGORY = 'APPLICATION'
    MODULE_DEPS = %(module_deps)s
    MODULE_DESCRIPTION = 'desc'
    MODULE_LONGDESCRIPTION = 'long desc'
    MODULE_TAGS = ['tag']
    MODULE_COUNTRY = None

    RENDERER_PROFILES = []

    MODULE_CONFIG_FILE = '%(module_name)s.json'
    DEFAULT_CONFIG = {
        'name': '%(module_name)s',
        'prop': 666,
    }

    def __init__(self, bootstrap, debug_enabled):
        %(inherit)s.__init__(self, bootstrap, debug_enabled)
        self.exception = %(exception)s
        %(startup_error)s

    def is_debug_enabled(self):
        if self.exception:
            raise Exception('Test exception')
        return self.debug_enabled

    def _protected(self):
        pass

    def __private(self):
        pass

    def dummy(self):
        \"\"\"
        dummy description
        \"\"\"
        pass

    def _wrap_request(self, route, request):
        if self.exception:
            raise Exception('Test exception')
        self.logger.info('--> Request wrapped for route "'+route+'" and request "'+str(request)+'"')

    def get_module_devices(self):
        if self.exception:
            raise Exception('Test exception')
        return {
            '123-456-789': {}
        }

    def get_module_config(self):
        if self.exception:
            raise Exception('Test exception')
        return self.DEFAULT_CONFIG
    """

    def setUp(self):
        TestLib()
        logging.basicConfig(level=LOG_LEVEL, format="%(asctime)s %(name)s:%(lineno)d %(levelname)s : %(message)s")
        self.i = None

    def _modules_dir(self):
        # Must match Inventory.PYTHON_CLEEP_MODULES_PATH relative to inventory.py
        # (cleep/tests/modules), independent of pytest cwd (repo root).
        return os.path.join(os.path.dirname(__file__), "modules")

    def tearDown(self):
        if self.i:
            self.i.unload_modules()
            del self.i
        # del sys.modules['modules']
        for to_unload in [mod for mod in sys.modules if mod.startswith("modules")]:
            del sys.modules[to_unload]
        modules_dir = self._modules_dir()
        if os.path.exists(modules_dir):
            shutil.rmtree(modules_dir)
        tests_dir = os.path.dirname(__file__)
        if tests_dir in sys.path:
            sys.path.remove(tests_dir)
        Inventory.PYTHON_CLEEP_IMPORT_PATH = self._ORIGINAL_IMPORT_PATH
        Inventory.PYTHON_CLEEP_MODULES_PATH = self._ORIGINAL_MODULES_PATH
        Inventory.MODULES_SYNC_TIMEOUT = self._ORIGINAL_SYNC_TIMEOUT

    def _init_context(
        self,
        debug_enabled=False,
        configured_modules=[],
        debug_modules=[],
        mod1_deps=[],
        mod2_deps=[],
        mod3_deps=[],
        mod1_exception=False,
        mod2_exception=False,
        mod3_exception=False,
        mod1_inherit="CleepModule",
        mod2_inherit="CleepModule",
        mod3_inherit="CleepModule",
        mod1_startup_error="",
        core_join_event=None,
    ):
        modules_dir = self._modules_dir()
        if os.path.exists(modules_dir):
            shutil.rmtree(modules_dir)
        os.mkdir(modules_dir)
        # Import path 'modules.*' resolves from cleep/tests/ regardless of cwd
        tests_dir = os.path.dirname(__file__)
        if tests_dir not in sys.path:
            sys.path.insert(0, tests_dir)
        with io.open(os.path.join(modules_dir, "__init__.py"), "w") as fd:
            fd.write("")
        # module1
        os.mkdir(os.path.join(modules_dir, "module1"))
        with io.open(os.path.join(modules_dir, "module1", "module1.py"), "w") as fd:
            fd.write(
                self.MODULE
                % {
                    "module_name": "Module1",
                    "module_deps": mod1_deps,
                    "exception": mod1_exception,
                    "inherit": mod1_inherit,
                    "startup_error": mod1_startup_error,
                }
            )
        with io.open(os.path.join(modules_dir, "module1", "__init__.py"), "w") as fd:
            fd.write("")
        # module2
        os.mkdir(os.path.join(modules_dir, "module2"))
        with io.open(os.path.join(modules_dir, "module2", "module2.py"), "w") as fd:
            fd.write(
                self.MODULE
                % {
                    "module_name": "Module2",
                    "module_deps": mod2_deps,
                    "exception": mod2_exception,
                    "inherit": mod2_inherit,
                    "startup_error": "",
                }
            )
        with io.open(os.path.join(modules_dir, "module2", "__init__.py"), "w") as fd:
            fd.write("")
        # module3
        os.mkdir(os.path.join(modules_dir, "module3"))
        with io.open(os.path.join(modules_dir, "module3", "module3.py"), "w") as fd:
            fd.write(
                self.MODULE
                % {
                    "module_name": "Module3",
                    "module_deps": mod3_deps,
                    "exception": mod3_exception,
                    "inherit": mod3_inherit,
                    "startup_error": "",
                }
            )
        with io.open(os.path.join(modules_dir, "module3", "__init__.py"), "w") as fd:
            fd.write("")

        self.rpcserver = Mock()
        self.rpcserver.is_debug_enabled.return_value = True
        self.cleep_filesystem = Mock()
        self.events_broker = Mock()
        self.events_broker.get_modules_events.return_value = {
            "module1": ["event1"],
            "module2": [],
            "module3": ["event3"],
            "module4": ["event4"],
        }
        self.drivers = Mock()
        self.crash_report = Mock()
        self.formatters_broker = Mock()

        def side_effect(*args, **kwargs):
            time.sleep(3.0)

        self.internal_bus = Mock()
        self.internal_bus.pull.side_effect = side_effect

        self.app_stop_event = Event()
        self.task_factory = TaskFactory({"app_stop_event": self.app_stop_event})
        self.app_stop_event.set()

        self.bootstrap = {
            "internal_bus": self.internal_bus,
            "module_join_event": Mock(),
            "core_join_event": core_join_event if core_join_event else Mock(),
            "drivers": self.drivers,
            "cleep_filesystem": self.cleep_filesystem,
            "execution_step": Mock(),
            "events_broker": self.events_broker,
            "crash_report": self.crash_report,
            "test_mode": False,
            "formatters_broker": self.formatters_broker,
            "external_bus": "testbusapp",
            "app_stop_event": self.app_stop_event,
            "task_factory": self.task_factory,
        }

        debug_config = {
            "trace_enabled": False,
            "debug_modules": debug_modules,
        }
        self.i = Inventory(self.bootstrap, self.rpcserver, debug_enabled, configured_modules, debug_config=debug_config)
        Inventory.PYTHON_CLEEP_IMPORT_PATH = "modules."
        Inventory.PYTHON_CLEEP_MODULES_PATH = "tests/modules"
        Inventory.MODULES_SYNC_TIMEOUT = 2.0
        # Deterministic market: all fixture apps are catalog apps unless a test overrides
        self.i._market_module_names = Mock(return_value={"module1", "module2", "module3", "module4"})

    @patch("cleep.inventory.CORE_MODULES", [])
    def test_load_modules(self):
        self._init_context(configured_modules=["module1", "module2"])

        # we use _configure instead of "self.i._load_modules()" just to cover this function
        self.i._configure()
        logging.debug("Modules: %s" % self.i.modules)

        self.assertEqual(len(self.i.modules), 3)
        self.assertTrue("module1" in self.i.modules)
        self.assertTrue("module2" in self.i.modules)
        self.assertTrue("module3" in self.i.modules)

        # check modules.json module content
        self.assertTrue("core" in self.i.modules["module1"])
        self.assertTrue("description" in self.i.modules["module1"])
        self.assertEqual(self.i.modules["module1"]["description"], "desc")
        self.assertTrue("tags" in self.i.modules["module1"])
        self.assertTrue(len(self.i.modules["module1"]["tags"]), 1)
        self.assertTrue(self.i.modules["module1"]["tags"][0], "tag")
        self.assertTrue("library" in self.i.modules["module1"])
        self.assertTrue("installed" in self.i.modules["module1"])
        self.assertTrue("urls" in self.i.modules["module1"])
        self.assertTrue("screenshots" in self.i.modules["module1"])
        self.assertTrue("loadedby" in self.i.modules["module1"])
        self.assertTrue("category" in self.i.modules["module1"])
        self.assertTrue("name" in self.i.modules["module1"])
        self.assertTrue("author" in self.i.modules["module1"])
        self.assertTrue("country" in self.i.modules["module1"])
        self.assertTrue("version" in self.i.modules["module1"])
        self.assertEqual(self.i.modules["module1"]["version"], "0.0.0")
        self.assertTrue("deps" in self.i.modules["module1"])
        self.assertTrue("local" in self.i.modules["module1"])

        # check unloaded local module content
        self.assertTrue("core" in self.i.modules["module3"])
        self.assertFalse("description" in self.i.modules["module3"])
        self.assertFalse("tags" in self.i.modules["module3"])
        self.assertTrue("library" in self.i.modules["module3"])
        self.assertTrue("installed" in self.i.modules["module3"])
        self.assertFalse("urls" in self.i.modules["module3"])
        # self.assertTrue('screenshots' in self.i.modules['module3'])
        self.assertTrue("loadedby" in self.i.modules["module3"])
        self.assertFalse("category" in self.i.modules["module3"])
        self.assertTrue("name" in self.i.modules["module3"])
        self.assertFalse("author" in self.i.modules["module3"])
        self.assertFalse("country" in self.i.modules["module3"])
        self.assertTrue("version" in self.i.modules["module3"])
        self.assertTrue("deps" in self.i.modules["module3"])
        self.assertTrue("local" in self.i.modules["module3"])

    @patch("cleep.inventory.CORE_MODULES", [])
    def test_load_modules_with_cleeprenderer_module(self):
        self._init_context(configured_modules=["module1", "module2"], mod1_inherit="CleepRenderer")

        self.i._load_modules()
        logging.debug("Modules: %s" % self.i.modules)

        self.assertEqual(len(self.i.modules), 3)
        self.assertTrue("module1" in self.i.modules)
        self.assertTrue("module2" in self.i.modules)
        self.assertTrue("module3" in self.i.modules)

    @patch("cleep.inventory.CORE_MODULES", [])
    def test_load_modules_with_cleepexternalbus_module(self):
        self._init_context(configured_modules=["module1", "module2"], mod1_inherit="CleepExternalBus")

        self.i._load_modules()
        logging.debug("Modules: %s" % self.i.modules)

        self.assertEqual(len(self.i.modules), 3)
        self.assertTrue("module1" in self.i.modules)
        self.assertTrue("module2" in self.i.modules)
        self.assertTrue("module3" in self.i.modules)

        self.assertEqual(self.bootstrap["external_bus"], "module1")

    @patch("cleep.inventory.CORE_MODULES", [])
    def test_load_modules_with_rpcwrapper_module(self):
        self._init_context(configured_modules=["module1", "module2"], mod1_inherit="CleepRpcWrapper")

        self.i._load_modules()
        logging.debug("Modules: %s" % self.i.modules)

        self.assertEqual(len(self.i.modules), 3)
        self.assertTrue("module1" in self.i.modules)
        self.assertTrue("module2" in self.i.modules)
        self.assertTrue("module3" in self.i.modules)

    @patch("cleep.inventory.CORE_MODULES", [])
    def test_load_modules_with_unknown_module(self):
        self._init_context(configured_modules=["module1", "dummy"])

        self.i._load_modules()
        logging.debug("Modules: %s" % self.i.modules)

        self.assertTrue(self.i.is_module_loaded("module1"))
        self.assertFalse(self.i.is_module_loaded("module2"))
        self.assertFalse(self.i.is_module_loaded("module3"))

    @patch("cleep.inventory.CORE_MODULES", [])
    def test_load_modules_with_deps(self):
        self._init_context(mod1_deps=["module2"], configured_modules=["module1"])

        self.i._load_modules()
        logging.debug("Modules: %s" % self.i.modules)

        self.assertFalse(self.i.modules["module1"]["library"])
        self.assertTrue(self.i.modules["module2"]["library"])
        self.assertTrue(self.i.is_module_loaded("module1"))
        self.assertTrue(self.i.is_module_loaded("module2"))
        self.assertFalse(self.i.is_module_loaded("module3"))

    @patch("cleep.inventory.CORE_MODULES", [])
    def test_load_modules_with_unknown_dep(self):
        self._init_context(configured_modules=["module1"], mod1_deps=["dummy"])

        self.i._load_modules()
        logging.debug("Modules: %s" % self.i.modules)

        self.assertFalse(self.i.is_module_loaded("module1"))
        self.assertFalse(self.i.is_module_loaded("module2"))
        self.assertFalse(self.i.is_module_loaded("module3"))

    @patch("cleep.inventory.CORE_MODULES", [])
    def test_load_modules_with_circular_deps(self):
        self._init_context(mod1_deps=["module2"], mod2_deps=["module1"], configured_modules=["module1", "module2"])

        self.i._load_modules()
        logging.debug("Modules: %s" % self.i.modules)

        self.assertFalse(self.i.modules["module1"]["library"])
        self.assertFalse(self.i.modules["module2"]["library"])
        self.assertTrue(self.i.is_module_loaded("module1"))
        self.assertTrue(self.i.is_module_loaded("module2"))
        self.assertFalse(self.i.is_module_loaded("module3"))

    @patch("cleep.inventory.CORE_MODULES", [])
    def test_load_modules_with_dep_already_loaded(self):
        self._init_context(mod1_deps=["module3"], mod2_deps=["module3"], configured_modules=["module1", "module2"])

        self.i._load_modules()
        logging.debug("Modules: %s" % self.i.modules)

        self.assertFalse(self.i.modules["module1"]["library"])
        self.assertFalse(self.i.modules["module2"]["library"])
        self.assertTrue(self.i.modules["module3"]["library"])
        self.assertTrue(self.i.is_module_loaded("module1"))
        self.assertTrue(self.i.is_module_loaded("module2"))
        self.assertTrue(self.i.is_module_loaded("module3"))

    def test_market_module_names_uses_apps_sources(self):
        """local flag reads market via AppsSources/ModulesJson, not hardcoded paths."""
        self._init_context(configured_modules=["module1"])

        apps_sources_cls = Mock()
        apps_sources_cls.return_value.get_market.return_value = {
            "update": 1,
            "list": {"audio": {}, "weather": {}},
        }
        modules_pkg = ModuleType("cleep.modules")
        modules_pkg.__path__ = []
        update_pkg = ModuleType("cleep.modules.update")
        update_pkg.__path__ = []
        install_pkg = ModuleType("cleep.modules.update.install")
        install_pkg.__path__ = []
        appssources_mod = ModuleType("cleep.modules.update.install.appssources")
        appssources_mod.AppsSources = apps_sources_cls

        with patch.dict(
            sys.modules,
            {
                "cleep.modules": modules_pkg,
                "cleep.modules.update": update_pkg,
                "cleep.modules.update.install": install_pkg,
                "cleep.modules.update.install.appssources": appssources_mod,
            },
        ):
            names = Inventory._market_module_names(self.i)

        self.assertEqual(names, {"audio", "weather"})
        apps_sources_cls.assert_called_once_with(self.i.cleep_filesystem, self.i.task_factory)

    def test_market_module_names_import_error(self):
        self._init_context(configured_modules=["module1"])

        with patch.dict(sys.modules, {"cleep.modules.update.install.appssources": None}):
            names = Inventory._market_module_names(self.i)

        self.assertEqual(names, set())

    def test_market_module_names_get_market_failure(self):
        self._init_context(configured_modules=["module1"])

        apps_sources_cls = Mock()
        apps_sources_cls.return_value.get_market.side_effect = Exception("boom")
        modules_pkg = ModuleType("cleep.modules")
        modules_pkg.__path__ = []
        update_pkg = ModuleType("cleep.modules.update")
        update_pkg.__path__ = []
        install_pkg = ModuleType("cleep.modules.update.install")
        install_pkg.__path__ = []
        appssources_mod = ModuleType("cleep.modules.update.install.appssources")
        appssources_mod.AppsSources = apps_sources_cls

        with patch.dict(
            sys.modules,
            {
                "cleep.modules": modules_pkg,
                "cleep.modules.update": update_pkg,
                "cleep.modules.update.install": install_pkg,
                "cleep.modules.update.install.appssources": appssources_mod,
            },
        ):
            names = Inventory._market_module_names(self.i)

        self.assertEqual(names, set())

    @patch("cleep.inventory.CORE_MODULES", [])
    def test_load_modules_with_local_module(self):
        # module3 not in market → local (even if others are installed)
        self._init_context(configured_modules=["module1", "module2"])
        self.i._market_module_names = Mock(return_value={"module1", "module2"})

        self.i._load_modules()
        logging.debug("Modules: %s" % self.i.modules)

        self.assertFalse(self.i.modules["module1"]["local"])
        self.assertFalse(self.i.modules["module2"]["local"])
        self.assertTrue(self.i.modules["module3"]["local"])
        self.assertTrue(self.i.is_module_loaded("module1"))
        self.assertTrue(self.i.is_module_loaded("module2"))
        self.assertFalse(self.i.is_module_loaded("module3"))

    @patch("cleep.inventory.CORE_MODULES", [])
    def test_load_modules_with_installed_local_module(self):
        # module3 installed + not in market → installed and local
        self._init_context(configured_modules=["module1", "module2", "module3"])
        self.i._market_module_names = Mock(return_value={"module1", "module2"})

        self.i._load_modules()
        logging.debug("Modules: %s" % self.i.modules)

        self.assertFalse(self.i.modules["module1"]["local"])
        self.assertFalse(self.i.modules["module2"]["local"])
        self.assertTrue(self.i.modules["module3"]["local"])
        self.assertTrue(self.i.modules["module3"]["installed"])
        self.assertTrue(self.i.is_module_loaded("module3"))

    @patch("cleep.inventory.CORE_MODULES", [])
    def test_load_modules_with_local_module_as_dep(self):
        # module3 is a local dep (not in market) of an installed app
        self._init_context(mod1_deps=["module3"], configured_modules=["module1", "module2"])
        self.i._market_module_names = Mock(return_value={"module1", "module2"})

        self.i._load_modules()
        logging.debug("Modules: %s" % self.i.modules)

        self.assertFalse(self.i.modules["module1"]["local"])
        self.assertFalse(self.i.modules["module2"]["local"])
        self.assertTrue(self.i.modules["module3"]["local"])
        self.assertTrue(self.i.is_module_loaded("module1"))
        self.assertTrue(self.i.is_module_loaded("module2"))
        self.assertTrue(self.i.is_module_loaded("module3"))

    @patch("cleep.inventory.CORE_MODULES", [])
    def test_load_modules_with_cascading_deps(self):
        # deps tree : module1 --> module2 --> module3
        self._init_context(mod1_deps=["module2"], mod2_deps=["module3"], configured_modules=["module1"])

        self.i._load_modules()
        logging.debug("Modules: %s" % self.i.modules)

        self.assertTrue(self.i.is_module_loaded("module1"))
        self.assertTrue(self.i.is_module_loaded("module2"))
        self.assertTrue(self.i.is_module_loaded("module3"))

    @patch("cleep.inventory.CORE_MODULES", [])
    def test_load_modules_with_cascading_deps_final_circular(self):
        # deps tree : module1 --> module2 --> module3 --> module1
        self._init_context(mod1_deps=["module2"], mod2_deps=["module3"], mod3_deps=["module1"], configured_modules=["module1"])

        self.i._load_modules()
        logging.debug("Modules: %s" % self.i.modules)

        self.assertTrue(self.i.is_module_loaded("module1"))
        self.assertTrue(self.i.is_module_loaded("module2"))
        self.assertTrue(self.i.is_module_loaded("module3"))

    @patch("cleep.inventory.CORE_MODULES", [])
    def test_load_modules_with_tree_deps(self):
        # deps tree : module1 --> module2
        #                     --> module3
        self._init_context(mod1_deps=["module2", "module3"], configured_modules=["module1"])

        self.i._load_modules()
        logging.debug("Modules: %s" % self.i.modules)

        self.assertTrue(self.i.is_module_loaded("module1"))
        self.assertTrue(self.i.is_module_loaded("module2"))
        self.assertTrue(self.i.is_module_loaded("module3"))

    @patch("cleep.inventory.CORE_MODULES", [])
    def test_load_modules_with_tree_deps_circular_first_leaf(self):
        # deps tree : module1 --> module2 --> module1
        #                     --> module3
        self._init_context(mod1_deps=["module2", "module3"], mod2_deps=["module1"], configured_modules=["module1"])

        self.i._load_modules()
        logging.debug("Modules: %s" % self.i.modules)

        self.assertTrue(self.i.is_module_loaded("module1"))
        self.assertTrue(self.i.is_module_loaded("module2"))
        self.assertTrue(self.i.is_module_loaded("module3"))

    @patch("cleep.inventory.CORE_MODULES", [])
    def test_load_modules_with_tree_deps_circular_other_leaf(self):
        # deps tree : module1 --> module2
        #                     --> module3 --> module1
        self._init_context(mod1_deps=["module2", "module3"], mod3_deps=["module1"], configured_modules=["module1"])

        self.i._load_modules()
        logging.debug("Modules: %s" % self.i.modules)

        self.assertTrue(self.i.is_module_loaded("module1"))
        self.assertTrue(self.i.is_module_loaded("module2"))
        self.assertTrue(self.i.is_module_loaded("module3"))

    @patch("cleep.inventory.CORE_MODULES", [])
    def test_load_modules_load_again(self):
        self._init_context(configured_modules=["module1"])

        self.i._load_modules()
        logging.debug("Modules: %s" % self.i.modules)
        with self.assertRaises(Exception) as cm:
            self.i._load_modules()
        self.assertEqual(
            str(cm.exception),
            "Modules loading must be performed only once. If you want to refresh modules list, use reload_modules instead",
        )

    @patch("cleep.inventory.CORE_MODULES", ["module1"])
    def test_load_modules_core_modules(self):
        self._init_context(configured_modules=["module2"])

        self.i._load_modules()
        logging.debug("Modules: %s" % self.i.modules)

        # module1 should be loaded event if not configured (core module so mandatory)
        self.assertTrue(self.i.is_module_loaded("module1"))
        self.assertTrue(self.i.is_module_loaded("module2"))
        self.assertFalse(self.i.is_module_loaded("module3"))

    @patch("cleep.inventory.CORE_MODULES", ["module1"])
    @patch("cleep.core.CORE_MODULES", ["module1"])
    def test_load_modules_core_modules_exception(self):
        self._init_context(configured_modules=["module2"], mod1_startup_error='raise Exception("Startup exception")')

        self.i._load_modules()
        logging.debug("Modules: %s" % self.i.modules)

        # module1 should be loaded event if not configured (core module so mandatory)
        self.assertFalse(self.i.is_module_loaded("module1"))
        self.assertTrue(self.i.is_module_loaded("module2"))
        self.assertFalse(self.i.is_module_loaded("module3"))
        self.assertTrue(self.crash_report.report_exception.called)

    @patch("cleep.inventory.CORE_MODULES", [])
    def test_load_modules_installed_exception_reports_market_app(self):
        self._init_context(
            configured_modules=["module1"],
            mod1_startup_error='raise Exception("Startup exception")',
        )

        self.i._load_modules()

        self.assertFalse(self.i.is_module_loaded("module1"))
        self.assertFalse(self.i.modules["module1"]["local"])
        self.assertTrue(self.crash_report.report_exception.called)

    @patch("cleep.inventory.CORE_MODULES", [])
    def test_load_modules_installed_exception_skips_report_for_local_app(self):
        self._init_context(
            configured_modules=["module1"],
            mod1_startup_error='raise Exception("Startup exception")',
        )
        # Not in market catalog → local/dev app; do not crash-report
        self.i._market_module_names = Mock(return_value=set())

        self.i._load_modules()

        self.assertFalse(self.i.is_module_loaded("module1"))
        self.assertTrue(self.i.modules["module1"]["local"])
        self.assertFalse(self.crash_report.report_exception.called)

    @patch("cleep.inventory.CORE_MODULES", [])
    def test_reload_modules(self):
        self._init_context(configured_modules=["module1", "module2"])
        self.i._load_modules()
        self.i.apps_updated_event = Mock()

        self.i.reload_modules()

        self.assertTrue(self.i.apps_updated_event.send.called)
        self.assertIn("compatible", self.i.modules["module1"])

    def test_wait_for_apps_started(self):
        core_join_event = Event()
        core_join_event.set()
        self._init_context(core_join_event=core_join_event)

        self.assertTrue(self.i.wait_for_apps_started())

    def test_wait_for_apps_started_failed(self):
        core_join_event = Event()
        core_join_event.clear()
        self._init_context(core_join_event=core_join_event)

        self.assertFalse(self.i.wait_for_apps_started())

    def test_wait_for_apps_started_but_crashed(self):
        core_join_event = Event()
        core_join_event.set()
        self._init_context(core_join_event=core_join_event)
        self.i._Inventory__modules_in_error = {"module1": {}, "module2": {}}

        self.assertFalse(self.i.wait_for_apps_started())

    @patch("cleep.inventory.CORE_MODULES", [])
    def test_unload_modules(self):
        self._init_context(configured_modules=["module1"])

        self.i._load_modules()
        logging.debug("Modules: %s" % self.i.modules)

        self.i.unload_modules()

        self.assertFalse(self.i.is_module_loaded("module1"))
        self.assertFalse(self.i.is_module_loaded("module2"))
        self.assertFalse(self.i.is_module_loaded("module3"))

    @patch("cleep.inventory.CORE_MODULES", [])
    def test_get_devices(self):
        self._init_context(configured_modules=["module1", "module2"])

        self.i._load_modules()
        logging.debug("Modules: %s" % self.i.modules)

        devices = self.i.get_devices()
        logging.debug("Devices: %s" % devices)

        self.assertEqual(len(devices), 2)
        self.assertTrue("module1" in devices)
        self.assertTrue("module2" in devices)
        self.assertEqual(devices["module1"], {"123-456-789": {}})
        self.assertEqual(devices["module2"], {"123-456-789": {}})

    @patch("cleep.inventory.CORE_MODULES", [])
    def test_get_devices_exception(self):
        self._init_context(configured_modules=["module1", "module2"], mod2_exception=True)

        self.i._load_modules()
        logging.debug("Modules: %s" % self.i.modules)

        devices = self.i.get_devices()
        logging.debug("Devices: %s" % devices)

        self.assertEqual(len(devices), 1)
        self.assertTrue("module1" in devices)
        self.assertFalse("module2" in devices)
        self.assertEqual(devices["module1"], {"123-456-789": {}})

    @patch("cleep.inventory.CORE_MODULES", [])
    def test_get_devices_no_cleepmodule(self):
        self._init_context(configured_modules=["module1", "module2"], mod2_inherit="CleepRpcWrapper")

        self.i._load_modules()
        logging.debug("Modules: %s" % self.i.modules)

        devices = self.i.get_devices()
        logging.debug("Devices: %s" % devices)

        self.assertEqual(len(devices), 1)
        self.assertTrue("module1" in devices)
        self.assertFalse("module2" in devices)
        self.assertEqual(devices["module1"], {"123-456-789": {}})

    @patch("cleep.inventory.CORE_MODULES", [])
    def test_get_module_device(self):
        self._init_context(configured_modules=["module1"])

        self.i._load_modules()
        logging.debug("Modules: %s" % self.i.modules)

        module = self.i.get_module_device("123-456-789")
        logging.debug("Module: %s" % module)

        self.assertEqual(module, "module1")

    @patch("cleep.inventory.CORE_MODULES", [])
    def test_get_module_device_unknown_device(self):
        self._init_context(configured_modules=["module1"])

        self.i._load_modules()
        logging.debug("Modules: %s" % self.i.modules)

        module = self.i.get_module_device("789-456-123")
        logging.debug("Module: %s" % module)

        self.assertIsNone(module)

    @patch("cleep.inventory.CORE_MODULES", [])
    def test_get_module_devices(self):
        self._init_context(configured_modules=["module1"])

        self.i._load_modules()
        logging.debug("Modules: %s" % self.i.modules)

        devices = self.i.get_module_devices("module1")
        logging.debug("Devices: %s" % devices)

        self.assertEqual(len(devices), 1)
        self.assertTrue("123-456-789" in devices)

    @patch("cleep.inventory.CORE_MODULES", [])
    def test_get_module_devices_unknown_module(self):
        self._init_context(configured_modules=["module1"])

        self.i._load_modules()
        logging.debug("Modules: %s" % self.i.modules)

        with self.assertRaises(InvalidParameter) as cm:
            self.i.get_module_devices("dummy")
        self.assertEqual(cm.exception.message, 'Application "dummy" doesn\'t exist')

    @patch("cleep.inventory.CORE_MODULES", [])
    def test_get_module_infos(self):
        self._init_context(configured_modules=["module1", "module3"], mod1_deps=["module2"])
        self.i._load_modules()

        infos = self.i.get_module_infos("module2")
        logging.debug("Infos: %s" % infos)

        self.assertTrue("core" in infos)
        self.assertTrue("description" in infos)
        self.assertTrue("tags" in infos)
        self.assertTrue("library" in infos)
        self.assertTrue("installed" in infos)
        self.assertTrue("urls" in infos)
        self.assertTrue("screenshots" in infos)
        self.assertTrue("loadedby" in infos)
        self.assertTrue("category" in infos)
        self.assertTrue("name" in infos)
        self.assertTrue("author" in infos)
        self.assertTrue("country" in infos)
        self.assertTrue("version" in infos)
        self.assertTrue("deps" in infos)
        self.assertTrue("local" in infos)
        # volatile data
        self.assertTrue("events" in infos)
        self.assertTrue("started" in infos)
        self.assertTrue("config" in infos)
        self.assertTrue("module1" in infos["loadedby"])

    @patch("cleep.inventory.CORE_MODULES", [])
    def test_get_module_infos_local_module(self):
        self._init_context(configured_modules=["module1", "module3"])
        self.i._load_modules()

        infos = self.i.get_module_infos("module3")
        logging.debug("Infos: %s" % infos)

        self.assertTrue("core" in infos)
        self.assertTrue("description" in infos)
        self.assertTrue("tags" in infos)
        self.assertTrue("library" in infos)
        self.assertTrue("installed" in infos)
        self.assertTrue("urls" in infos)
        self.assertTrue("screenshots" in infos)
        self.assertTrue("loadedby" in infos)
        self.assertTrue("category" in infos)
        self.assertTrue("name" in infos)
        self.assertTrue("author" in infos)
        self.assertTrue("country" in infos)
        self.assertTrue("version" in infos)
        self.assertTrue("deps" in infos)
        self.assertTrue("local" in infos)
        # volatile data
        self.assertTrue("events" in infos)
        self.assertTrue("started" in infos)
        self.assertTrue("config" in infos)
        self.assertEqual(len(infos["loadedby"]), 0)

    @patch("cleep.inventory.CORE_MODULES", [])
    def test_get_module_infos_unknown_module(self):
        self._init_context(configured_modules=["module1", "module3"])
        self.i._load_modules()

        infos = self.i.get_module_infos("module4")
        logging.debug("Infos: %s", infos)

        self.assertEqual(infos, {})

    @patch("cleep.inventory.CORE_MODULES", [])
    def test_get_modules_configs(self):
        self._init_context(configured_modules=["module1", "module3"])
        self.i._load_modules()

        configs = self.i.get_modules_configs()
        logging.debug("Configs: %s", configs)

        self.assertDictEqual(configs, {"module1": {"name": "Module1", "prop": 666}, "module3": {"name": "Module3", "prop": 666}})

    @patch("cleep.inventory.CORE_MODULES", [])
    def test_get_modules_configs_with_error(self):
        self._init_context(configured_modules=["module1", "module3"], mod3_exception=True)
        self.i._load_modules()

        configs = self.i.get_modules_configs()
        logging.debug("Configs: %s", configs)

        self.assertDictEqual(configs, {"module1": {"name": "Module1", "prop": 666}})

    @patch("cleep.inventory.CORE_MODULES", [])
    def test_get_modules(self):
        self._init_context(configured_modules=["module1", "module3"], mod1_deps=["module2"])
        self.i._load_modules()

        modules = self.i.get_modules()
        logging.debug("Modules: %s" % modules)

        self.assertTrue("module1" in modules)
        self.assertTrue("module2" in modules)
        self.assertTrue("module3" in modules)
        self.assertFalse("module4" in modules)
        self.assertTrue(modules["module1"]["installed"])
        self.assertTrue(modules["module2"]["installed"])
        self.assertTrue(modules["module3"]["installed"])
        self.assertEqual(modules["module1"]["events"], ["event1"])
        self.assertEqual(modules["module2"]["events"], [])
        self.assertEqual(modules["module3"]["events"], ["event3"])
        self.assertTrue("config" in modules["module1"])
        self.assertTrue("config" in modules["module2"])
        self.assertTrue("config" in modules["module3"])
        self.assertTrue(modules["module1"]["started"])
        self.assertTrue(modules["module2"]["started"])
        self.assertTrue(modules["module3"]["started"])

    @patch("cleep.inventory.CORE_MODULES", [])
    def test_get_modules_module_failed(self):
        self._init_context(
            configured_modules=["module1", "module3"],
            mod1_deps=["module2"],
            mod1_startup_error='raise Exception("Startup exception")',
        )
        self.i._load_modules()

        modules = self.i.get_modules()
        logging.debug("Modules: %s" % modules)

    @patch("cleep.inventory.CORE_MODULES", [])
    def test_get_modules_no_filter(self):
        self._init_context(configured_modules=["module1", "module3", "module4"])
        self.i._load_modules()

        modules = self.i._get_modules()
        logging.debug("Modules: %s" % modules)

        self.assertEqual(len(modules), 4)
        self.assertTrue("module1" in modules)
        self.assertTrue("module2" in modules)
        self.assertTrue("module3" in modules)

    @patch("cleep.inventory.CORE_MODULES", [])
    def test_get_modules_invalid_filter(self):
        self._init_context(configured_modules=["module1", "module3"])
        self.i._load_modules()

        with self.assertRaises(InvalidParameter) as cm:
            self.i._get_modules("dummy")
        self.assertEqual(cm.exception.message, 'Parameter "module_filter" must be callable')

    @patch("cleep.inventory.CORE_MODULES", [])
    def test_get_modules_with_filter(self):
        self._init_context(configured_modules=["module1", "module3"], mod1_deps=["module2"])
        # module2 not in market → local (even as a loaded dependency)
        self.i._market_module_names = Mock(return_value={"module1", "module3"})
        self.i._load_modules()

        # exclude library (module2 is a dependency → library=True)
        mod_filter = lambda mod_name, mod_data, all_mods: not mod_data["library"]
        modules = self.i._get_modules(mod_filter)
        logging.debug("Modules: %s" % modules)
        self.assertEqual(len(modules), 2)
        self.assertTrue("module1" in modules)
        self.assertFalse("module2" in modules)
        self.assertTrue("module3" in modules)

        # get only local modules (not in market catalog → module2)
        mod_filter = lambda mod_name, mod_data, all_mods: mod_data["local"]
        modules = self.i._get_modules(mod_filter)
        logging.debug("Modules: %s" % modules)
        self.assertEqual(len(modules), 1)
        self.assertFalse("module1" in modules)
        self.assertTrue("module2" in modules)
        self.assertFalse("module3" in modules)

    @patch("cleep.inventory.CORE_MODULES", [])
    def test_get_module_commands(self):
        self._init_context(configured_modules=["module1", "module3"])
        self.i._load_modules()
        logging.debug("Modules: %s" % self.i.modules)

        commands = self.i.get_module_commands("module1")
        logging.debug("Commands: %s" % commands)

        self.assertEqual(len(commands), 1)
        self.assertTrue("dummy" in commands)

    @patch("cleep.inventory.CORE_MODULES", [])
    def test_get_module_commands_for_all_modules(self):
        self._init_context(configured_modules=["module1", "module3"])
        self.i._load_modules()
        logging.debug("Modules: %s" % self.i.modules)

        commands = self.i.get_module_commands(None)
        logging.debug("Commands: %s" % commands)

        self.assertEqual(len(commands), 2)
        self.assertListEqual(list(commands.keys()), ["module1", "module3"])

    @patch("cleep.inventory.CORE_MODULES", [])
    def test_get_module_commands_unknown_module(self):
        self._init_context(configured_modules=["module1", "module3"])
        self.i._load_modules()
        logging.debug("Modules: %s" % self.i.modules)

        commands = self.i.get_module_commands("dummy")
        logging.debug("Commands: %s" % commands)

        self.assertEqual(commands, [])

    @patch("cleep.inventory.CORE_MODULES", [])
    def test_get_module_documentation(self):
        self._init_context(configured_modules=["module1"])
        self.i._load_modules()
        self.i._Inventory__modules_instances["module1"].get_documentation = Mock(return_value="module1 documentation")

        doc = self.i.get_module_documentation("module1")
        logging.debug("Doc: %s", doc)

        self.assertEqual(doc, "module1 documentation")
        self.i._Inventory__modules_instances["module1"].get_documentation.assert_called_with(False)

    @patch("cleep.inventory.CORE_MODULES", [])
    def test_get_module_documentation_disable_cache(self):
        self._init_context(configured_modules=["module1"])
        self.i._load_modules()
        self.i._Inventory__modules_instances["module1"].get_documentation = Mock(return_value="module1 documentation")

        doc = self.i.get_module_documentation("module1", no_cache=True)
        logging.debug("Doc: %s", doc)

        self.i._Inventory__modules_instances["module1"].get_documentation.assert_called_with(True)

    @patch("cleep.inventory.CORE_MODULES", [])
    def test_get_module_documentation_unknown_module(self):
        self._init_context(configured_modules=["module1"])
        self.i._load_modules()

        with self.assertRaises(InvalidParameter) as cm:
            self.i.get_module_documentation("dummy")
        self.assertEqual(str(cm.exception), 'Application "dummy" is not installed')

    @patch("cleep.inventory.CORE_MODULES", [])
    def test_check_module_documentation(self):
        self._init_context(configured_modules=["module1"])
        self.i._load_modules()
        self.i._Inventory__modules_instances["module1"].check_documentation = Mock(return_value="module1 checked documentation")

        check = self.i.check_module_documentation("module1")
        logging.debug("Check: %s", check)

        self.assertEqual(check, "module1 checked documentation")

    @patch("cleep.inventory.CORE_MODULES", [])
    def test_check_module_documentation_unknown_module(self):
        self._init_context(configured_modules=["module1"])
        self.i._load_modules()

        with self.assertRaises(InvalidParameter) as cm:
            self.i.check_module_documentation("dummy")
        self.assertEqual(str(cm.exception), 'Application "dummy" is not installed')

    @patch("cleep.inventory.CORE_MODULES", [])
    def test_get_modules_debug(self):
        self._init_context(configured_modules=["module1", "module3"], debug_modules=["module3"])
        self.i._load_modules()
        logging.debug("Modules: %s" % self.i.modules)

        debugs = self.i.get_modules_debug()
        logging.debug("Debugs: %s" % debugs)

        self.assertTrue("rpc" in debugs)
        self.assertTrue("inventory" in debugs)
        self.assertTrue("module1" in debugs)
        self.assertFalse("module2" in debugs)
        self.assertTrue("module3" in debugs)
        self.assertTrue(debugs["rpc"]["debug"])
        self.assertFalse(debugs["inventory"]["debug"])
        self.assertFalse(debugs["module1"]["debug"])
        self.assertTrue(debugs["module3"]["debug"])

    @patch("cleep.inventory.CORE_MODULES", [])
    def test_get_modules_debug_exception(self):
        self._init_context(configured_modules=["module1", "module3"], mod3_exception=True)
        self.i._load_modules()
        logging.debug("Modules: %s" % self.i.modules)

        debugs = self.i.get_modules_debug()
        logging.debug("Debugs: %s" % debugs)

        self.assertTrue(debugs["rpc"]["debug"])
        self.assertFalse(debugs["inventory"]["debug"])
        self.assertFalse(debugs["module1"]["debug"])
        self.assertFalse(debugs["module3"]["debug"])

    def test_set_rpc_debug(self):
        self._init_context()

        self.i.set_rpc_debug(True)
        self.rpcserver.set_debug.assert_called_with(True)

        self.i.set_rpc_debug(False)
        self.rpcserver.set_debug.assert_called_with(False)

    def test_set_rpc_cache_control(self):
        self._init_context()

        self.i.set_rpc_cache_control(True)
        self.rpcserver.set_cache_control.assert_called_with(True)

        self.i.set_rpc_cache_control(False)
        self.rpcserver.set_cache_control.assert_called_with(False)

    def test_bump_rpc_asset_cache(self):
        self._init_context()
        self.rpcserver.bump_asset_cache.return_value = "123"

        self.assertEqual(self.i.bump_rpc_asset_cache(), "123")
        self.rpcserver.bump_asset_cache.assert_called_once_with()

    def test_get_renderers(self):
        self._init_context()

        self.i.get_renderers()
        self.formatters_broker.get_renderers_profiles.assert_called_with()

    def test_get_modules_events(self):
        self._init_context()

        self.i.get_modules_events()
        self.events_broker.get_modules_events.assert_called_with()

    def test_get_used_events(self):
        self._init_context()

        self.i.get_used_events()
        self.events_broker.get_used_events.assert_called_with()

    @patch("cleep.inventory.CORE_MODULES", [])
    def test_rpc_wrapper(self):
        self._init_context(configured_modules=["module1", "module2"], mod1_inherit="CleepRpcWrapper")

        self.i._load_modules()
        logging.debug("Modules: %s" % self.i.modules)

        self.i.rpc_wrapper("a_route", {})
        # can't perform some check call was a success. We add info log message on stdout

    @patch("cleep.inventory.CORE_MODULES", [])
    def test_rpc_wrapper_exception(self):
        self._init_context(configured_modules=["module1", "module2"], mod1_inherit="CleepRpcWrapper", mod1_exception=True)

        self.i._load_modules()
        logging.debug("Modules: %s" % self.i.modules)

        self.i.rpc_wrapper("a_route", {})
        # can't perform some check call was a success. We add info log message on stdout
        # but in this test case, exception mustn't fail rpc_wrapper call

    def test_get_drivers(self):
        self._init_context()

        self.i.get_drivers()
        self.drivers.get_all_drivers.assert_called_with()

    def test_get_apps_health(self):
        self._init_context()
        self.i._get_modules = Mock(return_value={"dummy1": {}, "dummy2": {}, "dummy3": {}})
        self.i._Inventory__is_module_started = Mock(side_effect=[True, False, True])

        result = self.i.get_apps_health()

        self.assertDictEqual(
            result,
            {
                "dummy1": True,
                "dummy2": False,
                "dummy3": True,
            },
        )

    def test_register_remote_access_url(self):
        self._init_context()

        result = self.i.register_remote_access_url("http://test.com", "test")

        self.assertEqual(
            result,
            {"urls": {"test": "http://test.com"}, "changed": True},
        )
        self.assertEqual(self.i.get_remote_access_urls(), {"test": "http://test.com"})

    def test_register_remote_access_url_unchanged(self):
        self._init_context()

        self.i.register_remote_access_url("http://test.com", "test")
        result = self.i.register_remote_access_url("http://test.com", "test")

        self.assertEqual(
            result,
            {"urls": {"test": "http://test.com"}, "changed": False},
        )

    def test_unregister_remote_access_url(self):
        self._init_context()

        self.i.register_remote_access_url("http://test.com", "test")
        result = self.i.unregister_remote_access_url("test")

        self.assertEqual(result, {"urls": {}, "changed": True})
        self.assertEqual(self.i.get_remote_access_urls(), {})

    def test_unregister_remote_access_url_non_exists(self):
        self._init_context()

        result = self.i.unregister_remote_access_url("test")

        self.assertEqual(result, {"urls": {}, "changed": False})
        self.assertEqual(self.i.get_remote_access_urls(), {})

    def test_set_auth_enabled(self):
        self._init_context()

        self.assertFalse(self.i.get_auth_enabled())
        self.i.set_auth_enabled(True)
        self.assertTrue(self.i.get_auth_enabled())
        self.i.set_auth_enabled(False)
        self.assertFalse(self.i.get_auth_enabled())

    def test_resolve_app_filename_conventional(self):
        with tempfile.TemporaryDirectory() as tmp:
            open(os.path.join(tmp, "myapp.py"), "w").close()
            self.assertEqual(resolve_app_filename(tmp, "myapp"), "myapp")

    def test_resolve_app_filename_uses_app_filename(self):
        with tempfile.TemporaryDirectory() as tmp:
            with open(os.path.join(tmp, "__init__.py"), "w") as fd:
                fd.write('APP_FILENAME = "custom"\n')
            open(os.path.join(tmp, "custom.py"), "w").close()
            self.assertEqual(resolve_app_filename(tmp, "myapp"), "custom")

    def test_resolve_app_filename_falls_back_to_conventional(self):
        with tempfile.TemporaryDirectory() as tmp:
            with open(os.path.join(tmp, "__init__.py"), "w") as fd:
                fd.write('APP_FILENAME = "missing"\n')
            open(os.path.join(tmp, "myapp.py"), "w").close()
            self.assertEqual(resolve_app_filename(tmp, "myapp"), "myapp")

    def test_resolve_app_filename_init_unreadable(self):
        with tempfile.TemporaryDirectory() as tmp:
            open(os.path.join(tmp, "__init__.py"), "w").close()
            open(os.path.join(tmp, "myapp.py"), "w").close()
            real_open = open

            def fake_open(path, *args, **kwargs):
                if str(path).endswith("__init__.py"):
                    raise OSError("denied")
                return real_open(path, *args, **kwargs)

            with patch("builtins.open", side_effect=fake_open):
                self.assertEqual(resolve_app_filename(tmp, "myapp"), "myapp")

    def test_resolve_app_filename_not_found(self):
        with tempfile.TemporaryDirectory() as tmp:
            self.assertIsNone(resolve_app_filename(tmp, "myapp"))
            with open(os.path.join(tmp, "__init__.py"), "w") as fd:
                fd.write('APP_FILENAME = "other"\n')
            self.assertIsNone(resolve_app_filename(tmp, "myapp"))

    def test_waits_for_core_join(self):
        self._init_context()
        self.assertFalse(self.i._waits_for_core_join())

    def test_on_bus_ready_sets_core_join_event(self):
        core_join_event = Event()
        self._init_context(core_join_event=core_join_event)
        self.assertFalse(core_join_event.is_set())

        self.i._on_bus_ready()

        self.assertTrue(core_join_event.is_set())

    def test_ensure_module_brokers_load_exceptions(self):
        self._init_context()
        self.events_broker.load_module_events.side_effect = Exception("events boom")
        self.formatters_broker.load_module_formatters.side_effect = Exception("formatters boom")

        # must not raise
        self.i._Inventory__ensure_module_brokers("module1")

        self.events_broker.load_module_events.assert_called_once_with("module1")
        self.formatters_broker.load_module_formatters.assert_called_once_with("module1")

    def test_ensure_module_brokers_success(self):
        self._init_context()

        self.i._Inventory__ensure_module_brokers("module1")

        self.events_broker.load_module_events.assert_called_once_with("module1")
        self.formatters_broker.load_module_formatters.assert_called_once_with("module1")

    @patch("cleep.inventory.CORE_MODULES", [])
    def test_reload_modules_invalidate_config_cache_failure(self):
        self._init_context(configured_modules=["module1"])
        self.i._load_modules()
        self.i.apps_updated_event = Mock()

        with patch("cleep.rpcserver.invalidate_config_cache", side_effect=Exception("cache boom")):
            self.i.reload_modules()

        self.assertTrue(self.i.apps_updated_event.send.called)

    @patch("cleep.inventory.CORE_MODULES", [])
    def test_load_modules_skips_module_without_app_file(self):
        self._init_context(configured_modules=["module1"])
        no_app_dir = os.path.join(self._modules_dir(), "module4")
        os.mkdir(no_app_dir)
        with io.open(os.path.join(no_app_dir, "__init__.py"), "w") as fd:
            fd.write("")

        self.i._load_modules()

        self.assertNotIn("module4", self.i.modules)
        self.assertIn("module1", self.i.modules)

    @patch("cleep.inventory.CORE_MODULES", [])
    def test_load_modules_join_timeout(self):
        self._init_context(configured_modules=["module1"])
        Inventory.MODULES_SYNC_TIMEOUT = 0.0

        with patch.object(self.i.logger, "error") as log_error:
            self.i._load_modules()

        self.assertTrue(any("join timed out" in call[0][0] for call in log_error.call_args_list))
        self.assertTrue(self.i.is_module_loaded("module1"))

    @patch("cleep.inventory.CORE_MODULES", [])
    def test_load_modules_join_event_wait_false(self):
        self._init_context(configured_modules=["module1"])
        timeout_event = Mock()
        timeout_event.wait.return_value = False

        with patch.object(self.i.logger, "error") as log_error:
            self.i._Inventory__module_join_events.append(timeout_event)
            self.i._load_modules()

        timeout_event.wait.assert_called()
        self.assertTrue(any("join timed out" in call[0][0] for call in log_error.call_args_list))

    @patch("cleep.inventory.CORE_MODULES", [])
    def test_get_module_infos_config_exception(self):
        self._init_context(configured_modules=["module1"], mod1_exception=True)
        self.i._load_modules()

        infos = self.i.get_module_infos("module1")

        self.assertEqual(infos["config"], {})

    @patch("cleep.inventory.CORE_MODULES", [])
    def test_get_module_infos_without_config(self):
        self._init_context(configured_modules=["module1"])
        self.i._load_modules()
        instance = self.i._Inventory__modules_instances["module1"]

        with patch.object(instance, "get_module_config") as get_config:
            infos = self.i.get_module_infos("module1", with_config=False)

        get_config.assert_not_called()
        self.assertEqual(infos["config"], {})
        self.assertIn("events", infos)
