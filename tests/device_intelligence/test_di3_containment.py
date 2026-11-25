"""DI-3 (offline observation tracking): templates, authority surface, determinism (plan T3-40..42).  Written before the code."""
from __future__ import annotations

import ast
import dataclasses
from datetime import datetime
from pathlib import Path

import pytest

import di2_world as h
import di3_text as oracle
import di3_world as d
from guppi.awareness import tracking as tr

SRC = Path(tr.__file__)


def test_t3_40_templates_are_the_frozen_table():
    table = oracle.frozen()
    assert {k: list(v) for k, v in tr.TRACK_TEMPLATES.items()} == table["templates"]
    assert {k: sorted(v) for k, v in tr.TRACK_VOCAB.items()} == {k: sorted(v) for k, v in table["vocab"].items()}
    for tid, (kind, text) in tr.TRACK_TEMPLATES.items():
        said = oracle.bare(text).lower()
        for word in oracle.FORBIDDEN:
            assert word not in said, (tid, word)


def test_t3_40b_a_line_refuses_a_wrong_slot_or_word():
    with pytest.raises(ValueError):
        tr.line("TR_FU_NONE")
    with pytest.raises(ValueError):
        tr.line("TR_PWR_NOT_CURRENT", name='"x"', status="off")


def test_t3_41_no_authority_surface():
    banned = ("actionable", "action", "approve", "grant", "command")
    for name in dir(tr):
        obj = getattr(tr, name)
        if dataclasses.is_dataclass(obj) and isinstance(obj, type) and obj.__module__ == tr.__name__:
            for f in dataclasses.fields(obj):
                assert not any(b in f.name.lower() for b in banned), (name, f.name)
    tree = ast.parse(SRC.read_text())
    mods = {n.module for n in ast.walk(tree) if isinstance(n, ast.ImportFrom) and n.module} | \
           {a.name for n in ast.walk(tree) if isinstance(n, ast.Import) for a in n.names}
    assert not any(m.startswith(("guppi.everyday", "guppi.eligibility", "guppi.device_intelligence", "guppi.r0")) for m in mods)


def _scene(tmp_path):
    s0 = d.snap(h.fresh_all(h.at(0), media="playing", draw=None, load="off", tv_power="on"), "s0",
                events=[d.cmd(d.TV_MEDIA, h.at(1), "media_player")])
    s1 = d.snap([h.st(d.PLUG_LOAD, "on", h.at(8)), h.st(d.TV_MEDIA, "paused", h.at(8))], "s1")
    return h.scene(tmp_path, [(h.at(5), s0), (h.at(10), s1)])


def test_t3_42_deterministic_and_explicit_now(tmp_path):
    a, b = _scene(tmp_path / "a"), _scene(tmp_path / "b")
    now = h.at(12)
    for fn in (tr.silence_lines, tr.followup_lines):
        assert fn(a, now=now) == fn(b, now=now)
    assert tr.power_lines(a, "tv_a", now=now) == tr.power_lines(b, "tv_a", now=now)
    assert tr.followups(a, now=now) == tr.followups(b, now=now)
    naive = datetime(2026, 11, 1, 20, 0, 12)
    for call in (lambda: tr.silence(a, now=naive), lambda: tr.followups(a, now=naive), lambda: tr.power_basis(a, "tv_a", now=naive)):
        with pytest.raises(ValueError):
            call()
    with pytest.raises(ValueError):
        tr.power_basis(a, "no_such_resource", now=now)
