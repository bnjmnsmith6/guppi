"""Spec 3.2 step 7 pin: the sender's printed failure words are exactly argv, key, config, seq, entity, send, error.

Each word is produced by driving push.main through one failure; nothing reaches stdout and nothing is sent.
The spec's list is read from the spec text and compared with the words printed.  Offline, synthetic.
"""
from __future__ import annotations

import io
import re
import urllib.error

from r0_helpers import ENTITY, REPO, FakeOpener, make_base

from guppi.r0.ha import push

SPEC = REPO / "docs" / "integration" / "R0-TV-READONLY-SPEC.md"
WORDS = ("argv", "key", "config", "seq", "entity", "send", "error")


def _run(base, argv, opener=None):
    opener = FakeOpener() if opener is None else opener
    out, err = io.StringIO(), io.StringIO()
    code = push.main(argv, base_dir=base, opener=opener, out=out, err=err)
    return code, out.getvalue(), err.getvalue(), opener


def _printed_words(tmp_path, monkeypatch):
    got = {}
    good = ["change", ENTITY, "playing"]

    def case(name, base, argv=good, opener=None):
        code, out, err, op = _run(base, argv, opener)
        assert out == ""
        got[name] = (code, err)
        return op

    case("argv", make_base(tmp_path / "a"), argv=["bad"])
    case("key", make_base(tmp_path / "k", key=None))
    case("config", make_base(tmp_path / "c", config=...))
    seq_base = make_base(tmp_path / "s")
    (seq_base / "seq.json").write_text("")
    case("seq", seq_base)
    case("entity", make_base(tmp_path / "e"), argv=["change", "media_player.other_tv", "playing"])
    case("send", make_base(tmp_path / "n"), opener=FakeOpener(fail=urllib.error.URLError("down")))
    with monkeypatch.context() as m:
        m.setattr(push, "build_body", lambda *a, **k: 1 / 0)
        case("error", make_base(tmp_path / "x"))
    return got


def test_step_7_every_failure_prints_exactly_one_fixed_word(tmp_path, monkeypatch):
    for d in "akcsenx":
        (tmp_path / d).mkdir()
    got = _printed_words(tmp_path, monkeypatch)
    assert {name: err for name, (_, err) in got.items()} == {w: w + "\n" for w in WORDS}
    assert {name: code for name, (code, _) in got.items()} == {
        "argv": push.EXIT_ARGV, "key": push.EXIT_KEY, "config": push.EXIT_CONFIG, "seq": push.EXIT_SEQ,
        "entity": push.EXIT_ENTITY, "send": push.EXIT_SEND, "error": push.EXIT_ERROR}


def test_step_7_the_spec_lists_exactly_the_printed_words():
    text = SPEC.read_text(encoding="utf-8")
    step = re.search(r"^7\. \*\*Stay quiet\.\*\*(.*?)(?=^\S|\n\n)", text, re.M | re.S)
    assert step, "spec 3.2 step 7 not found"
    listed = re.search(r"one fixed word on failure \(([^)]*)\)", " ".join(step.group(1).split()))
    assert listed, "step 7 failure-word list not found"
    assert tuple(re.findall(r"`([a-z]+)`", listed.group(1))) == WORDS


def test_step_7_push_py_raises_no_other_word():
    src = (REPO / "src" / "guppi" / "r0" / "ha" / "push.py").read_text(encoding="utf-8")
    raised = set(re.findall(r'Refused\("([a-z]+)"', src)) | set(re.findall(r'err\.write\("([a-z]+)\\n"\)', src))
    raised |= {w for w in ("key", "config") if f'"{w}", EXIT_' in src}
    assert raised == set(WORDS)
