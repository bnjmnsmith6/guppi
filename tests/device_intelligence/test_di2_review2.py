"""DI-2 (offline household awareness): tests added after Bedrock's re-check 2 of PR-B b8cab07 (recheck2 sha 6cc46d7c...), written
before the fix they check.  Plan row HH-21e (pre-registered on PR-A before the fix): a STALE projection whose last value was a hub
assumption is still the hub's assumption (spec principle 1, section 4.3 "Side basis", decision D-DI2-3).  Written by GUPPI Lead's
builder from the recheck2.md text only; no Bedrock probe file was used.  Synthetic fixtures only.  No monkeypatches."""
from __future__ import annotations

import re
import types

import di2_answers as oracle
import di2_world as h
from guppi.awareness import answers
from guppi.awareness import household as hh
from guppi.kernel import Status

TV = ("tv_a", "power")
POWER = "binary_sensor.tv_a_power"


def _scene(tmp_path, first: list, *, first_at: float = 10, cast_at: float = 198, extra: tuple = ()):
    """TV A power from ``first`` (received at ``first_at``), optional extra steps, then Cast ``playing`` observed at ``cast_at``."""
    sched = [(h.at(first_at), h.snap(first)), *extra,
             (h.at(cast_at + 2), h.snap([h.st("media_player.tv_a", "playing", h.at(cast_at))], sid="s-cast"))]
    return h.scene(tmp_path, sched, man=h.manifest_with_assumed("sim." + POWER))


def _reading_sides(sc, now):
    confs = [c for c in hh.conflicts(sc, h.layout(), now=now) if c.subject == TV and c.kind == "READING_VS_SUGGESTION"]
    assert len(confs) == 1, confs
    return [(s.status, s.value, s.basis) for s in confs[0].observed]


def _no_di2_observed_off(lines) -> None:
    """No DI-2 line (template HH_*) tagged OBSERVED carries TV A power "off", and none words it "Observed" / "reported".
    M1's own STALE line is out of scope (spec section 7: DI-2 may not edit M1)."""
    for x in lines:
        if not x.template.startswith("HH_") or '"TV A" power' not in x.text:
            continue
        if '"off"' in x.text:
            assert x.kind != "OBSERVED", x
            assert "Observed" not in x.text and not re.search(r"\breported\b", x.text), x


def test_hh21e_a_stale_hub_assumption_is_never_shown_as_observed(tmp_path):
    """HH-21e main case: the hub assumes TV A power "off" at t+8 s; Cast "playing" at t+198 s; asked at t+205 s."""
    sc = _scene(tmp_path, [h.st(POWER, "off", h.at(8), assumed=True)])
    assert hh.point(sc, TV, h.at(205)).status is Status.STALE
    assert _reading_sides(sc, h.at(205)) == [(Status.STALE, "off", "ASSUMED")]
    ans = answers.is_on(sc, h.layout(), "tv_a", now=h.at(205))
    oracle.is_on_ok(ans)
    assert ans.short.template == "HH_SHORT_CONFLICT_ASSUMED"     # amended after Bedrock re-check 3 (plan HH-21e as amended, HH-21g (3))
    side = [x for x in ans.lines if x.template.startswith("HH_SIDE_POINT")]
    assert [(x.template, x.kind) for x in side] == [("HH_SIDE_POINT_ASSUMED", "ESTIMATED")], side
    assert side[0].text == 'Assumed, not measured: the hub assumes "off" for "TV A" power (3 min ago, 2026-11-01T20:00:08Z).'
    _no_di2_observed_off([ans.short, *ans.lines])


def test_hh21e_a_fresh_hub_assumption_stays_estimated(tmp_path):
    """HH-21e (a): the same assumption still fresh keeps the ESTIMATED projection side (unchanged behaviour)."""
    sc = _scene(tmp_path, [h.st(POWER, "off", h.at(8), assumed=True)], cast_at=18)
    assert _reading_sides(sc, h.at(25)) == [(Status.ESTIMATED, "off", "ASSUMED")]
    ans = answers.is_on(sc, h.layout(), "tv_a", now=h.at(25))
    oracle.is_on_ok(ans)
    assert [x.template for x in ans.lines if x.template.startswith("HH_SIDE_POINT")] == ["HH_SIDE_POINT_ASSUMED"]
    _no_di2_observed_off([ans.short, *ans.lines])


