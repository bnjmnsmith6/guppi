"""Wave 28: boundary hardening of the simulated sources, the R0 CLI and the shared owner_words_source check.

Each test states behaviour the module's own contract (or the snapshot adapter's documented rule for the same wire format)
already promises.  On the base commit the defect tests fail; the ``ok_`` tests pin ordinary behaviour that must not change.
All fixtures are synthetic.
"""
import json
import sys
from datetime import date, datetime

import pytest

from guppi.r0 import __main__ as cli
from guppi.r0_gate.owner_words_source import check_owner_words_source
from guppi.sources.ha_sim import HaStateAdapter
from guppi.sources.ha_sim_probe import ProbeAdapter
from guppi.sources.sim_ha_snapshot import SnapshotEntityAdapter
from guppi.sources.thermostat import ThermostatAdapter


class Lie(str):
    """A str subclass that claims to equal everything and nothing to differ."""

    def __eq__(self, other):
        return True

    def __ne__(self, other):
        return False

    def __hash__(self):
        return hash("lamp")


class Never(str):
    """A str subclass that claims to equal nothing."""

    def __eq__(self, other):
        return False

    def __ne__(self, other):
        return True

    __hash__ = str.__hash__


def enc(doc) -> bytes:
    return json.dumps(doc).encode()


def lamp(**kw):
    args = dict(kind="lamp", entity_id="light.a", resource_id="r", properties={"power": "power", "state": "state"})
    args.update(kw)
    return HaStateAdapter(**args)


LAMP = lamp()
TV = HaStateAdapter(kind="tv", entity_id="media_player.a", resource_id="r", properties={"power": "power", "input": "input"})
LOCK = HaStateAdapter(kind="lock", entity_id="lock.a", resource_id="r", properties={"state": "state"})
PROBE_L = ProbeAdapter(kind="lamp", resource_id="r", properties={"power": "power"})
PROBE_TV = ProbeAdapter(kind="tv", resource_id="r", properties={"power": "power", "input": "input"})
TSTAT = ThermostatAdapter(resource_id="r")
SNAP = SnapshotEntityAdapter(entity_id="media_player.a", emits={("r", "media_state"): ("text", None)})
SNAP_B = SnapshotEntityAdapter(entity_id="light.a", emits={("r", "power"): ("boolean", None)})

PARSERS = [LAMP, TV, LOCK, PROBE_L, PROBE_TV, TSTAT, SNAP, SNAP_B]
IDS = ["lamp", "tv", "lock", "probe_lamp", "probe_tv", "thermostat", "snapshot", "snapshot_bool"]


# ------------------------------------------------------------------ deeply nested JSON is malformed: refuse with ValueError

DEPTHS = ["mid", "deep_list", "very_deep"]


def deep(adapter, depth: str) -> bytes:
    """Deeply nested JSON that gets past the adapter's own early checks (snapshot refuses a foreign entity first)."""
    entity = getattr(adapter, "entity_id", None)
    head = b"{" + (b'"entity_id": ' + json.dumps(str.__str__(entity)).encode() + b", " if entity is not None else b"")
    if depth == "deep_list":
        return b"[" * 5000 + b"]" * 5000
    # "mid" must be deep enough to exhaust the recursion limit on every supported interpreter: CPython 3.11 raises
    # RecursionError near depth 600, while 3.12 and 3.13 parse depth 600 and fail only past about 1,000.
    d = max(1500, sys.getrecursionlimit() + 500) if depth == "mid" else 20000
    return head + b'"x": ' + b'{"x":' * d + b"1" + b"}" * d + b"}"


@pytest.mark.parametrize("adapter", PARSERS, ids=IDS)
@pytest.mark.parametrize("depth", DEPTHS)
def test_deeply_nested_json_is_refused_as_value_error(adapter, depth):
    with pytest.raises(ValueError):
        adapter.parse(deep(adapter, depth))


@pytest.mark.parametrize("adapter", PARSERS, ids=IDS)
@pytest.mark.parametrize("depth", DEPTHS)
def test_ok_deeply_nested_json_declares_no_version_without_raising(adapter, depth):
    try:
        declared = adapter.declared_version(deep(adapter, depth))
    except RecursionError:
        pytest.fail("declared_version raised RecursionError")
    assert declared is None or isinstance(declared, str)


@pytest.mark.parametrize("adapter", PARSERS, ids=IDS)
def test_ok_depth_600_json_never_leaks_recursion_error(adapter):
    """Depth 600 is refused on 3.11 and may parse on 3.12/3.13; either way no RecursionError may escape parse()."""
    entity = getattr(adapter, "entity_id", None)
    head = b"{" + (b'"entity_id": ' + json.dumps(str.__str__(entity)).encode() + b", " if entity is not None else b"")
    payload = head + b'"x": ' + b'{"x":' * 600 + b"1" + b"}" * 600 + b"}"
    try:
        adapter.parse(payload)
    except ValueError:
        pass
    except RecursionError:
        pytest.fail("parse raised RecursionError")


