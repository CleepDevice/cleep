#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""Functional tests: Asoundrc ↔ ~/.asoundrc (real system file)."""

import logging
import os
import unittest

import pytest

from cleep.libs.configs.asoundrc import Asoundrc
from cleep.libs.tests.functional_helpers import cleep_filesystem, setup_functional


@pytest.mark.functional
class AsoundrcFunctionalTests(unittest.TestCase):

    def setUp(self):
        setup_functional(self)
        self.conf = Asoundrc(cleep_filesystem())
        self.path = os.path.expanduser(Asoundrc.CONF)

    def test_exists_is_bool(self):
        exists = self.conf.exists()
        logging.info("asoundrc exists=%s path=%s", exists, self.path)
        self.assertIsInstance(exists, bool)

    def test_parse_when_present(self):
        if not os.path.exists(self.path):
            self.skipTest("%s not present (optional user asoundrc)" % self.path)
        configuration = self.conf.get_configuration()
        logging.info("asoundrc configuration=%s", configuration)
        # pcm.!default may be missing even when file exists
        if configuration is not None:
            self.assertIsInstance(configuration, dict)
