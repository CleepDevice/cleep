#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""Shared helpers for functional tests (real OS binaries / system files)."""

import logging
import os

from cleep.libs.tests.lib import TestLib
from cleep.libs.tests.common import get_log_level
from cleep.libs.commands.iw import Iw
from cleep.libs.commands.iwconfig import Iwconfig
from cleep.libs.internals.cleepfilesystem import CleepFilesystem

LOG_LEVEL = get_log_level()

# CleepOS/bullseye: /boot/*.txt. Bookworm+ hosts: /boot/firmware/*.txt.
# Core CI remaps firmware → /boot via Woodpecker volumes (iso Bullseye); this helper
# remains for local functionals on a Bookworm host without that remap.
# Drop /boot/firmware from the search when CleepOS prod moves to Bookworm/Trixie.
_BOOT_BASES = ("/boot", "/boot/firmware")


def setup_functional(test_case):
    """Gate on CLEEP_FUNCTIONAL_TESTS and configure logging."""
    TestLib(test_case).set_functional_tests()
    logging.basicConfig(
        level=LOG_LEVEL,
        format="%(asctime)s %(name)s:%(lineno)d %(levelname)s : %(message)s",
    )


def cleep_filesystem():
    """Real CleepFilesystem for read-only system config probes."""
    return CleepFilesystem()


def resolve_boot_file(filename, needles=()):
    """
    Return the first usable boot config path for filename.

    When needles is set, only a non-empty file containing at least one needle
    matches (so empty /boot stubs lose to /boot/firmware). Without needles,
    returns the first existing path (including empty stubs).
    """
    first_existing = None
    for base in _BOOT_BASES:
        path = os.path.join(base, filename)
        if not os.path.isfile(path):
            continue
        if first_existing is None:
            first_existing = path
        if not needles:
            return path
        try:
            with open(path, "r", encoding="utf-8", errors="replace") as handle:
                data = handle.read()
        except OSError:
            continue
        if data.strip() and any(token in data for token in needles):
            return path
    return None if needles else first_existing


def first_wifi_interface():
    """Best-effort wifi iface from iw/iwconfig; None if none."""
    adapters = Iw().get_adapters()
    if adapters:
        return next(iter(adapters.keys()))
    interfaces = Iwconfig().get_interfaces()
    if interfaces:
        return next(iter(interfaces.keys()))
    return None