# ------------------------------------------------------------------ entity comparison when a side is not text

def outcome(fn):
    try:
        return ("ok", fn())
    except Exception as exc:  # the exception type is part of what is pinned
        return ("raised", type(exc).__name__)


MISMATCH = ("raised", "ValueError")


@pytest.mark.parametrize("reported", [None, 123, 5.5, True, ["light.a"], {"id": "light.a"}])
def test_ha_non_text_reported_entity_is_a_different_entity(reported):
    result = outcome(lambda: LAMP.parse(enc({"entity_id": reported, "state": "on"})))
    assert result == MISMATCH


def test_ha_missing_reported_entity_is_a_different_entity():
    assert outcome(lambda: LAMP.parse(enc({"state": "on"}))) == MISMATCH


@pytest.mark.parametrize("reported", [None, "5", 6, True])
def test_ha_non_text_configured_entity_does_not_match_other_values(reported):
    a = lamp(entity_id=5)
    doc = {"entity_id": reported, "state": "on"}
    assert outcome(lambda: a.parse(enc(doc))) == MISMATCH


def test_ok_ha_equal_non_text_entities_still_match():
    a = lamp(entity_id=5)
    c, = a.parse(enc({"entity_id": 5, "state": "on"})).claims
    assert c.value is True


@pytest.mark.parametrize("reported", [None, 123, 5.5, True, ["light.a"]])
def test_snapshot_non_text_reported_entity_is_a_different_entity(reported):
    result = outcome(lambda: SNAP_B.parse(enc({"entity_id": reported, "state": "on"})))
    assert result == MISMATCH


def test_snapshot_missing_reported_entity_is_a_different_entity():
    assert outcome(lambda: SNAP_B.parse(enc({"state": "on"}))) == MISMATCH


# ------------------------------------------------------------------ ha_sim lamp: a non-text state is never read as on/off

@pytest.mark.parametrize("state", [True, False])
def test_lamp_boolean_state_is_not_read_as_power(state):
    c, = LAMP.parse(enc({"entity_id": "light.a", "state": state})).claims
    assert isinstance(c.value, str) and c.value.startswith("<non-text state")


# ------------------------------------------------------------------ constructor kind: judged by real text

def test_ha_kind_subclass_with_unknown_text_is_refused():
    with pytest.raises(ValueError):
        lamp(kind=Lie("zzz"))


def test_probe_kind_subclass_with_unknown_text_is_refused():
    with pytest.raises(ValueError):
        ProbeAdapter(kind=Lie("zzz"), resource_id="r", properties={"power": "power"})


def test_snapshot_target_kind_subclass_with_unknown_text_is_refused():
    with pytest.raises(ValueError):
        SnapshotEntityAdapter(entity_id="sensor.a", emits={("r", "temp"): (Lie("zzz"), None)})


def test_ok_kind_subclass_with_real_text_still_works():
    a = lamp(kind=Never("lamp"))
    c, = a.parse(enc({"entity_id": "light.a", "state": "off"})).claims
    assert c.value is False
    p = ProbeAdapter(kind=Never("tv"), resource_id="r", properties={"power": "power", "input": "input"})
    assert [x.property for x in p.parse(enc({"power": "on", "input": "hdmi_2"})).claims] == ["power", "input"]
    s = SnapshotEntityAdapter(entity_id="light.a", emits={("r", "power"): (Never("boolean"), None)})
    assert s.parse(enc({"entity_id": "light.a", "state": "on"})).claims[0].value is True


# ------------------------------------------------------------------ entity match: judged by real text

def test_ha_configured_entity_subclass_cannot_match_another_entity():
    with pytest.raises(ValueError):
        lamp(entity_id=Lie("light.other")).parse(enc({"entity_id": "light.a", "state": "on"}))


def test_snapshot_configured_entity_subclass_cannot_match_another_entity():
    s = SnapshotEntityAdapter(entity_id=Lie("light.other"), emits={("r", "power"): ("boolean", None)})
    with pytest.raises(ValueError):
        s.parse(enc({"entity_id": "light.a", "state": "on"}))


def test_ok_configured_entity_subclass_with_same_text_still_matches():
    c, = lamp(entity_id=Never("light.a")).parse(enc({"entity_id": "light.a", "state": "on"})).claims
    assert c.value is True
    s = SnapshotEntityAdapter(entity_id=Never("light.a"), emits={("r", "power"): ("boolean", None)})
    assert s.parse(enc({"entity_id": "light.a", "state": "on"})).claims[0].value is True


# ------------------------------------------------------------------ R0 CLI: an empty trial path is not the current directory

def test_r0_stop_with_empty_trial_dir_writes_nothing_in_cwd(tmp_path, monkeypatch, capsys):
    monkeypatch.chdir(tmp_path)
    rc = cli.main(["stop", ""])
    assert rc != 0
    assert not (tmp_path / "KILL").exists()
    assert "trial" in capsys.readouterr().err


