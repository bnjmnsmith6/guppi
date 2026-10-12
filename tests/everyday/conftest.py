from __future__ import annotations

import socket

import pytest

import everyday_cases

COLLECTED_CASES: set[str] = set()
NETWORK_ATTEMPTS: list[str] = []            # AC6 / E5: every attempt to touch the network during the run, counted and refused


def pytest_configure(config):
    config.addinivalue_line("markers", "case(id): the pre-registered Everyday 0.1 case this test realises (tests/everyday/cases.json)")


def pytest_collection_modifyitems(items):
    known = everyday_cases.load()
    for item in items:
        for mark in item.iter_markers("case"):
            cid = mark.args[0]
            assert cid in known, f"{item.nodeid}: unknown case id {cid!r}"
            COLLECTED_CASES.add(cid)


@pytest.fixture(autouse=True)
def _network_is_blocked(monkeypatch):
    def refuse(name):
        def blocked(*args, **kwargs):
            NETWORK_ATTEMPTS.append(name)
            raise OSError(f"the network is blocked in this test run ({name})")
        return blocked

    monkeypatch.setattr(socket, "socket", refuse("socket.socket"))
    monkeypatch.setattr(socket, "create_connection", refuse("create_connection"))
    monkeypatch.setattr(socket, "getaddrinfo", refuse("getaddrinfo"))
    yield


@pytest.fixture(params=[__import__("sim_ha.kernel_world", fromlist=["x"]).CANONICAL, __import__("sim_ha.kernel_world", fromlist=["x"]).PERMUTED],
                ids=["canonical-ids", "permuted-ids"])
def make_rig(request, tmp_path):
    """Builds the household; every test using it runs twice, once with every identifier and label renamed (F5)."""
    from rig import Rig
    made = []

    def make(**kwargs):
        rig = Rig(tmp_path, ids=request.param, **kwargs)
        made.append(rig)
        return rig

    yield make
    for rig in made:
        rig.close()
