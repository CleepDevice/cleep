#!/usr/bin/env python
# -*- coding: utf-8 -*-

import unittest

from cleep.libs.internals.resource_catalog import (
    AUDIO_CAPTURE,
    AUDIO_PLAYBACK,
    ResourcePriority,
    ResourceSession,
    make_session,
)
from cleep.libs.tests.lib import TestLib


class ResourceCatalogTests(unittest.TestCase):

    def setUp(self):
        TestLib()

    def test_session_resource_names_string(self):
        session = ResourceSession(module_name="app", resource_names=AUDIO_CAPTURE)

        self.assertEqual(session.resource_names, (AUDIO_CAPTURE,))

    def test_session_resource_names_list(self):
        session = ResourceSession(module_name="app", resource_names=[AUDIO_CAPTURE, AUDIO_PLAYBACK])

        self.assertEqual(session.resource_names, (AUDIO_CAPTURE, AUDIO_PLAYBACK))

    def test_session_resource_names_tuple(self):
        session = ResourceSession(module_name="app", resource_names=(AUDIO_PLAYBACK,))

        self.assertEqual(session.resource_names, (AUDIO_PLAYBACK,))

    def test_session_without_resource_names(self):
        with self.assertRaises(ValueError) as cm:
            ResourceSession(module_name="app", resource_names=[])
        self.assertEqual(str(cm.exception), "ResourceSession requires at least one resource name")

    def test_session_priority_converted_from_int(self):
        session = ResourceSession(module_name="app", resource_names=AUDIO_CAPTURE, priority=20)

        self.assertIsInstance(session.priority, ResourcePriority)
        self.assertEqual(session.priority, ResourcePriority.HIGH)

    def test_session_default_values(self):
        session = ResourceSession(module_name="app", resource_names=AUDIO_CAPTURE)
        other = ResourceSession(module_name="app", resource_names=AUDIO_CAPTURE)

        self.assertEqual(session.priority, ResourcePriority.NORMAL)
        self.assertNotEqual(session.session_id, other.session_id)

    def test_make_session(self):
        session = make_session("app", [AUDIO_CAPTURE], ResourcePriority.BACKGROUND, 1.0)

        self.assertEqual(session.module_name, "app")
        self.assertEqual(session.resource_names, (AUDIO_CAPTURE,))
        self.assertEqual(session.priority, ResourcePriority.BACKGROUND)
        self.assertEqual(session.timeout_s, 1.0)

    def test_make_session_string_resource(self):
        session = make_session("app", AUDIO_PLAYBACK)

        self.assertEqual(session.resource_names, (AUDIO_PLAYBACK,))
