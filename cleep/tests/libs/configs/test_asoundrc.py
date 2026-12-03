#!/usr/bin/env python
# -*- coding: utf-8 -*-

import io
import logging
import os
import unittest
from pprint import pformat
from unittest.mock import patch

from cleep.exception import CommandError, InvalidParameter, MissingParameter
from cleep.libs.configs.asoundrc import Asoundrc
from cleep.libs.internals.cleepfilesystem import CleepFilesystem
from cleep.libs.tests.common import get_log_level
from cleep.libs.tests.lib import TestLib

LOG_LEVEL = get_log_level()


class AsoundrcTest(unittest.TestCase):

    FILE_NAME = "asoundrc"
    CONTENT = """pcm.!default {
            type hw
                    card 0
                    }

ctl.!default {
            type hw           
                        card 0
}"""

    def setUp(self):
        TestLib()
        logging.basicConfig(level=LOG_LEVEL, format="%(asctime)s %(name)s %(levelname)s : %(message)s")

        self.fs = CleepFilesystem()
        self.fs.enable_write()
        self.path = os.path.join(os.getcwd(), self.FILE_NAME)
        logging.debug('Using conf file "%s"' % self.path)

        # fill with default content
        with io.open(self.path, "w") as f:
            f.write(self.CONTENT)

        a = Asoundrc
        a.CONF = self.FILE_NAME
        self.a = a(self.fs)

    def tearDown(self):
        if os.path.exists("%s" % self.FILE_NAME):
            os.remove("%s" % self.FILE_NAME)

    def test_get_raw_configuration(self):
        raw = self.a.get_raw_configuration()
        logging.debug(raw)

        self.assertTrue("pcm.!default" in raw)
        self.assertTrue("ctl.!default" in raw)

        self.assertTrue("section" in raw["pcm.!default"])
        self.assertTrue("type" in raw["pcm.!default"])
        self.assertTrue("cardid" in raw["pcm.!default"])
        self.assertTrue("deviceid" in raw["pcm.!default"])
        self.assertEqual(raw["pcm.!default"]["section"], "pcm.!default")
        self.assertEqual(raw["pcm.!default"]["type"], "hw")
        self.assertEqual(raw["pcm.!default"]["cardid"], 0)
        self.assertEqual(raw["pcm.!default"]["deviceid"], None)

        self.assertTrue("section" in raw["ctl.!default"])
        self.assertTrue("type" in raw["ctl.!default"])
        self.assertTrue("cardid" in raw["ctl.!default"])
        self.assertTrue("deviceid" in raw["ctl.!default"])
        self.assertEqual(raw["ctl.!default"]["section"], "ctl.!default")
        self.assertEqual(raw["ctl.!default"]["type"], "hw")
        self.assertEqual(raw["ctl.!default"]["cardid"], 0)
        self.assertEqual(raw["ctl.!default"]["deviceid"], None)

    def test_get_configuration(self):
        config = self.a.get_configuration()
        logging.debug(config)
        self.assertTrue("section" in config)
        self.assertTrue("type" in config)
        self.assertTrue("cardid" in config)
        self.assertTrue("deviceid" in config)
        self.assertEqual(config["section"], "pcm.!default")
        self.assertEqual(config["type"], "hw")
        self.assertEqual(config["cardid"], 0)
        self.assertEqual(config["deviceid"], None)

    def test_set_default_device(self):
        self.assertTrue(self.a.set_default_device(1, 2), "Set default device failed")
        config = self.a.get_configuration()
        self.assertEqual(config["section"], "pcm.!default")
        self.assertEqual(config["type"], "hw")
        self.assertEqual(config["cardid"], 1)
        self.assertEqual(config["deviceid"], 2)

    def test_set_default_device_write_failed(self):
        with patch.object(self.a, "_write", return_value=False):
            self.assertFalse(self.a.set_default_device(1, 2))

    def test_get_configuration_without_pcm_section(self):
        with io.open(self.path, "w") as f:
            f.write("ctl.!default {\n type hw\n card 0\n}")

        self.assertIsNone(self.a.get_configuration())

    def test_get_raw_configuration_invalid_ids(self):
        sections = [("pcm.!default", ("pcm.!default", "content"))]
        sub_sections = [
            ("card abc", ("card abc", "abc")),
            ("device def", ("device def", "def")),
        ]
        with patch.object(self.a, "find", return_value=sections):
            with patch.object(self.a, "find_in_string", return_value=sub_sections):
                raw = self.a.get_raw_configuration()

        self.assertEqual(raw["pcm.!default"]["cardid"], None)
        self.assertEqual(raw["pcm.!default"]["deviceid"], None)
