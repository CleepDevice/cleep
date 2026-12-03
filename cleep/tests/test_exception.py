#!/usr/bin/env python
# -*- coding: utf-8 -*-

import os

print(os.path.abspath(os.path.dirname(__file__)).replace("tests/", ""))
import logging
import unittest

from cleep.exception import (
    BusError,
    CommandError,
    CommandInfo,
    InvalidMessage,
    InvalidModule,
    InvalidParameter,
    MissingParameter,
    NoMessageAvailable,
    NoResponse,
    NotReady,
    ResourceNotAvailable,
    Unauthorized,
)
from cleep.libs.tests.common import get_log_level
from cleep.libs.tests.lib import TestLib

LOG_LEVEL = get_log_level()


class ExceptionTests(unittest.TestCase):

    def setUp(self):
        TestLib()
        logging.basicConfig(level=LOG_LEVEL, format="%(asctime)s %(name)s:%(lineno)d %(levelname)s : %(message)s")

    def tearDown(self):
        pass

    def test_commanderror(self):
        e = CommandError("message")
        self.assertNotEqual(e.message, 0)
        self.assertEqual("%s" % e, "message")

    def test_commandinfo(self):
        e = CommandInfo("message")
        self.assertNotEqual(e.message, 0)
        self.assertEqual("%s" % e, "message")

    def test_noresponse(self):
        e = NoResponse("dummy", 3.0, 123)
        self.assertNotEqual(e.message, 0)
        self.assertEqual("%s" % e, "No response from dummy (3.0 seconds) for request: 123")

    def test_nomessageavailable(self):
        e = NoMessageAvailable()
        self.assertNotEqual(e.message, 0)
        self.assertEqual("%s" % e, "No message available")

    def test_resourcenotavailable(self):
        e = ResourceNotAvailable("dummy")
        self.assertNotEqual(e.message, 0)
        self.assertEqual("%s" % e, "Resource dummy not available")

    def test_invalidparameter(self):
        e = InvalidParameter("message")
        self.assertNotEqual(e.message, 0)
        self.assertEqual("%s" % e, "message")

    def test_missingparameter(self):
        e = MissingParameter("message")
        self.assertNotEqual(e.message, 0)
        self.assertEqual("%s" % e, "message")

    def test_invalidmessage(self):
        e = InvalidMessage()
        self.assertNotEqual(e.message, 0)
        self.assertEqual("%s" % e, "Invalid message")

    def test_invalidmodule(self):
        e = InvalidModule("dummy")
        self.assertNotEqual(e.message, 0)
        self.assertEqual("%s" % e, 'Invalid application "dummy" (not loaded or unknown)')

    def test_unauthorized(self):
        e = Unauthorized("message")
        self.assertNotEqual(e.message, 0)
        self.assertEqual("%s" % e, "message")

    def test_buserror(self):
        e = BusError("message")
        self.assertNotEqual(e.message, 0)
        self.assertEqual("%s" % e, "message")

    def test_notready(self):
        e = NotReady("message")
        self.assertNotEqual(e.message, 0)
        self.assertEqual("%s" % e, "message")
