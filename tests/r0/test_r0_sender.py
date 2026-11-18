"""R0-PR1: the HA-side sender `push.py` (spec section 3.2; tests R0-TV-26 and the sender half of R0-TV-15).  Written before push.py."""
from __future__ import annotations

import ast
import hashlib
import hmac
import io
import json
import os
import sys
import urllib.error
import urllib.request
from datetime import datetime, timezone

import pytest

from r0_helpers import ENTITY, GOLDEN, REPO, THROWAWAY_KEY, URL, FakeOpener, headers_lower, make_base, parse_utc

from guppi.r0.ha import push

PUSH_PY = REPO / "src" / "guppi" / "r0" / "ha" / "push.py"
NOW = parse_utc(GOLDEN["now_utc"])


def run(base, argv, *, opener=None, now=NOW):
    opener = FakeOpener() if opener is None else opener
    out, err = io.StringIO(), io.StringIO()
    code = push.main(argv, base_dir=base, clock=lambda: now, opener=opener, out=out, err=err)
    return code, opener, out.getvalue(), err.getvalue()


# ---- R0-TV-26: the golden fixture -------------------------------------------------------------------------------------------

def test_r0_tv_26_golden_body_and_signature(tmp_path):
    base = make_base(tmp_path, seq=GOLDEN["seq_file_before"])
    code, opener, out, err = run(base, GOLDEN["argv"])
    assert (code, out, err) == (0, "", "")
    assert len(opener.calls) == 1
    req, timeout = opener.calls[0]
    assert req.data == GOLDEN["body"].encode("ascii")
    assert req.get_method() == "POST" and req.full_url == GOLDEN["request"]["url"]
    assert timeout == GOLDEN["request"]["timeout_s"] == 5
    want = {k.lower(): v for k, v in GOLDEN["request"]["headers"].items()}
    assert headers_lower(req) == want
    assert json.loads((base / "seq.json").read_text()) == GOLDEN["seq_file_after"]


def test_r0_tv_26_signed_bytes_are_the_sent_bytes(tmp_path):
    """Independent oracle: recompute the HMAC over exactly the bytes handed to the opener."""
    key = os.urandom(32)
    base = make_base(tmp_path, key=key)
    for argv in (["change", "paused"], ["heartbeat", "idle"], ["change", "other_state"]):
        code, opener, _, _ = run(base, argv)
        assert code == 0
        req, _ = opener.calls[0]
        sig = headers_lower(req)["x-guppi-r0-sig"]
        assert sig == "v1=" + hmac.new(key, req.data, hashlib.sha256).hexdigest()
        body = json.loads(req.data)
        assert req.data == json.dumps(body, sort_keys=True, separators=(",", ":"), ensure_ascii=True).encode()
        assert set(body) == {"format", "entity_id", "state", "kind", "epoch", "seq", "sent_at"}
        assert (body["kind"], body["state"], body["entity_id"]) == (argv[0], argv[1], ENTITY)


def test_r0_tv_26_the_body_is_built_once(tmp_path, monkeypatch):
    base = make_base(tmp_path)
    calls = []
    real = push.build_body
    monkeypatch.setattr(push, "build_body", lambda *a, **k: calls.append(1) or real(*a, **k))
    code, opener, _, _ = run(base, ["change", "playing"])
    assert code == 0 and calls == [1] and len(opener.calls) == 1


def test_r0_tv_26_sent_at_and_seq_come_from_the_script(tmp_path):
    base = make_base(tmp_path)
    t1 = datetime(2026, 11, 18, 19, 0, 0, 5, tzinfo=timezone.utc)
    _, o1, _, _ = run(base, ["change", "playing"], now=t1)
    _, o2, _, _ = run(base, ["heartbeat", "playing"], now=t1)
    b1, b2 = (json.loads(o.calls[0][0].data) for o in (o1, o2))
    assert b1["sent_at"] == "2026-11-18T19:00:00.000005Z"
    assert (b1["seq"], b2["seq"]) == (1, 2) and b1["epoch"] == b2["epoch"]
    assert len(b1["epoch"]) == 16 and int(b1["epoch"], 16) >= 0 and b1["epoch"] == b1["epoch"].lower()
    assert type(b1["seq"]) is int


# ---- argv: exactly [kind, state] --------------------------------------------------------------------------------------------

