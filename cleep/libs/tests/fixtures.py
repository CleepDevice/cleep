# -*- coding: utf-8 -*-
"""
Pytest fixtures for Cleep module tests.

Registered from core ``cleep/tests/conftest.py`` via::

    pytest_plugins = ("cleep.libs.tests.fixtures",)

Apps can also register the same plugin in their own conftest.
"""

import pytest

from cleep.libs.tests.session import TestSession


@pytest.fixture
def cleep_session():
    """Bare TestSession (no unittest.TestCase) for pytest-style tests."""
    return TestSession()
