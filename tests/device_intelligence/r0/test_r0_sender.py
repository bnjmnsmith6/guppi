"""R0-PR1: the HA-side sender `push.py` (spec section 3.2; tests R0-TV-26 and the sender half of R0-TV-15).  Written before push.py."""
from __future__ import annotations

import ast
import hashlib
import stat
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
    for argv in (["change", ENTITY, "paused"], ["heartbeat", ENTITY, "idle"], ["change", ENTITY, "other_state"]):
        code, opener, _, _ = run(base, argv)
        assert code == 0
        req, _ = opener.calls[0]
        sig = headers_lower(req)["x-guppi-r0-sig"]
        assert sig == "v1=" + hmac.new(key, req.data, hashlib.sha256).hexdigest()
        body = json.loads(req.data)
        assert req.data == json.dumps(body, sort_keys=True, separators=(",", ":"), ensure_ascii=True).encode()
        assert set(body) == {"format", "entity_id", "state", "kind", "epoch", "seq", "sent_at"}
        assert (body["kind"], body["state"], body["entity_id"]) == (argv[0], argv[2], argv[1])


def test_r0_tv_26_the_body_is_built_once(tmp_path, monkeypatch):
    base = make_base(tmp_path)
    calls = []
    real = push.build_body
    monkeypatch.setattr(push, "build_body", lambda *a, **k: calls.append(1) or real(*a, **k))
    code, opener, _, _ = run(base, ["change", ENTITY, "playing"])
    assert code == 0 and calls == [1] and len(opener.calls) == 1


def test_r0_tv_26_sent_at_and_seq_come_from_the_script(tmp_path):
    base = make_base(tmp_path)
    t1 = datetime(2026, 11, 18, 19, 0, 0, 5, tzinfo=timezone.utc)
    _, o1, _, _ = run(base, ["change", ENTITY, "playing"], now=t1)
    _, o2, _, _ = run(base, ["heartbeat", ENTITY, "playing"], now=t1)
    b1, b2 = (json.loads(o.calls[0][0].data) for o in (o1, o2))
    assert b1["sent_at"] == "2026-11-18T19:00:00.000005Z"
    assert (b1["seq"], b2["seq"]) == (1, 2) and b1["epoch"] == b2["epoch"]
    assert len(b1["epoch"]) == 16 and int(b1["epoch"], 16) >= 0 and b1["epoch"] == b1["epoch"].lower()
    assert type(b1["seq"]) is int


# ---- argv: exactly [kind, state] --------------------------------------------------------------------------------------------

@pytest.mark.parametrize("argv", [
    [], ["change"], ["change", "playing"], ["change", ENTITY, "playing", "extra"], ["toggle", ENTITY, "playing"],
    ["Change", ENTITY, "playing"], ["change", ENTITY, ""], ["change", ENTITY, "Playing"], ["change", ENTITY, "play ing"],
    ["change", ENTITY, "playing\n"], ["change", ENTITY, "a" * 33], ["change", ENTITY, "x-y"], ["change", ENTITY, "pläying"],
    ["change", ENTITY, "1"], ["heartbeat", ENTITY, "{{ x }}"], ["change", ENTITY, "playing;"], ["change", "light.kitchen", "playing"],
    ["change", "media_player.Example", "playing"], ["change", "playing", ENTITY], ["change", ENTITY + " ", "playing"],
], ids=str)
def test_bad_argv_refused_without_sending(tmp_path, argv):
    base = make_base(tmp_path)
    code, opener, out, err = run(base, argv)
    assert code == push.EXIT_ARGV and opener.calls == [] and out == "" and err == "argv\n"
    assert not (base / "seq.json").exists()


@pytest.mark.parametrize("state", ["playing", "paused", "idle", "buffering", "off", "standby", "on", "unavailable", "unknown",
                                   "a" * 32, "_"])
def test_well_shaped_states_are_sent_as_is(tmp_path, state):
    code, opener, _, _ = run(make_base(tmp_path), ["change", ENTITY, state])
    assert code == 0 and json.loads(opener.calls[0][0].data)["state"] == state


# ---- key and config files ---------------------------------------------------------------------------------------------------

@pytest.mark.parametrize("kw", [dict(key=None), dict(key=b""), dict(key=b"\x01" * 31), dict(key=b"\x01" * 33),
                                dict(key_mode=0o640), dict(key_mode=0o604), dict(key_mode=0o660)], ids=str)
