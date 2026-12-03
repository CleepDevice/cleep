#!/usr/bin/env python
# -*- coding: utf-8 -*-

import logging
import os
import shutil
import tempfile
import unittest
from unittest.mock import Mock, patch

from cleep.libs.internals.cleepfilesystem import CleepFilesystem, ScopedCleepFilesystem
from cleep.libs.tests.common import get_log_level
from cleep.libs.tests.lib import TestLib

LOG_LEVEL = get_log_level()


class CleepFilesystemScopedTests(unittest.TestCase):
    def setUp(self):
        TestLib()
        logging.basicConfig(
            level=LOG_LEVEL,
            format="%(asctime)s %(name)s:%(lineno)d %(levelname)s : %(message)s",
        )
        self.tmp = tempfile.mkdtemp()
        self.storage = os.path.join(self.tmp, "storage")
        self.config = os.path.join(self.tmp, "etc", "app.conf")
        os.makedirs(self.storage)
        os.makedirs(os.path.dirname(self.config))
        self.parent = Mock(spec=CleepFilesystem)
        self.parent.crash_report = None
        self.parent.rw = Mock()
        self.parent.is_readonly_fs = False
        # Make isinstance checks work: use a real root instead of Mock
        self.root = CleepFilesystem()
        self.root.rw = Mock()
        self.root.is_readonly_fs = False
        self.root.open = Mock()
        self.root.write_data = Mock()
        self.root.write_json = Mock()
        self.root.copy = Mock()
        self.root.enable_write = Mock()
        self.scoped = self.root.scoped(
            "dummyapp",
            allowed_roots=[self.storage, self.config],
            policy=CleepFilesystem.POLICY_WARN,
        )

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_scoped_returns_scoped_instance(self):
        self.assertIsInstance(self.scoped, ScopedCleepFilesystem)
        self.assertIsInstance(self.scoped, CleepFilesystem)
        self.assertTrue(self.scoped.underlying is self.root)
        self.assertEqual(self.scoped.path_policy, CleepFilesystem.POLICY_WARN)

    def test_is_path_under(self):
        self.assertTrue(CleepFilesystem.is_path_under(os.path.join(self.storage, "db.sqlite"), self.storage))
        self.assertTrue(CleepFilesystem.is_path_under(self.storage, self.storage))
        self.assertFalse(CleepFilesystem.is_path_under(os.path.join(self.tmp, "other", "x"), self.storage))
        self.assertTrue(CleepFilesystem.is_path_under(self.config, self.config))

    def test_write_inside_allowed_no_warning(self):
        path = os.path.join(self.storage, "data.bin")
        with patch.object(self.scoped.logger, "warning") as warn:
            self.scoped.write_data(path, "x")
            warn.assert_not_called()
        self.root.write_data.assert_called_with(path, "x", None)

    def test_write_outside_warns_and_continues(self):
        path = os.path.join(self.tmp, "escape.txt")
        with patch.object(self.scoped.logger, "warning") as warn:
            self.scoped.write_data(path, "x")
            warn.assert_called()
            self.assertIn("outside allowed dirs", warn.call_args[0][0])
        self.root.write_data.assert_called_with(path, "x", None)

    def test_write_outside_deny_raises(self):
        scoped = self.root.scoped(
            "dummyapp",
            allowed_roots=[self.storage],
            policy=CleepFilesystem.POLICY_DENY,
        )
        path = os.path.join(self.tmp, "escape.txt")
        with self.assertRaises(PermissionError):
            scoped.write_data(path, "x")
        self.root.write_data.assert_not_called()

    def test_open_read_outside_allowed(self):
        path = "/etc/hostname"
        self.scoped.open(path, "r")
        self.root.open.assert_called_with(path, "r", None)

    def test_open_write_outside_warns(self):
        path = os.path.join(self.tmp, "escape.txt")
        with patch.object(self.scoped.logger, "warning") as warn:
            self.scoped.open(path, "w")
            warn.assert_called()
        self.root.open.assert_called_with(path, "w", None)

    def test_copy_checks_destination_only(self):
        src = "/tmp/download.bin"
        dst = os.path.join(self.storage, "download.bin")
        with patch.object(self.scoped.logger, "warning") as warn:
            self.scoped.copy(src, dst)
            warn.assert_not_called()
        self.root.copy.assert_called_with(src, dst)

    def test_enable_write_forwards_to_parent(self):
        self.scoped.enable_write(root=True)
        self.root.enable_write.assert_called_with(root=True, boot=False)

    def test_invalid_policy(self):
        with self.assertRaises(ValueError):
            self.root.scoped("x", policy="nope")

    def test_nested_scoped_uses_root_parent(self):
        nested = self.scoped.scoped(
            "other",
            allowed_roots=[self.storage],
            policy=CleepFilesystem.POLICY_WARN,
        )
        self.assertTrue(nested.underlying is self.root)

    def test_nested_scoped_constructor_unwraps_parent(self):
        nested = ScopedCleepFilesystem(self.scoped, "other", [self.storage], CleepFilesystem.POLICY_WARN)
        self.assertTrue(nested.underlying is self.root)
        self.assertTrue(nested.underlying is not self.scoped)

    def test_policy_off_allows_everything(self):
        scoped = self.root.scoped("dummyapp", allowed_roots=[self.storage], policy=CleepFilesystem.POLICY_OFF)
        outside = os.path.join(self.tmp, "escape.txt")
        self.assertTrue(scoped.is_path_allowed(outside))
        with patch.object(scoped.logger, "warning") as warn:
            scoped.write_data(outside, "x")
            warn.assert_not_called()
        self.root.write_data.assert_called_with(outside, "x", None)

    def test_empty_roots_allows_everything(self):
        scoped = self.root.scoped("dummyapp", allowed_roots=[], policy=CleepFilesystem.POLICY_DENY)
        outside = os.path.join(self.tmp, "escape.txt")
        self.assertTrue(scoped.is_path_allowed(outside))
        scoped.write_data(outside, "x")
        self.root.write_data.assert_called_with(outside, "x", None)

    def test_is_path_allowed_outside_with_roots(self):
        self.assertFalse(self.scoped.is_path_allowed(os.path.join(self.tmp, "other")))
        self.assertTrue(self.scoped.is_path_allowed(os.path.join(self.storage, "sub", "file")))


