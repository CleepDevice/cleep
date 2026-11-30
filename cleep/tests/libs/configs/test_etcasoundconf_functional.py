#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""Functional tests: EtcAsoundConf ↔ /etc/asound.conf (real system file)."""

import logging
import os
import unittest

import pytest

from cleep.libs.configs.etcasoundconf import EtcAsoundConf
from cleep.libs.tests.functional_helpers import cleep_filesystem, setup_functional


@pytest.mark.functional
class EtcAsoundConfFunctionalTests(unittest.TestCase):

    def setUp(self):
        setup_functional(self)
        self.conf = EtcAsoundConf(cleep_filesystem())

    def test_exists_is_bool(self):
        exists = self.conf.exists()
        logging.info("asound.conf exists=%s path=%s", exists, EtcAsoundConf.CONF)
        self.assertIsInstance(exists, bool)

    def test_parse_when_present(self):
        # File is optional until an audio driver is enabled.
        if not os.path.exists(EtcAsoundConf.CONF):
            self.skipTest("%s not present (optional until audio enabled)" % EtcAsoundConf.CONF)
        raw = self.conf.get_raw_configuration()
        logging.info("asound.conf raw=%s", raw)
        self.assertIsInstance(raw, dict)