def test_bad_key_refused_without_sending(tmp_path, kw):
    base = make_base(tmp_path, **kw)
    code, opener, out, err = run(base, ["change", ENTITY, "playing"])
    assert code == push.EXIT_KEY and opener.calls == [] and (out, err) == ("", "key\n")


def test_symlinked_key_refused(tmp_path):
    base = make_base(tmp_path, key=None)
    real = tmp_path / "elsewhere.key"
    real.write_bytes(THROWAWAY_KEY)
    os.chmod(real, 0o600)
    (base / "r0.key").symlink_to(real)
    code, opener, _, err = run(base, ["change", ENTITY, "playing"])
    assert code == push.EXIT_KEY and opener.calls == [] and err == "key\n"


def test_key_directory_refused(tmp_path):
    base = make_base(tmp_path, key=None)
    (base / "r0.key").mkdir()
    code, opener, _, _ = run(base, ["change", ENTITY, "playing"])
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
    code, opener, out, err = run(base, ["change", ENTITY, "playing"])
    assert code == push.EXIT_CONFIG and opener.calls == [] and (out, err) == ("", "config\n")


def test_world_readable_config_refused(tmp_path):
    base = make_base(tmp_path, config_mode=0o644)
    code, opener, _, _ = run(base, ["change", ENTITY, "playing"])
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
    code, opener, _, err = run(base, ["change", ENTITY, "playing"])
    assert code == push.EXIT_SEQ and opener.calls == [] and err == "seq\n"
    assert (base / "seq.json").read_bytes() == before


def test_new_counter_file_is_owner_only_and_epoch_is_fresh(tmp_path):
    (tmp_path / "a").mkdir()
    (tmp_path / "b").mkdir()
    b1, b2 = make_base(tmp_path / "a"), make_base(tmp_path / "b")
    _, o1, _, _ = run(b1, ["change", ENTITY, "playing"])
    _, o2, _, _ = run(b2, ["change", ENTITY, "playing"])
    assert (os.stat(b1 / "seq.json").st_mode & 0o777) == 0o600
    e1, e2 = (json.loads(o.calls[0][0].data)["epoch"] for o in (o1, o2))
    assert e1 != e2


def test_counter_increments_even_when_send_fails(tmp_path):
    base = make_base(tmp_path, seq={"epoch": "0123456789abcdef", "seq": 7})
    code, _, _, err = run(base, ["change", ENTITY, "playing"], opener=FakeOpener(fail=urllib.error.URLError("down")))
    assert code == push.EXIT_SEND and err == "send\n"
    assert json.loads((base / "seq.json").read_text())["seq"] == 8      # a used seq is never reused


def test_counter_takes_an_exclusive_lock(tmp_path, monkeypatch):
    base = make_base(tmp_path)
    seen = []
    real = push.fcntl.flock
    monkeypatch.setattr(push.fcntl, "flock", lambda fd, op: seen.append(op) or real(fd, op))
    run(base, ["change", ENTITY, "playing"])
    assert push.fcntl.LOCK_EX in seen


# ---- sending: once, 5 s, no proxy, no redirect, quiet -----------------------------------------------------------------------

@pytest.mark.parametrize("exc", [urllib.error.URLError("refused"), TimeoutError(), OSError("x"),
                                 urllib.error.HTTPError(URL, 500, "x", {}, None)])
def test_send_failure_is_one_attempt_and_quiet(tmp_path, exc):
    code, opener, out, err = run(make_base(tmp_path), ["change", ENTITY, "playing"], opener=FakeOpener(fail=exc))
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
    code, opener, out, err = run(make_base(tmp_path), ["change", ENTITY, "playing"])
    assert code == push.EXIT_ERROR and opener.calls == [] and (out, err) == ("", "error\n")


def test_nothing_secret_ever_reaches_stdout_or_stderr(tmp_path):
    key = os.urandom(32)
    base = make_base(tmp_path, key=key)
    outputs = []
    for argv, opener in [(["change", ENTITY, "playing"], FakeOpener()), (["change", ENTITY, "playing"], FakeOpener(fail=OSError(URL))),
                         (["bad"], FakeOpener())]:
        _, o, out, err = run(base, argv, opener=opener)
        outputs.append(out + err)
        if o.calls:
            req = o.calls[0][0]
            for secretish in (key.hex(), req.data.decode(), headers_lower(req)["x-guppi-r0-sig"], URL, ENTITY):
                assert secretish not in out + err
    assert set(outputs) <= {"", "send\n", "argv\n"}


