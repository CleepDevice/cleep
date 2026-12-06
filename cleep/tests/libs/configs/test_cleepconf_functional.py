#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""Functional tests: CleepConf ↔ /etc/cleep/cleep.conf (real system file)."""

import logging
import unittest

import pytest

from cleep.libs.configs.cleepconf import CleepConf
from cleep.libs.tests.functional_helpers import cleep_filesystem, setup_functional
from cleep.libs.tests.lib import TestLib


@pytest.mark.functional
class CleepConfFunctionalTests(unittest.TestCase):

    def setUp(self):
        setup_functional(self)
        TestLib.require_path_or_skip(
            self,
            CleepConf.CONF,
            "%s not present (CleepOS layout; mount host /etc/cleep in CI)" % CleepConf.CONF,
        )
        self.conf = CleepConf(cleep_filesystem())

    def test_as_dict_contract(self):
        data = self.conf.as_dict()
        logging.info("cleep.conf=%s", data)
        self.assertIsInstance(data, dict)
        self.assertTrue(len(data) > 0, "cleep.conf parse returned empty config")
        for key in data:
            self.assertIsInstance(key, str)
            self.assertTrue(len(key) > 0)

    def test_auth_and_rpc_queries(self):
        auth_enabled = self.conf.is_auth_enabled()
        rpc = self.conf.get_rpc_config()
        logging.info("auth=%s rpc=%s", auth_enabled, rpc)
        self.assertIsInstance(auth_enabled, bool)
        # Contract matches unit tests / CleepConf.get_rpc_config docstring:
        # (host: str, port: int)
        self.assertIsInstance(rpc, tuple)
        self.assertEqual(len(rpc), 2)
        self.assertIsInstance(rpc[0], str)
        self.assertTrue(len(rpc[0]) > 0, "rpc host should not be empty")
        self.assertIsInstance(rpc[1], int)
        self.assertGreater(rpc[1], 0)
