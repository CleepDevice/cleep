#!/usr/bin/env python
# -*- coding: utf-8 -*-

import io
import logging
import os
import time
import unittest
from unittest.mock import patch

import cleep
import cleep.libs.internals.tools as tools
from cleep.libs.tests.common import get_log_level
from cleep.libs.tests.lib import TestLib

LOG_LEVEL = get_log_level()


class ToolsTests(unittest.TestCase):

    def setUp(self):
        TestLib()
        logging.basicConfig(level=LOG_LEVEL, format="%(asctime)s %(name)s:%(lineno)d %(levelname)s : %(message)s")

    def tearDown(self):
        pass

    @patch("cleep.libs.internals.tools.subprocess.Popen")
    @patch("cleep.libs.internals.tools.platform")
    def test_raspberry_pi_infos(self, mock_platform, mock_popen):
        mock_platform.machine.return_value = "armv7l"
        mock_popen.return_value.communicate.return_value = (b"a02082\n", b"")

        infos = tools.raspberry_pi_infos()

        self.assertTrue("date" in infos)
        self.assertTrue("model" in infos)
        self.assertTrue("pcbrevision" in infos)
        self.assertTrue("memory" in infos)
        self.assertTrue("notes" in infos)
        self.assertTrue("ethernet" in infos)
        self.assertTrue("wireless" in infos)
        self.assertTrue("audio" in infos)
        self.assertEqual(infos["revision"], "a02082")

        self.assertTrue(isinstance(infos["date"], str))
        self.assertTrue(isinstance(infos["model"], str))
        self.assertTrue(isinstance(infos["pcbrevision"], str))
        self.assertTrue(isinstance(infos["memory"], str))
        self.assertTrue(isinstance(infos["notes"], str))
        self.assertTrue(isinstance(infos["ethernet"], bool))
        self.assertTrue(isinstance(infos["wireless"], bool))
        self.assertTrue(isinstance(infos["audio"], bool))

    @patch("cleep.libs.internals.tools.subprocess.Popen")
    @patch("cleep.libs.internals.tools.platform")
    def test_raspberry_pi_infos_unknown_revision(self, mock_platform, mock_popen):
        mock_platform.machine.return_value = "aarch64"
        mock_popen.return_value.communicate.return_value = (b"deadbeef\n", b"")

        infos = tools.raspberry_pi_infos()

        self.assertEqual(infos["revision"], "deadbeef")
        self.assertEqual(infos["model"], "?")

    @patch("cleep.libs.internals.tools.platform")
    def testraspberry_pi_infos_invalid_platform(self, mock_platform):
        mock_platform.machine.return_value = "amd64"
        with self.assertRaises(Exception) as cm:
            tools.raspberry_pi_infos()
        self.assertEqual(str(cm.exception), "Not arm platform (found amd64)")

    def test_install_dbm_to_percent(self):
        self.assertEqual(tools.dbm_to_percent(-1), 100)
        self.assertEqual(tools.dbm_to_percent(-25), 98)
        self.assertEqual(tools.dbm_to_percent(-50), 79)
        self.assertEqual(tools.dbm_to_percent(-75), 40)
        self.assertEqual(tools.dbm_to_percent(-100), 1)
        self.assertEqual(tools.dbm_to_percent(-200), 0)
        self.assertEqual(tools.dbm_to_percent(0), 0)

    def test_wpa_passphrase(self):
        # values generated with wpa_passphrase system command
        self.assertEqual(
            tools.wpa_passphrase("wifinetwork", "my super passphrase"),
            "57cead2492066a4bf783f715ddac4d8b6849424b92e36f3e7da68f0242592081",
        )

    def test_file_to_base64(self):
        path_bin = "test_tob64.bin"
        try:
            with io.open(path_bin, "w") as fd:
                fd.write("some binary data\r")
            b64 = tools.file_to_base64(path_bin)
            logging.debug("Computed base64: %s" % b64)
            self.assertEqual("c29tZSBiaW5hcnkgZGF0YQ0=", b64)
        finally:
            if os.path.exists(path_bin):
                os.remove(path_bin)

        path_invalid = "dummy"
        try:
            b64 = tools.file_to_base64(path_invalid)
            self.fail("Invalid file should raises exception")
        except:
            pass

    def test_hr_uptime(self):
        uptime = tools.hr_uptime(time.time())
        self.assertTrue(isinstance(uptime, str))
        splits = uptime.split()
        self.assertEqual(len(splits), 3)
        self.assertTrue(splits[0].endswith("d"))
        self.assertTrue(splits[1].endswith("h"))
        self.assertTrue(splits[2].endswith("m"))

    def test_hr_bytes(self):
        self.assertEqual(tools.hr_bytes(1), "1B")
        self.assertEqual(tools.hr_bytes(1000), "1000B")
        self.assertEqual(tools.hr_bytes(10000), "9.8K")
        self.assertEqual(tools.hr_bytes(1048576), "1.0M")

    def test_compare_versions(self):
        self.assertTrue(tools.compare_versions("1.0.0", "1.0.1"))
        self.assertFalse(tools.compare_versions("1.0.1", "1.0.0"))
        self.assertTrue(tools.compare_versions("1.2.3", "3.2.1"))
        self.assertFalse(tools.compare_versions("1.0.0", "1.0.0"))
        self.assertTrue(tools.compare_versions("1.0.0", "1.0.1", strict=False))

        with self.assertRaises(Exception) as cm:
            tools.compare_versions("1.2", "1.2.3")
        self.assertEqual(str(cm.exception), 'Invalid version "1.2" format, only 3 digits format allowed')
        with self.assertRaises(Exception) as cm:
            tools.compare_versions("1.2.3", "1.2")
        self.assertEqual(str(cm.exception), 'Invalid version "1.2" format, only 3 digits format allowed')

    def test_compare_compat_string(self):
        current_versions = {"cleep": "1.0.0", "mod1": "1.1.1"}

        # simple case
        self.assertTrue(tools.compare_compat_string("cleep<1.0.1", current_versions))
        self.assertTrue(tools.compare_compat_string("cleep<=1.0.1", current_versions))
        self.assertFalse(tools.compare_compat_string("cleep<1.0.0", current_versions))
        self.assertTrue(tools.compare_compat_string("cleep<=1.0.0", current_versions))

        # range case
        self.assertTrue(tools.compare_compat_string("cleep>=0.9.0,cleep<=1.0.0", current_versions))
        self.assertFalse(tools.compare_compat_string("cleep>=0.9.0,cleep<1.0.0", current_versions))
        self.assertTrue(tools.compare_compat_string("cleep>=0.9.0,cleep<1.0.1", current_versions))

        # equal case
        self.assertTrue(tools.compare_compat_string("cleep=1.0.0", current_versions))
        self.assertFalse(tools.compare_compat_string("cleep=1.0.1", current_versions))

        # 2 modules to check
        self.assertTrue(tools.compare_compat_string("cleep=1.0.0,mod1<1.2.0", current_versions))
        self.assertTrue(tools.compare_compat_string("cleep=1.0.0,mod1>=1.0.0,mod1<=1.2.0", current_versions))
        self.assertFalse(tools.compare_compat_string("cleep=1.0.0,mod1>1.0.0,mod1<=1.0.5", current_versions))
        self.assertFalse(tools.compare_compat_string("cleep>=1.2.0,mod1>1.0.0,mod1<=1.0.5", current_versions))

        # module not found
        self.assertFalse(tools.compare_compat_string("cleep=1.0.0,mod2<1.2.0", current_versions))

        # empty compat string
        self.assertTrue(tools.compare_compat_string("", current_versions))

    def test_get_rpi_revision_encoding(self):
        self.assertEqual(tools.get_rpi_revision_encoding("000e"), tools.RPI_REVISION_ENCODING_LEGACY)
        self.assertEqual(tools.get_rpi_revision_encoding("a02082"), tools.RPI_REVISION_ENCODING_BITFIELD)
        self.assertEqual(tools.get_rpi_revision_encoding("c03114"), tools.RPI_REVISION_ENCODING_BITFIELD)
        self.assertIsNone(tools.get_rpi_revision_encoding(""))
        self.assertIsNone(tools.get_rpi_revision_encoding("unknown"))
        self.assertIsNone(tools.get_rpi_revision_encoding("not-hex"))

    def test_build_board_requires(self):
        self.assertEqual(tools.build_board_requires(), [])
        self.assertEqual(tools.build_board_requires(include=["a020d3"]), ["a020d3"])
        self.assertEqual(tools.build_board_requires(exclude=["0002", "000e"]), ["!0002", "!000e"])
        with self.assertRaises(ValueError):
            tools.build_board_requires(include=["a020d3"], exclude=["0002"])
        with self.assertRaises(ValueError):
            tools.build_board_requires(include=["deadbeef"])
        with self.assertRaises(ValueError):
            tools.build_board_requires(exclude=["!0002"])

    def test_match_board_requires(self):
        self.assertTrue(tools.match_board_requires([], "a020d3"))
        self.assertTrue(tools.match_board_requires(["a020d3", "a02082"], "a020d3"))
        self.assertFalse(tools.match_board_requires(["a020d3"], "000e"))
        self.assertTrue(tools.match_board_requires(["!0002", "!000e"], "a020d3"))
        self.assertFalse(tools.match_board_requires(["!000e"], "000e"))
        self.assertFalse(tools.match_board_requires(["a020d3"], None))
        self.assertFalse(tools.match_board_requires(["a020d3", "!000e"], "a020d3"))

    def test_match_install_requires(self):
        ctx = {"rpi_revision_encoding": "bitfield"}
        self.assertTrue(tools.match_install_requires(None, ctx))
        self.assertTrue(tools.match_install_requires({"rpi_revision_encoding": "bitfield"}, ctx))
        self.assertFalse(tools.match_install_requires({"rpi_revision_encoding": "legacy"}, ctx))
        self.assertFalse(
            tools.match_install_requires(
                {"rpi_revision_encoding": "bitfield"},
                {"rpi_revision_encoding": None},
            )
        )
        with self.assertRaises(ValueError):
            tools.match_install_requires({"rpi_revision_encoding": "pi6"}, ctx)
        with self.assertRaises(ValueError):
            tools.match_install_requires({"unknown_key": "x"}, ctx)

    def test_split_path(self):
        path = tools.full_split_path("/a/path/to/hell/")
        logging.debug("Path: %s" % path)
        self.assertEqual(len(path), 5)

        path = tools.full_split_path("/a/path/to/hell/diablo.txt")
        logging.debug("Path: %s" % path)
        self.assertEqual(len(path), 6)

        path = tools.full_split_path("")
        logging.debug("Path: %s" % path)
        self.assertEqual(len(path), 0)

        path = tools.full_split_path("/")
        logging.debug("Path: %s" % path)
        self.assertEqual(len(path), 1)
        self.assertEqual(path[0], "/")

        path = tools.full_split_path("a/relative/path/to/hell/")
        logging.debug("Path: %s" % path)
        self.assertEqual(len(path), 5)

        path = tools.full_split_path("a/relative/path/to/hell/diablo.txt")
        logging.debug("Path: %s" % path)
        self.assertEqual(len(path), 6)

    def test_is_core_lib(self):
        base_dir = cleep.__file__.replace("__init__.py", "")
        self.assertFalse(tools.is_core_lib(os.path.join(base_dir, "libs/dummy.py")))
        self.assertFalse(tools.is_core_lib(os.path.join(base_dir, "libs/internals/dummy.py")))
        self.assertTrue(tools.is_core_lib(os.path.join(base_dir, "libs/internals/task.py")))
        self.assertTrue(tools.is_core_lib(os.path.join(base_dir, "libs/drivers/driver.py")))
        self.assertFalse(tools.is_core_lib(os.path.join(base_dir, "libs/drivers/dummy.py")))
        self.assertTrue(tools.is_core_lib(os.path.join(base_dir, "libs/commands/alsa.py")))
        self.assertFalse(tools.is_core_lib(os.path.join(base_dir, "libs/commands/dummy.py")))
        self.assertTrue(tools.is_core_lib(os.path.join(base_dir, "libs/configs/config.py")))
        self.assertFalse(tools.is_core_lib(os.path.join(base_dir, "libs/configs/dummy.py")))
        self.assertFalse(tools.is_core_lib(os.path.join(base_dir, "libs/dummy/task.py")))
        self.assertTrue(tools.is_core_lib("/usr/lib/cleep/libs/internals/task.py"))
        self.assertFalse(tools.is_core_lib("libs/task.py"))

    def test_netmask_to_cidr(self):
        self.assertEqual(tools.netmask_to_cidr("255.255.255.255"), 32)
        self.assertEqual(tools.netmask_to_cidr("255.255.255.0"), 24)
        self.assertEqual(tools.netmask_to_cidr("255.255.0.0"), 16)
        self.assertEqual(tools.netmask_to_cidr("255.0.0.0"), 8)
        self.assertEqual(tools.netmask_to_cidr("0.0.0.0"), 0)

    def test_cidr_to_netmask(self):
        self.assertEqual(tools.cidr_to_netmask(32), "255.255.255.255")
        self.assertEqual(tools.cidr_to_netmask(24), "255.255.255.0")
        self.assertEqual(tools.cidr_to_netmask(16), "255.255.0.0")
        self.assertEqual(tools.cidr_to_netmask(8), "255.0.0.0")
        self.assertEqual(tools.cidr_to_netmask(0), "0.0.0.0")


class ToolsTestsLogLevelTrace(unittest.TestCase):

    def test_install_trace_logging_level_for_custom_loggers(self):
        logging.basicConfig(level=LOG_LEVEL, format="%(asctime)s %(name)s:%(lineno)d %(levelname)s : %(message)s")

        tools.install_trace_logging_level()
        logger = logging.getLogger("test_trace_before")
        try:
            logger.setLevel(logging.TRACE)
            logger.trace("trace message")
        except:
            self.fail("logging.TRACE not installed")

    def test_install_trace_logging_level_for_root_logger(self):
        tools.install_trace_logging_level()
        try:
            logging.basicConfig(level=LOG_LEVEL, format="%(asctime)s %(name)s:%(lineno)d %(levelname)s : %(message)s")
            logging.trace("trace message")
        except:
            self.fail("logging.TRACE not installed")