@pytest.mark.parametrize("argv", [
    [], ["change"], ["change", "playing", "extra"], ["toggle", "playing"], ["Change", "playing"], ["change", ""],
    ["change", "Playing"], ["change", "play ing"], ["change", "playing\n"], ["change", "a" * 33], ["change", "x-y"],
    ["change", "pläying"], ["change", "1"], ["heartbeat", "{{ x }}"], ["change", "playing;"],
])
def test_bad_argv_refused_without_sending(tmp_path, argv):
    base = make_base(tmp_path)
    code, opener, out, err = run(base, argv)
    assert code == push.EXIT_ARGV and opener.calls == [] and out == "" and err == "argv\n"
    assert not (base / "seq.json").exists()


@pytest.mark.parametrize("state", ["playing", "paused", "idle", "buffering", "off", "standby", "on", "unavailable", "unknown",
                                   "a" * 32, "_"])
def test_well_shaped_states_are_sent_as_is(tmp_path, state):
    code, opener, _, _ = run(make_base(tmp_path), ["change", state])
    assert code == 0 and json.loads(opener.calls[0][0].data)["state"] == state


# ---- key and config files ---------------------------------------------------------------------------------------------------

@pytest.mark.parametrize("kw", [dict(key=None), dict(key=b""), dict(key=b"\x01" * 31), dict(key=b"\x01" * 33),
                                dict(key_mode=0o640), dict(key_mode=0o604), dict(key_mode=0o660)], ids=str)
def test_bad_key_refused_without_sending(tmp_path, kw):
    base = make_base(tmp_path, **kw)
    code, opener, out, err = run(base, ["change", "playing"])
    assert code == push.EXIT_KEY and opener.calls == [] and (out, err) == ("", "key\n")


def test_symlinked_key_refused(tmp_path):
    base = make_base(tmp_path, key=None)
    real = tmp_path / "elsewhere.key"
    real.write_bytes(THROWAWAY_KEY)
    os.chmod(real, 0o600)
    (base / "r0.key").symlink_to(real)
    code, opener, _, err = run(base, ["change", "playing"])
    assert code == push.EXIT_KEY and opener.calls == [] and err == "key\n"


def test_key_directory_refused(tmp_path):
    base = make_base(tmp_path, key=None)
    (base / "r0.key").mkdir()
    code, opener, _, _ = run(base, ["change", "playing"])
    assert code == push.EXIT_KEY and opener.calls == []


@pytest.mark.parametrize("cfg", [
    ..., "not json", "[]", {"entity_id": ENTITY}, {"url": URL}, {"entity_id": ENTITY, "url": URL, "extra": 1},
    '{"entity_id": "media_player.example_tv", "entity_id": "media_player.other", "url": "http://192.0.2.10:8765/guppi-r0"}',
    {"entity_id": ["media_player.a", "media_player.b"], "url": URL}, {"entity_id": "light.kitchen", "url": URL},
    {"entity_id": "media_player.Example", "url": URL}, {"entity_id": ENTITY, "url": "https://192.0.2.10:8765/x"},
    {"entity_id": ENTITY, "url": "http://example.com:8765/x"}, {"entity_id": ENTITY, "url": "http://user@192.0.2.10:8765/x"},
    {"entity_id": ENTITY, "url": "http://192.0.2.10/x"}, {"entity_id": ENTITY, "url": "http://192.0.2.10:8765/x?q=1"},
    {"entity_id": ENTITY, "url": "http://0.0.0.0:8765/x"}, {"entity_id": ENTITY, "url": "http://192.0.2.10:99999/x"},
], ids=lambda c: "missing" if c is ... else str(c)[:40])
def test_bad_config_refused_without_sending(tmp_path, cfg):
    base = make_base(tmp_path, config=cfg)
    code, opener, out, err = run(base, ["change", "playing"])
    assert code == push.EXIT_CONFIG and opener.calls == [] and (out, err) == ("", "config\n")


def test_world_readable_config_refused(tmp_path):
    base = make_base(tmp_path, config_mode=0o644)
    code, opener, _, _ = run(base, ["change", "playing"])
    assert code == push.EXIT_CONFIG and opener.calls == []


# ---- the counter file -------------------------------------------------------------------------------------------------------

@pytest.mark.parametrize("seq", ["garbage", {"epoch": "0123456789abcdef"}, {"epoch": "XYZ", "seq": 1},
                                 {"epoch": "0123456789abcdef", "seq": True}, {"epoch": "0123456789abcdef", "seq": 1.0},
                                 {"epoch": "0123456789abcdef", "seq": -1}, {"epoch": "0123456789abcdef", "seq": 2 ** 53 - 1},
                                 {"epoch": "0123456789abcdef", "seq": 1, "x": 0}], ids=str)