class ScopedDelegationTests(unittest.TestCase):
    """Scoped wrapper delegation to a mocked parent (WARN and DENY policies)."""

    def setUp(self):
        TestLib()
        logging.basicConfig(
            level=LOG_LEVEL,
            format="%(asctime)s %(name)s:%(lineno)d %(levelname)s : %(message)s",
        )
        self.tmp = tempfile.mkdtemp()
        self.storage = os.path.join(self.tmp, "storage")
        os.makedirs(self.storage)
        self.inside = os.path.join(self.storage, "inside")
        self.outside = os.path.join(self.tmp, "outside")

        self.root = CleepFilesystem()
        self.root.rw = Mock()
        self.root.is_readonly_fs = False
        for name in (
            "set_crash_report",
            "enable_write",
            "disable_write",
            "open",
            "close",
            "write_data",
            "write_json",
            "read_data",
            "read_json",
            "rename",
            "move",
            "copy",
            "copy_dir",
            "ln",
            "remove",
            "rm",
            "rmdir",
            "mkdir",
            "mkdirs",
            "exists",
            "rsync",
            "get_default_encoding",
        ):
            setattr(self.root, name, Mock(name=name))
        self.warn_scoped = self.root.scoped("dummyapp", [self.storage], CleepFilesystem.POLICY_WARN)
        self.deny_scoped = self.root.scoped("dummyapp", [self.storage], CleepFilesystem.POLICY_DENY)

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_set_crash_report(self):
        crash_report = Mock()
        self.warn_scoped.set_crash_report(crash_report)
        self.root.set_crash_report.assert_called_once_with(crash_report)
        self.assertTrue(self.warn_scoped.crash_report is crash_report)

    def test_disable_write(self):
        self.root.disable_write.return_value = "ret"
        self.assertEqual(self.warn_scoped.disable_write(root=False, boot=True), "ret")
        self.root.disable_write.assert_called_once_with(root=False, boot=True)

    def test_close(self):
        fd = Mock()
        self.root.close.return_value = "closed"
        self.assertEqual(self.warn_scoped.close(fd), "closed")
        self.root.close.assert_called_once_with(fd)

    def test_read_data_no_check(self):
        self.root.read_data.return_value = "data"
        self.assertEqual(self.deny_scoped.read_data(self.outside, "utf8"), "data")
        self.root.read_data.assert_called_once_with(self.outside, "utf8")

    def test_read_json_no_check(self):
        self.root.read_json.return_value = {"a": 1}
        self.assertEqual(self.deny_scoped.read_json(self.outside), {"a": 1})
        self.root.read_json.assert_called_once_with(self.outside, None)

    def test_exists_no_check(self):
        self.root.exists.return_value = True
        self.assertTrue(self.deny_scoped.exists(self.outside))
        self.root.exists.assert_called_once_with(self.outside)

    def test_get_default_encoding(self):
        self.root.get_default_encoding.return_value = "utf-8"
        self.assertEqual(self.warn_scoped.get_default_encoding(), "utf-8")
        self.root.get_default_encoding.assert_called_once_with()

    def test_write_json_checked(self):
        self.warn_scoped.write_json(self.inside, {"a": 1})
        self.root.write_json.assert_called_once_with(self.inside, {"a": 1}, None)
        with self.assertRaises(PermissionError):
            self.deny_scoped.write_json(self.outside, {})

    def test_open_deny_write_outside(self):
        with self.assertRaises(PermissionError):
            self.deny_scoped.open(self.outside, "w")
        self.root.open.assert_not_called()
        self.deny_scoped.open(self.outside, "r")
        self.root.open.assert_called_once_with(self.outside, "r", None)

    def test_dst_methods_warn_and_delegate(self):
        """Methods whose destination is checked: warn outside, delegate always."""
        cases = [
            ("rename", (self.inside, self.outside), (self.inside, self.outside), {}),
            ("move", (self.inside, self.outside), (self.inside, self.outside), {}),
            ("copy", (self.inside, self.outside), (self.inside, self.outside), {}),
            ("copy_dir", (self.inside, self.outside), (self.inside, self.outside), {}),
            ("ln", (self.inside, self.outside), (self.inside, self.outside), {"force": False}),
            ("rsync", (self.inside, self.outside), (self.inside, self.outside), {"options": '-ah --delete --exclude=".*"'}),
        ]
        for name, args, expected_args, expected_kwargs in cases:
            with self.subTest(method=name):
                with patch.object(self.warn_scoped.logger, "warning") as warn:
                    getattr(self.warn_scoped, name)(*args)
                    warn.assert_called_once()
                    self.assertIn(name, warn.call_args[0][0])
                getattr(self.root, name).assert_called_once_with(*expected_args, **expected_kwargs)

    def test_dst_methods_deny(self):
        for name in ("rename", "move", "copy", "copy_dir", "ln", "rsync"):
            with self.subTest(method=name):
                with self.assertRaises(PermissionError):
                    getattr(self.deny_scoped, name)(self.inside, self.outside)
                getattr(self.root, name).assert_not_called()

    def test_dst_methods_inside_no_warning(self):
        dst = os.path.join(self.storage, "dst")
        for name in ("rename", "move", "copy", "copy_dir", "ln", "rsync"):
            with self.subTest(method=name):
                with patch.object(self.warn_scoped.logger, "warning") as warn:
                    getattr(self.warn_scoped, name)(self.outside, dst)
                    warn.assert_not_called()
                getattr(self.root, name).assert_called_once()

    def test_ln_force_and_rsync_options_forwarded(self):
        self.warn_scoped.ln(self.inside, os.path.join(self.storage, "lnk"), force=True)
        self.root.ln.assert_called_once_with(self.inside, os.path.join(self.storage, "lnk"), force=True)
        self.warn_scoped.rsync(self.inside, os.path.join(self.storage, "d"), options="-a")
        self.root.rsync.assert_called_once_with(self.inside, os.path.join(self.storage, "d"), options="-a")

    def test_path_methods_warn_and_delegate(self):
        for name in ("remove", "rm", "rmdir", "mkdirs"):
            with self.subTest(method=name):
                with patch.object(self.warn_scoped.logger, "warning") as warn:
                    getattr(self.warn_scoped, name)(self.outside)
                    warn.assert_called_once()
                getattr(self.root, name).assert_called_once_with(self.outside)

    def test_path_methods_deny(self):
        for name in ("remove", "rm", "rmdir", "mkdirs", "mkdir"):
            with self.subTest(method=name):
                with self.assertRaises(PermissionError):
                    getattr(self.deny_scoped, name)(self.outside)
                getattr(self.root, name).assert_not_called()

    def test_path_methods_inside_no_warning(self):
        for name in ("remove", "rm", "rmdir", "mkdirs"):
            with self.subTest(method=name):
                with patch.object(self.warn_scoped.logger, "warning") as warn:
                    getattr(self.warn_scoped, name)(self.inside)
                    warn.assert_not_called()
                getattr(self.root, name).assert_called_once_with(self.inside)

    def test_mkdir_warn_and_recursive(self):
        with patch.object(self.warn_scoped.logger, "warning") as warn:
            self.warn_scoped.mkdir(self.outside, recursive=True)
            warn.assert_called_once()
        self.root.mkdir.assert_called_once_with(self.outside, recursive=True)

        self.root.mkdir.reset_mock()
        self.warn_scoped.mkdir(self.inside)
        self.root.mkdir.assert_called_once_with(self.inside, recursive=False)

    def test_scoped_default_policy_from_scoped_view(self):
        nested = self.warn_scoped.scoped("other", [self.storage])
        self.assertTrue(nested.underlying is self.root)
        self.assertEqual(nested.path_policy, CleepFilesystem.POLICY_WARN)

    def test_default_policy_when_none(self):
        scoped = ScopedCleepFilesystem(self.root, "dummyapp", [self.storage], None)
        self.assertEqual(scoped.path_policy, CleepFilesystem.POLICY_WARN)
