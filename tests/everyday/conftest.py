from __future__ import annotations


import everyday_cases

COLLECTED_CASES: set[str] = set()


def pytest_configure(config):
    config.addinivalue_line("markers", "case(id): the pre-registered Everyday 0.1 case this test realises (tests/everyday/cases.json)")


def pytest_collection_modifyitems(items):
    known = everyday_cases.load()
    for item in items:
        for mark in item.iter_markers("case"):
            cid = mark.args[0]
            assert cid in known, f"{item.nodeid}: unknown case id {cid!r}"
            COLLECTED_CASES.add(cid)