def test_corrupt_counter_fails_closed(tmp_path, seq):
    """A damaged counter never silently mints a new epoch (that would hide a SEQ_RESET); the sender refuses."""
    base = make_base(tmp_path)
    (base / "seq.json").write_text(seq if isinstance(seq, str) else json.dumps(seq))
    before = (base / "seq.json").read_bytes()
    code, opener, _, err = run(base, ["change", "playing"])
    assert code == push.EXIT_SEQ and opener.calls == [] and err == "seq\n"
    assert (base / "seq.json").read_bytes() == before


def test_new_counter_file_is_owner_only_and_epoch_is_fresh(tmp_path):
    (tmp_path / "a").mkdir()
    (tmp_path / "b").mkdir()
    b1, b2 = make_base(tmp_path / "a"), make_base(tmp_path / "b")
    _, o1, _, _ = run(b1, ["change", "playing"])
    _, o2, _, _ = run(b2, ["change", "playing"])
    assert (os.stat(b1 / "seq.json").st_mode & 0o777) == 0o600
    e1, e2 = (json.loads(o.calls[0][0].data)["epoch"] for o in (o1, o2))
    assert e1 != e2


def test_counter_increments_even_when_send_fails(tmp_path):
    base = make_base(tmp_path, seq={"epoch": "0123456789abcdef", "seq": 7})
    code, _, _, err = run(base, ["change", "playing"], opener=FakeOpener(fail=urllib.error.URLError("down")))
    assert code == push.EXIT_SEND and err == "send\n"
    assert json.loads((base / "seq.json").read_text())["seq"] == 8      # a used seq is never reused


def test_counter_takes_an_exclusive_lock(tmp_path, monkeypatch):
    base = make_base(tmp_path)
    seen = []
    real = push.fcntl.flock
    monkeypatch.setattr(push.fcntl, "flock", lambda fd, op: seen.append(op) or real(fd, op))
    run(base, ["change", "playing"])
    assert push.fcntl.LOCK_EX in seen


# ---- sending: once, 5 s, no proxy, no redirect, quiet -----------------------------------------------------------------------

@pytest.mark.parametrize("exc", [urllib.error.URLError("refused"), TimeoutError(), OSError("x"),
                                 urllib.error.HTTPError(URL, 500, "x", {}, None)])
def test_send_failure_is_one_attempt_and_quiet(tmp_path, exc):
    code, opener, out, err = run(make_base(tmp_path), ["change", "playing"], opener=FakeOpener(fail=exc))
    assert code == push.EXIT_SEND and len(opener.calls) == 1 and (out, err) == ("", "send\n")


def test_default_opener_ignores_proxy_env_and_refuses_redirects(monkeypatch):
    monkeypatch.setenv("http_proxy", "http://192.0.2.99:3128")
    monkeypatch.setenv("HTTP_PROXY", "http://192.0.2.99:3128")
    opener = push.make_opener()
    kinds = {type(h) for h in opener.handlers}
    proxies = [h for h in opener.handlers if isinstance(h, urllib.request.ProxyHandler)]
    # build_opener keeps no handler for ProxyHandler({}) (it has no *_open methods) and adds no default, environment-reading one
    assert all(p.proxies == {} for p in proxies)
    assert not any(isinstance(h, urllib.request.ProxyHandler) and h.proxies for h in opener.handlers)
    redirects = [h for h in opener.handlers if isinstance(h, urllib.request.HTTPRedirectHandler)]
    assert redirects and all(type(h) is push.NoRedirect for h in redirects), kinds
    req = urllib.request.Request(URL, data=b"{}", method="POST")
    with pytest.raises(urllib.error.HTTPError):
        push.NoRedirect().redirect_request(req, io.BytesIO(), 307, "x", {}, "http://192.0.2.98/")


def test_unexpected_error_is_one_quiet_word(tmp_path, monkeypatch):
    monkeypatch.setattr(push, "build_body", lambda *a, **k: 1 / 0)
    code, opener, out, err = run(make_base(tmp_path), ["change", "playing"])
    assert code == push.EXIT_ERROR and opener.calls == [] and (out, err) == ("", "error\n")


def test_nothing_secret_ever_reaches_stdout_or_stderr(tmp_path):
    key = os.urandom(32)
    base = make_base(tmp_path, key=key)
    outputs = []
    for argv, opener in [(["change", "playing"], FakeOpener()), (["change", "playing"], FakeOpener(fail=OSError(URL))),
                         (["bad"], FakeOpener())]:
        _, o, out, err = run(base, argv, opener=opener)
        outputs.append(out + err)
        if o.calls:
            req = o.calls[0][0]
            for secretish in (key.hex(), req.data.decode(), headers_lower(req)["x-guppi-r0-sig"], URL, ENTITY):
                assert secretish not in out + err
    assert set(outputs) <= {"", "send\n", "argv\n"}