def test_main_passes_argv_and_exit_code(tmp_path, monkeypatch):
    monkeypatch.setattr(push, "main", lambda argv, **k: 42 if argv == ["change", ENTITY, "playing"] else 0)
    monkeypatch.setattr(sys, "argv", ["push.py", "change", ENTITY, "playing"])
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
    code, opener, _, _ = run(make_base(tmp_path, key_mode=0o601), ["change", ENTITY, "playing"])
    assert code == push.EXIT_KEY and opener.calls == []


def test_config_size_boundary(tmp_path):
    cfg = json.dumps({"entity_id": ENTITY, "url": URL})
    (tmp_path / "a").mkdir()
    (tmp_path / "b").mkdir()
    ok = make_base(tmp_path / "a", config=cfg + " " * (push.MAX_FILE - len(cfg)))
    assert run(ok, ["change", ENTITY, "playing"])[0] == 0
    big = make_base(tmp_path / "b", config=cfg + " " * (push.MAX_FILE + 1 - len(cfg)))
    assert run(big, ["change", ENTITY, "playing"])[0] == push.EXIT_CONFIG


@pytest.mark.parametrize("url,ok", [("http://999.1.1.1:8765/x", False), ("http://192.0.2.10:0/x", False),
                                    ("http://192.0.2.10:1/x", True), ("http://192.0.2.10:65535/x", True),
                                    ("http://192.0.2.10:65536/x", False), ("http://224.0.0.1:8765/x", False)])
def test_config_url_bounds(tmp_path, url, ok):
    code, opener, _, _ = run(make_base(tmp_path, config={"entity_id": ENTITY, "url": url}), ["change", ENTITY, "playing"])
    assert (code == 0) is ok and (code in (0, push.EXIT_CONFIG))


def test_symlinked_counter_refused(tmp_path):
    base = make_base(tmp_path)
    (tmp_path / "real.json").write_text('{"epoch": "0123456789abcdef", "seq": 1}')
    (base / "seq.json").symlink_to(tmp_path / "real.json")
    code, opener, _, err = run(base, ["change", ENTITY, "playing"])
    assert code == push.EXIT_SEQ and opener.calls == [] and err == "seq\n"


def test_counter_with_duplicate_keys_refused(tmp_path):
    base = make_base(tmp_path)
    (base / "seq.json").write_text('{"epoch": "0123456789abcdef", "seq": 1, "seq": 9}')
    assert run(base, ["change", ENTITY, "playing"])[0] == push.EXIT_SEQ


def test_counter_at_zero_continues_at_one(tmp_path):
    base = make_base(tmp_path, seq={"epoch": "0123456789abcdef", "seq": 0})
    code, opener, _, _ = run(base, ["change", ENTITY, "playing"])
    assert code == 0 and json.loads(opener.calls[0][0].data)["seq"] == 1


def test_counter_file_is_rewritten_whole(tmp_path):
    base = make_base(tmp_path)
    (base / "seq.json").write_text('{\n    "epoch":   "0123456789abcdef",\n    "seq":   5\n}\n\n\n')
    assert run(base, ["change", ENTITY, "playing"])[0] == 0
    assert json.loads((base / "seq.json").read_text()) == {"epoch": "0123456789abcdef", "seq": 6}
    assert run(base, ["change", ENTITY, "playing"])[0] == 0


def test_counter_is_fsynced_file_and_directory(tmp_path, monkeypatch):
    """Must-fix 1: write temp, fsync it, rename over seq.json, fsync the directory."""
    seen = []
    real = push.os.fsync
    monkeypatch.setattr(push.os, "fsync", lambda fd: seen.append(stat.S_ISDIR(os.fstat(fd).st_mode)) or real(fd))
    assert run(make_base(tmp_path), ["change", ENTITY, "playing"])[0] == 0 and seen == [False, True]


# ---- Bedrock PR1 re-check must-fixes (red first) ----------------------------------------------------------------------------

