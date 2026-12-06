#!/usr/bin/env python
# -*- coding: utf-8 -*-

import logging
import os
import time
import unittest
from threading import Event
from unittest.mock import Mock

from cleep.libs.internals.task import CountTask, Task
from cleep.libs.tests.common import get_log_level
from cleep.libs.tests.lib import TestLib

LOG_LEVEL = get_log_level()


class TaskTests(unittest.TestCase):

    def setUp(self):
        logging.basicConfig(level=LOG_LEVEL, format="%(asctime)s %(name)s:%(lineno)d %(levelname)s : %(message)s")
        TestLib()

    def tearDown(self):
        pass

    def _init_context(self, interval=0.5, logger=None, task=None, task_args=None, task_kwargs=None, count=0, end_callback=None):
        logger = logger if logger is not None else logging.getLogger("TestTask")
        self.app_stop_event = Event()
        if count == 0:
            logging.debug("Init Task")
            self.t = Task(
                interval=interval,
                task=task,
                logger=logger,
                app_stop_event=self.app_stop_event,
                task_args=task_args,
                task_kwargs=task_kwargs,
                end_callback=end_callback,
            )
        else:
            logging.debug("Init CountTask")
            self.t = CountTask(
                interval=interval,
                task=task,
                logger=logger,
                app_stop_event=self.app_stop_event,
                task_args=task_args,
                task_kwargs=task_kwargs,
                count=count,
                end_callback=end_callback,
            )

    def test_task(self):
        def delay():
            time.sleep(0.5)

        task = Mock(side_effect=delay)
        self._init_context(task=task)

        self.t.start()
        time.sleep(0.25)
        self.t.wait()
        time.sleep(0.25)
        self.t.wait()
        time.sleep(0.25)
        self.t.wait()
        time.sleep(0.25)
        self.assertTrue(self.t.is_running())
        self.t.stop()

        self.assertTrue(task.called)
        self.assertEqual(task.call_count, 4)

    def test_task_list_parameters(self):
        task = Mock()
        args = ["a string", 666]
        self._init_context(task=task, task_args=args)

        self.t.start()
        self.t.wait()
        self.t.stop()

        logging.debug("args: %s" % str(task.call_args))
        self.assertEqual(task.call_args[0], (args[0], args[1]))

    def test_task_dict_parameters(self):
        task = Mock()
        kwargs = {
            "string": "a string",
            "number": 666,
        }
        self._init_context(task=task, task_kwargs=kwargs)

        self.t.start()
        self.t.wait()
        self.t.stop()

        logging.debug("Args: %s" % str(task.call_args[0]))
        self.assertEqual(task.call_args[0], ())
        logging.debug("Kwargs: %s" % str(task.call_args[1]))
        self.assertEqual(task.call_args[1], kwargs)

    def test_task_no_interval(self):
        task = Mock()
        self._init_context(interval=None, task=task)

        self.t.start()
        self.t.wait()

        self.assertFalse(self.t.is_running())
        self.assertTrue(task.called)
        self.assertEqual(task.call_count, 1)

    def test_task_restart_task(self):
        task = Mock()
        self._init_context(task=task)

        self.t.start()
        self.t.wait()
        self.t.start()
        self.t.wait()
        self.t.stop()

        self.assertFalse(self.t.is_running())
        self.assertTrue(task.called)
        self.assertEqual(task.call_count, 2)

    def test_task_exception(self):
        task = Mock(side_effect=Exception("Test"))
        self._init_context(task=task)

        self.t.start()
        self.t.wait()

        self.assertFalse(self.t.is_running())
        self.assertTrue(task.called)
        self.assertEqual(task.call_count, 1)

    def test_task_end_callback(self):
        task = Mock()
        mock_endcb = Mock()
        self._init_context(interval=None, task=task, end_callback=mock_endcb)

        self.t.start()
        time.sleep(0.5)
        self.t.wait()

        self.assertFalse(self.t.is_running())
        self.assertTrue(mock_endcb.called)

    def test_cancel_task(self):
        task = Mock()
        mock_endcb = Mock()
        self._init_context(interval=2.5, task=task, end_callback=mock_endcb)

        self.t.start()
        time.sleep(1.75)
        self.t.stop()

        self.assertFalse(mock_endcb.called)

    def test_start_task_with_cleep_stopped(self):
        task = Mock()
        self._init_context(task=task, interval=0.25, count=4)
        self.app_stop_event.set()

        self.t.start()

        self.assertEqual(task.call_count, 0)

    def test_count_task(self):
        task = Mock()
        self._init_context(task=task, interval=0.25, count=4)
        self.t.start()
        self.t.wait()

        self.assertEqual(task.call_count, 4)

    def test_count_task_end_callback(self):
        task = Mock()
        mock_endcb = Mock()
        self._init_context(task=task, interval=0.25, count=4, end_callback=mock_endcb)
        self.t.start()
        self.t.wait()

        self.assertEqual(mock_endcb.call_count, 1)
        self.assertEqual(task.call_count, 4)
