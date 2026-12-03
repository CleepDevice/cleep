#!/usr/bin/env python
# -*- coding: utf-8 -*-

import logging
import unittest
from unittest.mock import Mock

from cleep.events.coreremoteaccessupdateevent import CoreRemoteAccessUpdateEvent
from cleep.libs.tests.common import get_log_level

LOG_LEVEL = get_log_level()


class CoreRemoteAccessUpdateEventTests(unittest.TestCase):
    def setUp(self):
        logging.basicConfig(
            level=LOG_LEVEL,
            format="%(asctime)s %(name)s:%(lineno)d %(levelname)s : %(message)s",
        )
        params = {
            "internal_bus": Mock(),
            "formatters_broker": Mock(),
            "get_external_bus_name": None,
        }
        self.event = CoreRemoteAccessUpdateEvent(params)

    def test_event_name(self):
        self.assertEqual(self.event.EVENT_NAME, "core.remoteaccess.update")

    def test_event_propagate(self):
        self.assertTrue(self.event.EVENT_PROPAGATE)

    def test_event_params(self):
        self.assertEqual(self.event.EVENT_PARAMS, ["urls", "peers"])
