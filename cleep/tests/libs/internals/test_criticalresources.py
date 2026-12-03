#!/usr/bin/env python
# -*- coding: utf-8 -*-

import logging
import os
import time
import unittest
from threading import Event
from unittest.mock import Mock, patch

from cleep.libs.internals.criticalresources import CriticalResources
from cleep.libs.internals.resource_catalog import (
    AUDIO_CAPTURE,
    AUDIO_PLAYBACK,
    ResourceDenyReason,
    ResourcePriority,
    make_session,
)
from cleep.libs.internals.taskfactory import TaskFactory
from cleep.libs.tests.common import get_log_level
from cleep.libs.tests.lib import TestLib

LOG_LEVEL = get_log_level()


class SyncTaskFactory:
    """Run create_task callbacks immediately; timers fire on demand."""

    def __init__(self):
        self.timers = []

    def create_task(self, interval, task, task_args=None, task_kwargs=None, end_callback=None):
        task_args = task_args or []
        task_kwargs = task_kwargs or {}
        mock = Mock()

        def start():
            task(*task_args, **task_kwargs)
            if end_callback:
                end_callback()

        mock.start = start
        mock.wait = Mock()
        return mock

    def create_timer(self, interval, task, task_args=None, task_kwargs=None):
        task_args = task_args or []
        task_kwargs = task_kwargs or {}
        mock = Mock()
        mock.interval = interval
        mock.task = task
        mock.task_args = task_args
        mock.cancelled = False

        def start():
            pass

        def cancel():
            mock.cancelled = True

        def fire():
            if not mock.cancelled:
                task(*task_args, **task_kwargs)

        mock.start = start
        mock.cancel = cancel
        mock.fire = fire
        self.timers.append(mock)
        return mock


