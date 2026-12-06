#!/usr/bin/env python
# -*- coding: utf-8 -*-

import logging
import os
import time
import unittest
from unittest.mock import Mock

from cleep.libs.commands.modprobe import Modprobe
from cleep.libs.tests.common import get_log_level
from cleep.libs.tests.lib import TestLib

LOG_LEVEL = get_log_level()


class ModprobeTests(unittest.TestCase):

    def setUp(self):
        TestLib()
        logging.basicConfig(level=LOG_LEVEL, format="%(asctime)s %(name)s:%(lineno)d %(levelname)s : %(message)s")
        self.m = Modprobe()

    def tearDown(self):
        pass

    def test_load_module(self):
        self.m.command = Mock()
        self.m.get_last_return_code = Mock(return_value=0)
        self.assertTrue(self.m.load_module("dummy"))
        self.assertTrue(self.m.command.called)

    def test_load_module_failed(self):
        self.m.command = Mock()
        self.m.get_last_return_code = Mock(return_value=1)
        self.assertFalse(self.m.load_module("dummy"))
        self.assertTrue(self.m.command.called)

    def test_unload_module(self):
        self.m.command = Mock()
        self.m.get_last_return_code = Mock(return_value=0)
        self.assertTrue(self.m.unload_module("dummy"))
        self.assertTrue(self.m.command.called)

    def test_unload_module_failed(self):
        self.m.command = Mock()
        self.m.get_last_return_code = Mock(return_value=1)
        self.assertFalse(self.m.unload_module("dummy"))
        self.assertTrue(self.m.command.called)
