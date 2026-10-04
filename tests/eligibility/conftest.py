"""Worlds shared by the B-F2-5 tests.  Built once per session and only read; a test that adds evidence builds its own."""
from __future__ import annotations

import pytest

import bf25_support as B
import exp02_support as E


@pytest.fixture(scope="session")
def documented():
    world, receipts, ids = E.documented_world()
    return world, receipts, ids


@pytest.fixture(scope="session")
def online():
    return B.online_world()


@pytest.fixture(scope="session")
def split():
    return B.split_world()