def test_mf1_empty_counter_file_is_refused_not_a_new_epoch(tmp_path):
    base = make_base(tmp_path)
    (base / "seq.json").write_bytes(b"")
    code, opener, _, err = run(base, ["change", ENTITY, "playing"])
    assert code == push.EXIT_SEQ and opener.calls == [] and err == "seq\n"
    assert (base / "seq.json").read_bytes() == b""


def test_mf1_counter_is_replaced_atomically(tmp_path, monkeypatch):
    base = make_base(tmp_path, seq={"epoch": "0123456789abcdef", "seq": 7})
    moves = []
    real = push.os.replace
    monkeypatch.setattr(push.os, "replace", lambda a, b: moves.append((os.path.basename(a), os.path.basename(b))) or real(a, b))
    assert run(base, ["change", ENTITY, "playing"])[0] == 0
    assert moves == [("seq.json.tmp", "seq.json")]
    assert not (base / "seq.json.tmp").exists()


def test_mf1_a_failed_rename_leaves_the_old_counter_intact(tmp_path, monkeypatch):
    base = make_base(tmp_path, seq={"epoch": "0123456789abcdef", "seq": 7})
    before = (base / "seq.json").read_bytes()

    def boom(a, b):
        raise OSError("disk full")
    monkeypatch.setattr(push.os, "replace", boom)
    code, opener, _, err = run(base, ["change", ENTITY, "playing"])
    assert code == push.EXIT_SEQ and opener.calls == [] and err == "seq\n"
    assert (base / "seq.json").read_bytes() == before and not (base / "seq.json.tmp").exists()


def test_mf1_counter_must_be_a_regular_file(tmp_path):
    base = make_base(tmp_path)
    (base / "seq.json").mkdir()
    code, opener, _, _ = run(base, ["change", ENTITY, "playing"])
    assert code == push.EXIT_SEQ and opener.calls == []


def test_mf2_counter_size_boundary_4096_4097(tmp_path):
    assert push.MAX_FILE == 4096
    body = json.dumps({"epoch": "0123456789abcdef", "seq": 3})
    (tmp_path / "a").mkdir()
    (tmp_path / "b").mkdir()
    ok, big = make_base(tmp_path / "a"), make_base(tmp_path / "b")
    (ok / "seq.json").write_text(body + " " * (4096 - len(body)))
    (big / "seq.json").write_text(body + " " * (4097 - len(body)))
    assert run(ok, ["change", ENTITY, "playing"])[0] == 0
    assert run(big, ["change", ENTITY, "playing"])[0] == push.EXIT_SEQ


def test_mf2_key_and_config_pinned_to_4096(tmp_path):
    cfg = json.dumps({"entity_id": ENTITY, "url": URL})
    (tmp_path / "a").mkdir()
    (tmp_path / "b").mkdir()
    assert run(make_base(tmp_path / "a", config=cfg + " " * (4096 - len(cfg))), ["change", ENTITY, "playing"])[0] == 0
    assert run(make_base(tmp_path / "b", config=cfg + " " * (4097 - len(cfg))), ["change", ENTITY, "playing"])[0] == push.EXIT_CONFIG


def test_mf2_post_read_length_is_checked(tmp_path, monkeypatch):
    """Even if fstat under-reports (a file growing between fstat and read), more than MAX_FILE bytes read is refused."""
    base = make_base(tmp_path)
    real = push.os.read
    monkeypatch.setattr(push.os, "read", lambda fd, n: real(fd, n) + b" " * push.MAX_FILE)
    code, opener, _, _ = run(base, ["change", ENTITY, "playing"])
    assert code in (push.EXIT_KEY, push.EXIT_CONFIG, push.EXIT_SEQ) and opener.calls == []


def _open_fds():
    return len(os.listdir("/proc/self/fd"))


def test_mf4_no_descriptor_leaks(tmp_path):
    base = make_base(tmp_path)
    run(base, ["change", ENTITY, "playing"])                     # warm-up
    before = _open_fds()
    for opener in (FakeOpener(), FakeOpener(fail=OSError("x")), FakeOpener()):
        run(base, ["change", ENTITY, "playing"], opener=opener)
    (tmp_path / "x").mkdir()
    run(make_base(tmp_path / "x", key_mode=0o644), ["change", ENTITY, "playing"])
    assert _open_fds() == before


