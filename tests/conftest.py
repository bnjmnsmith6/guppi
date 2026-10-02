from __future__ import annotations

import pytest

from synthetic import CANONICAL, PERMUTED, FakeClock, build_world


@pytest.fixture
def clock() -> FakeClock:
    return FakeClock()


@pytest.fixture
def db_path(tmp_path):
    return tmp_path / "evidence.db"


@pytest.fixture(params=[CANONICAL, PERMUTED], ids=["canonical-ids", "permuted-ids"])
def ids(request):
    """Every test taking this fixture runs twice: once with natural names, once with all identifiers, property
    names and the canonical unit renamed.  A kernel that hard-codes anything about a source fails the second run."""
    return request.param


@pytest.fixture
def world(db_path, clock, ids):
    w = build_world(db_path, clock, ids)
    yield w
    w.kernel.close()
