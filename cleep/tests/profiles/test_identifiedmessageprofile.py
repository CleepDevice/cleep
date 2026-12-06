#!/usr/bin/env python
# -*- coding: utf-8 -*-

import logging
import os
import unittest

from cleep.libs.tests.common import get_log_level
from cleep.profiles.identifiedmessageprofile import IdentifiedMessageProfile

LOG_LEVEL = get_log_level()


class IdentifiedMessageProfileTests(unittest.TestCase):

    def setUp(self):
        logging.basicConfig(level=LOG_LEVEL, format="%(asctime)s %(name)s:%(lineno)d %(levelname)s : %(message)s")
        self.p = IdentifiedMessageProfile()

    def tearDown(self):
        pass

    def test_members(self):
        for attr in ["message", "id"]:
            self.assertTrue(hasattr(self.p, attr))