def test_mf4_response_is_closed(tmp_path):
    held = []

    class Resp(io.BytesIO):
        pass

    class Opener(FakeOpener):
        def __call__(self, request, timeout=None):
            self.calls.append((request, timeout))
            r = Resp(b"")
            held.append(r)
            return r
    assert run(make_base(tmp_path), ["change", ENTITY, "playing"], opener=Opener())[0] == 0
    assert len(held) == 1 and held[0].closed


def test_mf4_constants_pinned():
    assert (push.MAX_FILE, push.KEY_BYTES, push.TIMEOUT_S, push.SEQ_MAX) == (4096, 32, 5, 2 ** 53 - 1)
    assert push.FORMAT == "guppi.ha-tv-push/2" and push.KINDS == ("change", "heartbeat")
    assert (push.EXIT_OK, push.EXIT_ERROR, push.EXIT_ARGV, push.EXIT_KEY, push.EXIT_CONFIG, push.EXIT_SEQ, push.EXIT_SEND,
            push.EXIT_ENTITY) == (0, 1, 2, 3, 4, 5, 6, 7)


def test_mf6_argv_entity_must_equal_config_entity(tmp_path):
    base = make_base(tmp_path)
    code, opener, out, err = run(base, ["change", "media_player.other_tv", "playing"])
    assert code == push.EXIT_ENTITY and opener.calls == [] and (out, err) == ("", "entity\n")
    assert not (base / "seq.json").exists()                        # no seq is burned by a mismatch


@pytest.mark.parametrize("host,ok", [("127.0.0.1", False), ("255.255.255.255", False), ("8.8.8.8", False),
                                     ("192.168.56.1", True), ("10.0.0.2", True),
                                     ("169.254.1.1", False), ("224.0.0.1", False), ("172.16.0.5", True)])
def test_should_fix_receiver_must_be_a_private_unicast_ipv4(tmp_path, host, ok):
    code, opener, _, _ = run(make_base(tmp_path, config={"entity_id": ENTITY, "url": f"http://{host}:8765/r0"}), ["change", ENTITY, "playing"])
    assert (code == 0) is ok and code in (0, push.EXIT_CONFIG)


# ---- mutation pass 2 (Bedrock PR1 re-check, must-fix 4: module constants and the survivors they exposed) ---------------------

def _grow_on_read(monkeypatch, name):
    """Simulate `name` growing between fstat and read: os.read on that file returns n bytes of valid JSON padding."""
    real = push.os.read

    def read(fd, n):
        data = real(fd, n)
        if os.readlink(f"/proc/self/fd/{fd}").endswith("/" + name):
            data = (data + b" " * n)[:n]
        return data
    monkeypatch.setattr(push.os, "read", read)


@pytest.mark.parametrize("name, seq, code", [("config.json", None, push.EXIT_CONFIG),
                                            ("seq.json", {"epoch": "0123456789abcdef", "seq": 4}, push.EXIT_SEQ)])
def test_mut2_post_read_check_per_file(tmp_path, monkeypatch, name, seq, code):
    base = make_base(tmp_path, seq=seq)
    _grow_on_read(monkeypatch, name)
    rc, opener, _, err = run(base, ["change", ENTITY, "playing"])
    assert rc == code and opener.calls == []


def test_mut2_new_counter_starts_at_one_and_lock_is_owner_only(tmp_path):
    base = make_base(tmp_path)
    rc, opener, _, _ = run(base, ["change", ENTITY, "playing"])
    assert rc == push.EXIT_OK and json.loads(opener.calls[0][0].data)["seq"] == 1
    assert json.loads((base / "seq.json").read_text())["seq"] == 1
    assert stat.S_IMODE(os.stat(base / "seq.lock").st_mode) == 0o600


def test_mut2_lock_file_symlink_is_refused(tmp_path):
    base = make_base(tmp_path)
    (tmp_path / "elsewhere").write_text("")
    os.symlink(tmp_path / "elsewhere", base / "seq.lock")
    rc, opener, _, err = run(base, ["change", ENTITY, "playing"])
    assert rc == push.EXIT_SEQ and opener.calls == [] and "seq" in err


def test_mut2_uppercase_epoch_is_refused(tmp_path):
    base = make_base(tmp_path, seq={"epoch": "0123456789ABCDEF", "seq": 4})
    rc, opener, _, _ = run(base, ["change", ENTITY, "playing"])
    assert rc == push.EXIT_SEQ and opener.calls == []