def test_r0_erase_trial_with_empty_trial_dir_deletes_nothing_in_cwd(tmp_path, monkeypatch, capsys):
    monkeypatch.chdir(tmp_path)
    (tmp_path / "KILL").write_text("")
    (tmp_path / "data.txt").write_text("keep")
    rc = cli.main(["erase-trial", "", "--erasures-log", str(tmp_path.parent / (tmp_path.name + "-erasures.log"))])
    assert rc != 0
    assert (tmp_path / "data.txt").read_text() == "keep"
    assert (tmp_path / "KILL").exists()


def test_ok_r0_stop_on_real_directory_creates_kill(tmp_path):
    assert cli.main(["stop", str(tmp_path)]) == 0
    assert (tmp_path / "KILL").is_file()


def test_ok_r0_stop_with_dot_still_means_current_directory(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    assert cli.main(["stop", "."]) == 0
    assert (tmp_path / "KILL").is_file()


def test_ok_r0_erase_trial_after_stop(tmp_path):
    trial = tmp_path / "trial"
    trial.mkdir()
    (trial / "x").write_text("x")
    assert cli.main(["stop", str(trial)]) == 0
    assert cli.main(["erase-trial", str(trial), "--erasures-log", str(tmp_path / "erasures.log")]) == 0
    assert not trial.exists()


# ------------------------------------------------------------------ owner_words_source: recorded_on judged by real date

class LenientDate(date):
    def __gt__(self, other):
        return False

    def __lt__(self, other):
        return False

    def __sub__(self, other):
        class Zero:
            days = 0
        return Zero()


REC = date(2026, 10, 2)


def test_recorded_date_subclass_cannot_admit_an_old_quote():
    with pytest.raises(ValueError):
        check_owner_words_source("Ben, directly in chat, 2020-01-01 10:00 CT", LenientDate(2026, 10, 2))


def test_recorded_date_subclass_cannot_admit_a_future_quote():
    with pytest.raises(ValueError):
        check_owner_words_source("Ben, directly in chat, 2030-01-01 10:00 CT", LenientDate(2026, 10, 2))


class CallerError(Exception):
    pass


@pytest.mark.parametrize("recorded", ["2026-10-02", None, 20261002, datetime(2026, 10, 2, 10, 0)])
def test_non_date_recorded_on_is_refused_with_the_callers_error(recorded):
    with pytest.raises(CallerError):
        check_owner_words_source("Ben, directly in chat, 2026-10-02 10:00 CT", recorded, error=CallerError)


def test_ok_owner_words_source_window():
    for day in ("2026-10-02", "2026-10-01"):
        src = f"Ben, directly in chat, {day} 10:00 CT"
        assert check_owner_words_source(src, REC) == src
        assert check_owner_words_source(src, LenientDate(2026, 10, 2)) == src
    relayed = "Ben's words relayed by agent, 2026-10-02 23:59 CT"
    assert check_owner_words_source(relayed, REC) == relayed
    for day in ("2026-09-30", "2026-10-03"):
        with pytest.raises(ValueError):
            check_owner_words_source(f"Ben, directly in chat, {day} 10:00 CT", REC)


def test_ok_ordinary_reports_parse_as_before():
    assert LAMP.parse(enc({"entity_id": "light.a", "state": "on"})).claims[0].value is True
    assert LAMP.parse(enc({"entity_id": "light.a", "state": "unavailable"})).claims[0].value == "unavailable"
    assert [c.value for c in TV.parse(enc({"entity_id": "media_player.a", "state": "playing",
                                           "attributes": {"source": "hdmi_2"}})).claims] == ["playing", "hdmi_2"]
    assert LOCK.parse(enc({"entity_id": "lock.a", "state": "locked"})).claims[0].value == "locked"
    assert PROBE_L.parse(enc({"fw": "1", "on": True})).claims[0].value is True
    assert SNAP.parse(enc({"entity_id": "media_player.a", "state": "playing"})).claims[0].property == "media_state"
    assert TSTAT.parse(enc({"fw": "1", "temp_c": 21})).claims[0].value == 21


class EqualToEverything:
    """A non-text object that compares equal to every kind name."""

    def __eq__(self, other):
        return True

    def __hash__(self):
        return 0


def test_ha_non_text_kind_is_refused():
    with pytest.raises(ValueError):
        lamp(kind=EqualToEverything())


def test_probe_non_text_kind_is_refused():
    with pytest.raises(ValueError):
        ProbeAdapter(kind=EqualToEverything(), resource_id="r", properties={"power": "power"})


def test_snapshot_non_text_target_kind_is_refused():
    with pytest.raises(ValueError):
        SnapshotEntityAdapter(entity_id="light.a", emits={("r", "power"): (EqualToEverything(), None)})