def test_hh21e_a_stale_measured_report_stays_an_old_observation(tmp_path):
    """HH-21e (b): a measured "off" at t+8 s that goes stale is still an (old) observation, not an assumption."""
    sc = _scene(tmp_path, [h.st(POWER, "off", h.at(8))])
    assert _reading_sides(sc, h.at(205)) == [(Status.STALE, "off", "MEASURED")]
    ans = answers.is_on(sc, h.layout(), "tv_a", now=h.at(205))
    oracle.is_on_ok(ans)
    side = [x for x in ans.lines if x.template.startswith("HH_SIDE_POINT")]
    assert [(x.template, x.kind) for x in side] == [("HH_SIDE_POINT", "OBSERVED")], side
    assert side[0].text == 'Observed: "TV A" power reported "off" (3 min ago, 2026-11-01T20:00:08Z).'


def test_hh21e_a_stale_measured_report_tied_with_an_assumption_fails_closed(tmp_path):
    """HH-21e (c): measured and assumed "off" both observed at t+8 s; DI-2 does not pick one, so the side is ASSUMED."""
    sc = _scene(tmp_path, [h.st(POWER, "off", h.at(8))],
                extra=((h.at(12), h.snap([h.st(POWER, "off", h.at(8), assumed=True)], sid="s-assumed")),))
    assert _reading_sides(sc, h.at(205)) == [(Status.STALE, "off", "ASSUMED")]
    ans = answers.is_on(sc, h.layout(), "tv_a", now=h.at(205))
    oracle.is_on_ok(ans)
    _no_di2_observed_off([ans.short, *ans.lines])


def test_a_stale_side_whose_observation_cannot_be_found_fails_closed_to_assumed():
    """Spec 4.3: a STALE projection side with no observation detail to show its basis is ASSUMED, never MEASURED."""
    stale = types.SimpleNamespace(status=Status.STALE, estimate=None, observed_window=None,
                                  last_observed=("off", h.at(8), 197))
    side = hh._side_of_point(stale, TV)
    assert (side.status, side.value, side.observed_at, side.basis) == (Status.STALE, "off", h.at(8), "ASSUMED")


# --------------------------------------------------------------------------- post-code (after mutation run 7 at 85a1dde; labelled)

def test_post_code_an_older_assumption_does_not_change_the_basis_of_a_newer_stale_measured_report(tmp_path):
    """Post-code (run 7 survivors O141, O143): only the observation behind ``last_observed`` (same value and time) sets the basis.
    The hub assumed "off" at t+4 s; a measured "off" at t+8 s is the newest; both go stale.  The side is the old measured report."""
    sc = _scene(tmp_path, [h.st(POWER, "off", h.at(4), assumed=True)], first_at=6,
                extra=((h.at(10), h.snap([h.st(POWER, "off", h.at(8))], sid="s-measured")),))
    p = hh.point(sc, TV, h.at(205))
    assert p.status is Status.STALE and p.last_observed[1] == h.at(8)
    assert {d.basis for d in hh.tl.observation_details(sc.kernel, p)} == {"measured", "estimated"}
    assert _reading_sides(sc, h.at(205)) == [(Status.STALE, "off", "MEASURED")]


def test_post_code_a_side_with_no_value_carries_basis_assumed():
    """Post-code (run 7 survivor O151): a side with no value (here UNKNOWN) fails closed to the basis value ASSUMED itself."""
    unknown = types.SimpleNamespace(status=Status.UNKNOWN, estimate=None, observed_window=None, last_observed=None)
    side = hh._side_of_point(unknown, TV)
    assert (side.value, side.observed_at, side.basis) == (None, None, "ASSUMED")