BAD_ENTITIES = ["media_player." + "a" * 65, "media_player.a.b", "media_playerxexample_tv"]


@pytest.mark.parametrize("entity", BAD_ENTITIES)
def test_mut2_bad_argv_entity_is_an_argv_error(tmp_path, entity):
    rc, opener, _, _ = run(make_base(tmp_path), ["change", entity, "playing"])
    assert rc == push.EXIT_ARGV and opener.calls == []


@pytest.mark.parametrize("entity", BAD_ENTITIES)
def test_mut2_bad_config_entity_is_refused(tmp_path, entity):
    rc, opener, _, _ = run(make_base(tmp_path, config={"entity_id": entity, "url": URL}), ["change", ENTITY, "playing"])
    assert rc == push.EXIT_CONFIG and opener.calls == []


def test_mut2_six_digit_port_is_refused(tmp_path):
    rc, opener, _, _ = run(make_base(tmp_path, config={"entity_id": ENTITY, "url": "http://192.0.2.10:000080/x"}),
                           ["change", ENTITY, "playing"])
    assert rc == push.EXIT_CONFIG and opener.calls == []


def test_mut2_base_dir_is_the_installed_path():
    assert push.BASE_DIR == "/config/guppi_r0"
    assert push.main.__kwdefaults__["base_dir"] == push.BASE_DIR


# ---- Bedrock PR1 re-check 2, must-fix 5: a FIFO must be refused at once, not block while the lock is held ---------------------

def _fifo_run(base, name):
    """Replace `name` with a FIFO and run push.py.  A helper opens the writer end after 1 s, so a blocking open() returns (and the
    test fails on time) instead of hanging the suite."""
    import threading
    import time
    path = base / name
    path.unlink(missing_ok=True)
    os.mkfifo(path, 0o600)
    def open_writer():
        time.sleep(1.0)
        try:
            os.close(os.open(path, os.O_WRONLY))
        except OSError:                                             # push.py removed its own temp path: nothing to release
            pass
    writer = threading.Thread(target=open_writer, daemon=True)
    writer.start()
    start = time.monotonic()
    code, opener, out, err = run(base, ["change", ENTITY, "playing"])
    elapsed = time.monotonic() - start
    if path.exists():
        release = os.open(path, os.O_RDONLY | os.O_NONBLOCK)      # let the helper finish if no reader ever opened
        writer.join(5)
        os.close(release)
    writer.join(5)
    return code, opener, err, elapsed


@pytest.mark.parametrize("name, code", [("r0.key", push.EXIT_KEY), ("config.json", push.EXIT_CONFIG),
                                        ("seq.json", push.EXIT_SEQ)])
def test_rc2_mf5_fifo_is_refused_without_blocking(tmp_path, name, code):
    base = make_base(tmp_path, seq={"epoch": "0123456789abcdef", "seq": 4})
    rc, opener, err, elapsed = _fifo_run(base, name)
    assert (rc, opener.calls) == (code, []) and elapsed < 0.5, (rc, elapsed)


def test_rc2_mf5_opens_are_non_blocking():
    tree = ast.parse(PUSH_PY.read_text())
    opens = [n for n in ast.walk(tree) if isinstance(n, ast.Call) and ast.unparse(n.func) == "os.open"
             and "O_DIRECTORY" not in ast.unparse(n.args[1])]
    assert len(opens) == 4 and all("O_NONBLOCK" in ast.unparse(n.args[1]) for n in opens)      # key/config, lock, seq, temp


def test_rc2_lock_file_must_be_a_regular_owner_only_file(tmp_path):
    """Bedrock re-check 2 should-fix: an existing seq.lock's type and mode are checked too."""
    base = make_base(tmp_path)
    (base / "seq.lock").write_text("")
    os.chmod(base / "seq.lock", 0o644)
    rc, opener, _, _ = run(base, ["change", ENTITY, "playing"])
    assert rc == push.EXIT_SEQ and opener.calls == []
    (tmp_path / "b").mkdir()
    base2 = make_base(tmp_path / "b")
    (base2 / "seq.lock").mkdir()
    rc, opener, _, _ = run(base2, ["change", ENTITY, "playing"])
    assert rc == push.EXIT_SEQ and opener.calls == []


