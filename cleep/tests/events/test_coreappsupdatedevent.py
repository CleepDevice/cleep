#!/usr/bin/env python
# -*- coding: utf-8 -*-

import logging
import os
import unittest
from unittest.mock import Mock

from cleep.events.coreappsupdatedevent import CoreAppsUpdatedEvent
from cleep.libs.tests.common import get_log_level

LOG_LEVEL = get_log_level()


class CoreAppsUpdatedEventTests(unittest.TestCase):

    def setUp(self):
        logging.basicConfig(level=LOG_LEVEL, format="%(asctime)s %(name)s:%(lineno)d %(levelname)s : %(message)s")
        params = {
            "internal_bus": Mock(),
            "formatters_broker": Mock(),
            "get_external_bus_name": None,
        }
        self.event = CoreAppsUpdatedEvent(params)

    def test_event_params(self):
        self.assertEqual(self.event.EVENT_PARAMS, [])