def test_main_passes_argv_and_exit_code(tmp_path, monkeypatch):
    monkeypatch.setattr(push, "main", lambda argv, **k: 42 if argv == ["change", "playing"] else 0)
    monkeypatch.setattr(sys, "argv", ["push.py", "change", "playing"])
    assert push.entry() == 42


# ---- static: standalone, standard library only ------------------------------------------------------------------------------

def test_push_py_is_standalone_stdlib_only():
    tree = ast.parse(PUSH_PY.read_text())
    mods = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            mods |= {a.name.split(".")[0] for a in node.names}
        elif isinstance(node, ast.ImportFrom):
            assert node.level == 0, "push.py is copied alone to HA: no relative imports"
            mods.add(node.module.split(".")[0])
    assert mods <= {"__future__", "fcntl", "hashlib", "hmac", "json", "os", "re", "secrets", "stat", "sys", "urllib", "datetime",
                    "ipaddress"}, mods
    names = {n.id for n in ast.walk(tree) if isinstance(n, ast.Name)}
    attrs = {n.attr for n in ast.walk(tree) if isinstance(n, ast.Attribute)}
    assert not names & {"eval", "exec", "compile", "print", "open", "__import__", "getattr"}, names
    assert not attrs & {"system", "popen", "getenv", "environ", "spawn", "execv", "fork", "stdout"}, attrs


# ---- added after the mutation pass (each kills a surviving mutant; disclosed in the PR) -------------------------------------

def test_key_with_only_other_execute_bit_refused(tmp_path):
    code, opener, _, _ = run(make_base(tmp_path, key_mode=0o601), ["change", "playing"])
    assert code == push.EXIT_KEY and opener.calls == []


def test_config_size_boundary(tmp_path):
    cfg = json.dumps({"entity_id": ENTITY, "url": URL})
    (tmp_path / "a").mkdir()
    (tmp_path / "b").mkdir()
    ok = make_base(tmp_path / "a", config=cfg + " " * (push.MAX_FILE - len(cfg)))
    assert run(ok, ["change", "playing"])[0] == 0
    big = make_base(tmp_path / "b", config=cfg + " " * (push.MAX_FILE + 1 - len(cfg)))
    assert run(big, ["change", "playing"])[0] == push.EXIT_CONFIG


@pytest.mark.parametrize("url,ok", [("http://999.1.1.1:8765/x", False), ("http://192.0.2.10:0/x", False),
                                    ("http://192.0.2.10:1/x", True), ("http://192.0.2.10:65535/x", True),
                                    ("http://192.0.2.10:65536/x", False), ("http://224.0.0.1:8765/x", False)])
def test_config_url_bounds(tmp_path, url, ok):
    code, opener, _, _ = run(make_base(tmp_path, config={"entity_id": ENTITY, "url": url}), ["change", "playing"])
    assert (code == 0) is ok and (code in (0, push.EXIT_CONFIG))


def test_symlinked_counter_refused(tmp_path):
    base = make_base(tmp_path)
    (tmp_path / "real.json").write_text('{"epoch": "0123456789abcdef", "seq": 1}')
    (base / "seq.json").symlink_to(tmp_path / "real.json")
    code, opener, _, err = run(base, ["change", "playing"])
    assert code == push.EXIT_SEQ and opener.calls == [] and err == "seq\n"


def test_counter_with_duplicate_keys_refused(tmp_path):
    base = make_base(tmp_path)
    (base / "seq.json").write_text('{"epoch": "0123456789abcdef", "seq": 1, "seq": 9}')
    assert run(base, ["change", "playing"])[0] == push.EXIT_SEQ


def test_counter_at_zero_continues_at_one(tmp_path):
    base = make_base(tmp_path, seq={"epoch": "0123456789abcdef", "seq": 0})
    code, opener, _, _ = run(base, ["change", "playing"])
    assert code == 0 and json.loads(opener.calls[0][0].data)["seq"] == 1


def test_counter_file_is_rewritten_whole(tmp_path):
    base = make_base(tmp_path)
    (base / "seq.json").write_text('{\n    "epoch":   "0123456789abcdef",\n    "seq":   5\n}\n\n\n')
    assert run(base, ["change", "playing"])[0] == 0
    assert json.loads((base / "seq.json").read_text()) == {"epoch": "0123456789abcdef", "seq": 6}
    assert run(base, ["change", "playing"])[0] == 0


def test_counter_is_fsynced(tmp_path, monkeypatch):
    seen = []
    real = push.os.fsync
    monkeypatch.setattr(push.os, "fsync", lambda fd: seen.append(fd) or real(fd))
    assert run(make_base(tmp_path), ["change", "playing"])[0] == 0 and len(seen) == 1