def test_rc2_mf5_fifo_at_the_temp_or_lock_path_does_not_block(tmp_path):
    for name in ("seq.json.tmp", "seq.lock"):
        (tmp_path / name).mkdir()
        base = make_base(tmp_path / name, seq={"epoch": "0123456789abcdef", "seq": 4})
        rc, opener, err, elapsed = _fifo_run(base, name)
        assert (rc, opener.calls) == (push.EXIT_SEQ, []) and elapsed < 0.5, (name, rc, elapsed)
        assert json.loads((base / "seq.json").read_text())["seq"] == 4          # the old counter is intact


def test_rc2_mf6_lock_mode_mask_includes_other_execute(tmp_path):
    base = make_base(tmp_path)
    (base / "seq.lock").write_text("")
    os.chmod(base / "seq.lock", 0o601)
    rc, opener, _, _ = run(base, ["change", ENTITY, "playing"])
    assert rc == push.EXIT_SEQ and opener.calls == []


def test_rc2_mf6_refused_carries_its_word():
    e = push.Refused("seq", push.EXIT_SEQ)
    assert (str(e), e.word, e.code) == ("seq", "seq", push.EXIT_SEQ)


# ---- Bedrock re-check 3 (must-fix 4 pin; should-fix: refuse non-canonical IPv4) ---------------------------------------------

def test_rc3_send_pins_the_method_attribute_to_POST(tmp_path):
    """Kill the drop-`method="POST"` mutant: urllib would still POST when `data` is set, but `.method` is absent."""
    code, opener, _, _ = run(make_base(tmp_path), ["change", ENTITY, "playing"])
    assert code == 0 and opener.calls[0][0].method == "POST"


@pytest.mark.parametrize("host", ["010.010.010.010", "10.10.10.010", "10.010.10.10", "10.0.0.01"])
def test_rc3_non_canonical_ipv4_is_refused(tmp_path, host):
    """Leading-zero (octal-looking) hosts must be config, even when they match URL_RE's 15-character bound."""
    code, opener, _, err = run(
        make_base(tmp_path, config={"entity_id": ENTITY, "url": f"http://{host}:8765/r0"}),
        ["change", ENTITY, "playing"])
    assert code == push.EXIT_CONFIG and opener.calls == [] and err == "config\n"


def test_rc3_non_canonical_ipv4_is_refused_even_if_ipaddress_accepts(tmp_path, monkeypatch):
    """The should-fix: if HA's Python accepted leading zeros, str(addr) must still equal the URL host or it is config."""
    real = push.ipaddress.IPv4Address

    class Permissive:
        def __new__(cls, addr):
            if isinstance(addr, str) and addr == "010.010.010.010":
                return real("10.10.10.10")          # decimal interpretation of the same digits
            return real(addr)

    monkeypatch.setattr(push.ipaddress, "IPv4Address", Permissive)
    code, opener, _, err = run(
        make_base(tmp_path, config={"entity_id": ENTITY, "url": "http://010.010.010.010:8765/r0"}),
        ["change", ENTITY, "playing"])
    assert code == push.EXIT_CONFIG and opener.calls == [] and err == "config\n"


def test_rc3_send_refuses_when_the_request_method_is_not_POST(tmp_path, monkeypatch):
    """Kill if->False / raise->pass on the POST pin: the pin must fire if .method is not POST."""
    real = urllib.request.Request

    class NoMethod(real):
        def __init__(self, *args, **kwargs):
            super().__init__(*args, **kwargs)
            self.method = None

    monkeypatch.setattr(push.urllib.request, "Request", NoMethod)
    code, opener, _, err = run(make_base(tmp_path), ["change", ENTITY, "playing"])
    assert code == push.EXIT_SEND and opener.calls == [] and err == "send\n"


def test_rc4_send_refuses_when_the_method_attribute_is_absent(tmp_path, monkeypatch):
    """When method= is omitted, urllib has no .method attribute (not None). The pin must still refuse with send."""
    real = urllib.request.Request

    class AbsentMethod(real):
        def __init__(self, *args, **kwargs):
            super().__init__(*args, **kwargs)
            if "method" in self.__dict__:
                del self.method

    monkeypatch.setattr(push.urllib.request, "Request", AbsentMethod)
    code, opener, _, err = run(make_base(tmp_path), ["change", ENTITY, "playing"])
    assert code == push.EXIT_SEND and opener.calls == [] and err == "send\n"