class CriticalResourcesTests(unittest.TestCase):
    def setUp(self):
        TestLib()
        logging.basicConfig(
            level=LOG_LEVEL,
            format="%(asctime)s %(name)s:%(lineno)d %(levelname)s : %(message)s",
        )
        self.tf = SyncTaskFactory()
        self.c = CriticalResources({"task_factory": self.tf}, False)
        self.events = []

    def _handlers(self, module):
        return {
            "on_granted": lambda session: self.events.append(("granted", module, session)),
            "on_revoke_requested": lambda session: self.events.append(("revoke_requested", module, session)),
            "on_revoked": lambda session, forced=False: self.events.append(("revoked", module, session, forced)),
            "on_denied": lambda session, reason="": self.events.append(("denied", module, session, reason)),
        }

    def test_catalogue_loaded(self):
        resources = list(self.c.get_resources())
        self.assertIn(AUDIO_PLAYBACK, resources)
        self.assertIn(AUDIO_CAPTURE, resources)

    def test_register_and_acquire(self):
        self.c.register("player", self._handlers("player"))
        session = make_session("player", AUDIO_PLAYBACK)
        self.c.acquire(session)
        self.assertEqual(self.c.resources[AUDIO_PLAYBACK]["holder"], "player")
        self.assertEqual(self.events[-1][0], "granted")

    def test_register_unknown_resource(self):
        with self.assertRaises(Exception) as cm:
            self.c.register("player", self._handlers("player"), permanent_resources=("nope",))
        self.assertIn("does not exists", str(cm.exception))

    def test_register_invalid_handlers(self):
        with self.assertRaises(Exception):
            self.c.register("player", {"on_granted": None})

    def test_permanent_exclusive_first_wins(self):
        self.c.register("mic", self._handlers("mic"), permanent_resources=(AUDIO_CAPTURE,))
        self.assertTrue(self.c.is_resource_permanently_acquired(AUDIO_CAPTURE))
        with self.assertRaises(Exception) as cm:
            self.c.register(
                "other",
                self._handlers("other"),
                permanent_resources=(AUDIO_CAPTURE,),
            )
        self.assertIn("already has permanent module", str(cm.exception))
        self.assertIn("first registered wins", str(cm.exception))
        # First claimant still permanent; second never registered handlers
        self.assertEqual(self.c.resources[AUDIO_CAPTURE]["reclaim_module"], "mic")
        self.assertNotIn("other", self.c.handlers)

    def test_waiter_then_release(self):
        self.c.register("a", self._handlers("a"))
        self.c.register("b", self._handlers("b"))
        s1 = make_session("a", AUDIO_PLAYBACK)
        s2 = make_session("b", AUDIO_PLAYBACK)
        self.c.acquire(s1)
        self.c.acquire(s2)
        self.assertEqual(self.c.resources[AUDIO_PLAYBACK]["holder"], "a")
        self.assertTrue(any(e[0] == "revoke_requested" and e[1] == "a" for e in self.events))
        self.c.release(s1)
        self.assertEqual(self.c.resources[AUDIO_PLAYBACK]["holder"], "b")
        grants = [e for e in self.events if e[0] == "granted"]
        self.assertEqual(grants[-1][1], "b")

    def test_deny_higher_priority(self):
        self.c.register("high", self._handlers("high"))
        self.c.register("low", self._handlers("low"))
        s_high = make_session("high", AUDIO_PLAYBACK, priority=ResourcePriority.HIGH)
        s_low = make_session("low", AUDIO_PLAYBACK, priority=ResourcePriority.NORMAL)
        self.c.acquire(s_high)
        self.c.acquire(s_low)
        denied = [e for e in self.events if e[0] == "denied"]
        self.assertTrue(denied)
        self.assertEqual(denied[-1][3], ResourceDenyReason.HIGHER_PRIORITY)
        self.assertEqual(self.c.resources[AUDIO_PLAYBACK]["holder"], "high")

    def test_steal_after_timeout(self):
        self.c.register("a", self._handlers("a"))
        self.c.register("b", self._handlers("b"))
        s1 = make_session("a", AUDIO_PLAYBACK, timeout_s=1.0)
        s2 = make_session("b", AUDIO_PLAYBACK, timeout_s=1.0)
        self.c.acquire(s1)
        self.c.acquire(s2)
        self.assertEqual(self.c.resources[AUDIO_PLAYBACK]["holder"], "a")
        self.assertTrue(self.tf.timers)
        self.tf.timers[-1].fire()
        self.assertEqual(self.c.resources[AUDIO_PLAYBACK]["holder"], "b")
        revoked = [e for e in self.events if e[0] == "revoked"]
        self.assertTrue(revoked)
        self.assertTrue(revoked[-1][3])

    def test_multi_resource_atomic(self):
        self.c.register("voice", self._handlers("voice"))
        self.c.register("music", self._handlers("music"))
        music = make_session("music", AUDIO_PLAYBACK)
        self.c.acquire(music)
        voice = make_session(
            "voice",
            (AUDIO_PLAYBACK, AUDIO_CAPTURE),
            priority=ResourcePriority.HIGH,
        )
        self.c.acquire(voice)
        self.assertEqual(self.c.resources[AUDIO_PLAYBACK]["holder"], "music")
        self.c.release(music)
        self.assertEqual(self.c.resources[AUDIO_PLAYBACK]["holder"], "voice")
        self.assertEqual(self.c.resources[AUDIO_CAPTURE]["holder"], "voice")

    def test_reclaim_after_idle(self):
        self.c.register(
            "player",
            self._handlers("player"),
            permanent_resources=(AUDIO_PLAYBACK,),
        )
        self.assertEqual(self.c.resources[AUDIO_PLAYBACK]["holder"], "player")
        self.c.register("voice", self._handlers("voice"))
        voice = make_session("voice", AUDIO_PLAYBACK, priority=ResourcePriority.HIGH)
        self.c.acquire(voice)
        # steal so voice gets it
        self.tf.timers[-1].fire()
        self.assertEqual(self.c.resources[AUDIO_PLAYBACK]["holder"], "voice")
        voice_hold = None
        for e in self.events:
            if e[0] == "granted" and e[1] == "voice":
                voice_hold = e[2]
        self.c.release(voice_hold)
        self.assertEqual(self.c.resources[AUDIO_PLAYBACK]["holder"], "player")

    def test_double_acquire_same_module(self):
        self.c.register("a", self._handlers("a"))
        s1 = make_session("a", AUDIO_PLAYBACK)
        self.c.acquire(s1)
        before = len(self.events)
        s2 = make_session("a", AUDIO_PLAYBACK)
        self.c.acquire(s2)
        self.assertEqual(len([e for e in self.events[before:] if e[0] == "granted"]), 0)

    def test_get_status(self):
        self.c.register("a", self._handlers("a"))
        self.c.acquire(make_session("a", AUDIO_PLAYBACK))
        status = self.c.get_status()
        self.assertEqual(status[AUDIO_PLAYBACK]["holder"], "a")

    def test_legacy_register_acquire_release(self):
        acquired = []
        need = []
        self.c.register_resource("test", AUDIO_PLAYBACK, acquired.append, need.append, False)
        self.c.acquire_resource("test", AUDIO_PLAYBACK)
        self.assertEqual(self.c.resources[AUDIO_PLAYBACK]["holder"], "test")
        self.assertEqual(acquired, [AUDIO_PLAYBACK])
        self.assertTrue(self.c.release_resource("test", AUDIO_PLAYBACK))
        self.assertIsNone(self.c.resources[AUDIO_PLAYBACK]["holder"])

    def test_legacy_permanent_conflict(self):
        self.c.register_resource("test1", AUDIO_CAPTURE, Mock(), Mock(), True)
        with self.assertRaises(Exception):
            self.c.register_resource("test2", AUDIO_CAPTURE, Mock(), Mock(), True)

    def test_legacy_acquire_unknown(self):
        self.c.register_resource("test", AUDIO_PLAYBACK, Mock(), Mock())
        with self.assertRaises(Exception):
            self.c.acquire_resource("test", "a.resource")

    def test_legacy_acquire_unregistered(self):
        with self.assertRaises(Exception):
            self.c.acquire_resource("test", AUDIO_CAPTURE)

    def test_release_not_holder(self):
        self.c.register("a", self._handlers("a"))
        self.c.register("b", self._handlers("b"))
        self.c.acquire(make_session("a", AUDIO_PLAYBACK))
        self.assertFalse(self.c.release_by_module("b", AUDIO_PLAYBACK))

    def test_crash_report_on_dispatch_error(self):
        crash = Mock()
        self.c.set_crash_report(crash)

        def boom(session):
            raise RuntimeError("boom")

        self.c.register(
            "a",
            {
                "on_granted": boom,
                "on_revoke_requested": Mock(),
                "on_revoked": Mock(),
                "on_denied": Mock(),
            },
        )

        # SyncTaskFactory runs inline — exception is caught in _dispatch
        # Override create_task to raise on start
        def bad_create_task(interval, task, task_args=None, task_kwargs=None, end_callback=None):
            mock = Mock()
            mock.start.side_effect = Exception("fail start")
            return mock

        self.tf.create_task = bad_create_task
        self.c.acquire(make_session("a", AUDIO_PLAYBACK))
        self.assertTrue(crash.report_exception.called)

    def _denied_reasons(self):
        return [e[3] for e in self.events if e[0] == "denied"]

    def test_acquire_unknown_resource_denied(self):
        self.c.register("a", self._handlers("a"))
        self.c.acquire(make_session("a", "nope.resource"))
        self.assertEqual(self._denied_reasons(), [ResourceDenyReason.UNKNOWN_RESOURCE])

    def test_acquire_unregistered_module_denied(self):
        handlers = self._handlers("ghost")
        self.c.acquire(make_session("ghost", AUDIO_PLAYBACK))
        # no handlers registered: nothing dispatched, nothing granted
        self.assertEqual(self.events, [])
        self.assertIsNone(self.c.resources[AUDIO_PLAYBACK]["holder"])

        # NOT_REGISTERED is reported through the dispatcher
        with patch.object(self.c, "_dispatch") as dispatch:
            self.c.acquire(make_session("ghost", AUDIO_PLAYBACK))
        self.assertEqual(dispatch.call_args[0][1], "on_denied")
        self.assertEqual(dispatch.call_args[0][3], ResourceDenyReason.NOT_REGISTERED)
        self.assertTrue(handlers)

    def test_is_resource_permanently_acquired_unknown(self):
        with self.assertRaises(Exception) as cm:
            self.c.is_resource_permanently_acquired("nope")
        self.assertIn("does not exists", str(cm.exception))

    def test_is_resource_permanently_acquired_false(self):
        self.assertFalse(self.c.is_resource_permanently_acquired(AUDIO_PLAYBACK))

    def test_is_resource_referenced(self):
        self.assertTrue(self.c.is_resource_referenced(AUDIO_PLAYBACK))
        self.assertFalse(self.c.is_resource_referenced("nope"))

    def test_release_session_not_held(self):
        self.c.register("a", self._handlers("a"))
        self.assertFalse(self.c.release(make_session("a", AUDIO_PLAYBACK)))

    def test_release_by_module_without_resource_name(self):
        self.c.register("a", self._handlers("a"))
        self.c.acquire(make_session("a", AUDIO_PLAYBACK))
        self.assertTrue(self.c.release_by_module("a"))
        self.assertIsNone(self.c.resources[AUDIO_PLAYBACK]["holder"])

    def test_release_by_module_holds_nothing(self):
        self.c.register("a", self._handlers("a"))
        self.assertFalse(self.c.release_by_module("a"))

    def test_find_holder_session_skips_unknown_session_and_other_resource(self):
        self.c.register("a", self._handlers("a"))
        session = make_session("a", AUDIO_PLAYBACK)
        self.c.acquire(session)
        self.assertIsNone(self.c._find_holder_session("a", AUDIO_CAPTURE))
        self.c._sessions.clear()
        self.assertIsNone(self.c._find_holder_session("a", None))

    def test_register_reclaim_resources_alias(self):
        self.c.register("mic", self._handlers("mic"), reclaim_resources=[AUDIO_CAPTURE])
        self.assertTrue(self.c.is_resource_permanently_acquired(AUDIO_CAPTURE))
        self.assertEqual(self.c.resources[AUDIO_CAPTURE]["holder"], "mic")

    def test_register_permanent_same_module_twice(self):
        self.c.register("mic", self._handlers("mic"), permanent_resources=(AUDIO_CAPTURE,))
        self.c.register("mic", self._handlers("mic"), permanent_resources=(AUDIO_CAPTURE,))
        self.assertEqual(self.c.resources[AUDIO_CAPTURE]["reclaim_module"], "mic")

    def test_schedule_next_skips_held_permanent_resource(self):
        self.c.register("mic", self._handlers("mic"), permanent_resources=(AUDIO_CAPTURE,))
        events_count = len(self.events)

        self.c._schedule_next_locked()

        self.assertEqual(self.c.resources[AUDIO_CAPTURE]["holder"], "mic")
        self.assertEqual(len(self.events), events_count)

    def test_schedule_next_does_not_reclaim_resource_with_waiters(self):
        self.c.register("mic", self._handlers("mic"), permanent_resources=(AUDIO_CAPTURE,))
        state = self.c.resources[AUDIO_CAPTURE]
        state["holder"] = None
        state["wait_queue"] = [(int(ResourcePriority.NORMAL), 1, "unknown-session")]
        events_count = len(self.events)

        self.c._schedule_next_locked()

        self.assertIsNone(state["holder"])
        self.assertEqual(len(self.events), events_count)

    def test_get_status_with_waiter(self):
        self.c.register("a", self._handlers("a"))
        self.c.register("b", self._handlers("b"))
        self.c.acquire(make_session("a", AUDIO_PLAYBACK))
        waiter = make_session("b", AUDIO_PLAYBACK)
        self.c.acquire(waiter)
        status = self.c.get_status()
        self.assertEqual(status[AUDIO_PLAYBACK]["waiting"], [waiter.session_id])
        self.assertIsInstance(status[AUDIO_PLAYBACK]["holder_priority"], int)
        self.assertIsNone(status[AUDIO_CAPTURE]["holder_priority"])

    def test_enqueue_waiter_twice_no_duplicate(self):
        self.c.register("a", self._handlers("a"))
        self.c.register("b", self._handlers("b"))
        self.c.acquire(make_session("a", AUDIO_PLAYBACK))
        waiter = make_session("b", AUDIO_PLAYBACK)
        self.c.acquire(waiter)
        self.c.acquire(waiter)
        self.assertEqual(len(self.c.resources[AUDIO_PLAYBACK]["wait_queue"]), 1)

    def test_acquire_zero_timeout_steals_immediately(self):
        self.c.register("a", self._handlers("a"))
        self.c.register("b", self._handlers("b"))
        self.c.acquire(make_session("a", AUDIO_PLAYBACK))
        self.c.acquire(make_session("b", AUDIO_PLAYBACK, timeout_s=0))
        self.assertEqual(self.c.resources[AUDIO_PLAYBACK]["holder"], "b")
        revoked = [e for e in self.events if e[0] == "revoked"]
        self.assertTrue(revoked[-1][3])

    def test_steal_unknown_session_is_noop(self):
        self.c.register("a", self._handlers("a"))
        self.c._on_steal_timeout("unknown-session")
        self.assertEqual(self.events, [])

    def test_steal_when_holder_released_grants_waiter(self):
        self.c.register("a", self._handlers("a"))
        self.c.register("b", self._handlers("b"))
        self.c.acquire(make_session("a", AUDIO_PLAYBACK))
        waiter = make_session("b", AUDIO_PLAYBACK, timeout_s=1.0)
        self.c.acquire(waiter)
        # holder vanishes without scheduling (e.g. state cleared externally)
        state = self.c.resources[AUDIO_PLAYBACK]
        state["holder"] = None
        state["holder_session_id"] = None
        state["holder_priority"] = None
        self.tf.timers[-1].fire()
        self.assertEqual(state["holder"], "b")

    def test_steal_holder_session_unknown(self):
        self.c.register("a", self._handlers("a"))
        self.c.register("b", self._handlers("b"))
        holder = make_session("a", AUDIO_PLAYBACK)
        self.c.acquire(holder)
        waiter = make_session("b", AUDIO_PLAYBACK, timeout_s=1.0)
        self.c.acquire(waiter)
        self.c._sessions.pop(holder.session_id)
        self.tf.timers[-1].fire()
        self.assertEqual(self.c.resources[AUDIO_PLAYBACK]["holder"], "b")
        self.assertFalse([e for e in self.events if e[0] == "revoked"])

    def test_steal_skips_resources_held_by_self(self):
        self.c.register("b", self._handlers("b"))
        self.c.register("a", self._handlers("a"))
        self.c.acquire(make_session("b", AUDIO_CAPTURE))
        self.c.acquire(make_session("a", AUDIO_PLAYBACK))
        waiter = make_session("b", (AUDIO_CAPTURE, AUDIO_PLAYBACK), timeout_s=1.0)
        self.c.acquire(waiter)
        self.tf.timers[-1].fire()
        self.assertEqual(self.c.resources[AUDIO_PLAYBACK]["holder"], "b")
        self.assertEqual(self.c.resources[AUDIO_CAPTURE]["holder"], "b")

    def test_dispatch_missing_handler_or_module(self):
        self.c.register("a", self._handlers("a"))
        self.c._dispatch("unknown", "on_granted", None)
        del self.c.handlers["a"]["on_denied"]
        self.c._dispatch("a", "on_denied", None)
        self.assertEqual(self.events, [])

    def test_legacy_register_resource_unknown(self):
        with self.assertRaises(Exception) as cm:
            self.c.register_resource("test", "nope", Mock(), Mock())
        self.assertIn("does not exists", str(cm.exception))

    def test_legacy_register_resource_bad_callbacks(self):
        with self.assertRaises(Exception) as cm:
            self.c.register_resource("test", AUDIO_PLAYBACK, None, Mock())
        self.assertIn("Callbacks must be functions", str(cm.exception))

    def test_legacy_release_unknown(self):
        with self.assertRaises(Exception):
            self.c.release_resource("test", "nope")

    def test_legacy_handlers_revoke_and_deny(self):
        acquired = Mock()
        need_release = Mock()
        self.c.register_resource("test", AUDIO_PLAYBACK, acquired, need_release)
        self.c.register("other", self._handlers("other"))
        self.c.acquire_resource("test", AUDIO_PLAYBACK)
        # waiter asks holder to release -> on_revoke_requested
        self.c.acquire(make_session("other", AUDIO_PLAYBACK, timeout_s=1.0))
        need_release.assert_called_with(AUDIO_PLAYBACK)
        # forced steal -> on_revoked
        need_release.reset_mock()
        self.tf.timers[-1].fire()
        need_release.assert_called_with(AUDIO_PLAYBACK)
        # denied (unknown resource) -> legacy on_denied only logs
        self.c.acquire(make_session("test", "nope.resource"))

    def test_legacy_register_permanent(self):
        acquired = Mock()
        self.c.register_resource("test", AUDIO_CAPTURE, acquired, Mock(), permanent=True)
        acquired.assert_called_with(AUDIO_CAPTURE)
        self.assertTrue(self.c.is_resource_permanently_acquired(AUDIO_CAPTURE))
        # same module can re-register permanent
        self.c.register_resource("test", AUDIO_CAPTURE, acquired, Mock(), True)


class CriticalResourcesRealTaskFactoryTests(unittest.TestCase):
    """Smoke test with real TaskFactory (async callbacks)."""

    def setUp(self):
        TestLib()
        self.app_stop = Event()
        self.tf = TaskFactory({"app_stop_event": self.app_stop})
        self.c = CriticalResources({"task_factory": self.tf}, False)

    def tearDown(self):
        self.app_stop.set()

    def test_acquire_async(self):
        granted = []

        def on_granted(session):
            granted.append(session)

        self.c.register(
            "a",
            {
                "on_granted": on_granted,
                "on_revoke_requested": Mock(),
                "on_revoked": Mock(),
                "on_denied": Mock(),
            },
        )
        self.c.acquire(make_session("a", AUDIO_PLAYBACK))
        deadline = time.time() + 2
        while not granted and time.time() < deadline:
            time.sleep(0.05)
        self.assertTrue(granted)
        self.assertEqual(self.c.resources[AUDIO_PLAYBACK]["holder"], "a")
