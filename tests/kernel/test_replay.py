"""Requirement 7 (reproducibility) at the architectural level: derived state is a pure function of the ledger.

Every open restores the derived tables from the ledger's derivation records and reconciles them: each derivation whose
adapter is installed is re-derived from the raw evidence and must equal its record; the rest stay unverified (and block
action) until their adapter is installed.  ``rebuild_into`` copies ONLY the ledger into a fresh database and requires every
derivation to reproduce.  If anything hidden (wall-clock reads, unordered iteration, leftover mutable state, governance
read as of "now" instead of as of the event) had leaked into derivation, re-deriving would disagree with the record.
"""
from __future__ import annotations

import pytest

from dataclasses import replace

from guppi.kernel import EvidenceKernel, GovernanceError, Reason, Status
from guppi.kernel.store import DerivedStateMismatch
from synthetic import T0, add_estimate_source, add_thermostat_clone, build_world, send, send_line, thermostat_payload

DERIVED = ("resource", "source", "mapping", "mapping_status", "interpretation", "observation")
from datetime import timedelta  # noqa: E402


def secs(n):
    return timedelta(seconds=n)


def rich_history(world):
    """Governance, good data, invalid data, disputes, every kind of quarantine, a release, and a revocation."""
    k, ids = world.kernel, world.ids
    add_thermostat_clone(world, "tstat-b")
    add_estimate_source(world, "model-1")
    world.s1()
    world.s2("75.2")
    send(world, "tstat-b", temp_c=30.0, omit=("setpoint_c",))                              # a dispute (and tstat-b never reports a setpoint)
    world.clock.advance(seconds=5)
    world.s1(temp_c=9999)                                                                    # invalid
    world.clock.advance(seconds=1)
    world.s1(setpoint_c=99)                                                                  # the only source of the setpoint now reports nonsense
    k.ingest("src.nobody", b"PWR=75")                                                        # unregistered
    k.ingest(ids.s1, thermostat_payload(T0, fw="2"))                                         # schema version
    k.ingest(ids.s2, b"not,enough\n")                                                        # adapter error
    send_line(world, "model-1", "75.2")
    world.clock.advance(seconds=1)
    first = world.s1(temp_c=21.0)
    world.clock.advance(seconds=1)
    world.clock.set(T0 + secs(8))                                                            # wall time jumps backwards
    k.reinterpret([first.raw_seq], actor="operator", mapping_id=world.mapping_ids["s1"])     # supersedes an interpretation
    world.clock.set(T0 + secs(20))
    k.revoke_mapping(world.mapping_ids["s2"], actor="operator", rationale="sensor found to be miscalibrated")
    world.s2("75.2")                                                                         # now quarantined
    return k


def dump(kernel, table):
    return kernel._conn.execute(f"SELECT * FROM {table} ORDER BY rowid").fetchall()


def grid(kernel):
    nows = [T0 - secs(10), T0, T0 + secs(60), T0 + secs(400), T0 + secs(5000)]
    return [(now, upto) for now in nows for upto in range(0, kernel.last_seq + 1)]


def answers(kernel):
    out = []
    for now, upto in grid(kernel):
        for p in kernel.project_all(now=now, upto_seq=upto):
            out.append((now, upto, p))
    return out


def test_rebuilding_from_the_ledger_alone_reproduces_everything(world, tmp_path):
    k = rich_history(world)
    rebuilt = k.rebuild_into(tmp_path / "rebuilt.db")
    assert dump(rebuilt, "ledger") == dump(k, "ledger") and rebuilt.verify_chain() is None
    for table in DERIVED:
        assert dump(rebuilt, table) == dump(k, table), f"derived table {table} differs after a rebuild"
    original, replay = answers(k), answers(rebuilt)
    # 5 query instants x 3 properties x every horizon 1..last_seq (horizon 0 predates the resource's registration, so nothing is declared yet)
    assert len(original) == 5 * k.last_seq * 3
    assert replay == original                                                                    # every (now, horizon, property) identical
    statuses = {p.status for _, _, p in original}
    assert {Status.KNOWN, Status.DISPUTED, Status.UNKNOWN, Status.STALE, Status.INVALID} <= statuses, "the history should exercise every status"


def test_derived_state_is_replaceable_even_if_it_is_corrupted(world, tmp_path):
    k = rich_history(world)
    honest = [(n, u, p) for n, u, p in answers(k)]
    k._conn.execute("UPDATE observation SET value = '{\"t\":\"n\",\"v\":\"1000\"}', quality = 'valid'")
    k._conn.execute("UPDATE mapping_status SET status = 'approved'")
    assert answers(k) != honest, "the vandalism should have changed what the original database says"
    rebuilt = k.rebuild_into(tmp_path / "rebuilt.db")
    assert k.verify_chain() is None                                                              # the ledger itself was not touched
    assert answers(rebuilt) == honest                                                            # and the ledger is enough to recover the truth


def test_a_rebuild_with_changed_adapter_code_fails_loudly_and_keeps_nothing(world, tmp_path):
    """Re-deriving needs the code that actually ran.  With an impostor installed under the thermostat's reference, the rebuild
    names every derivation it cannot reproduce and leaves no partial database behind; the original is untouched."""
    from test_quarantine import Impostor
    k = rich_history(world)
    ids = world.ids
    honest = answers(k)
    k.install_adapter(ids.adapter1, Impostor(resource_id=ids.zone, temperature=ids.temperature, setpoint=ids.setpoint, fan_on=ids.fan_on,
                                             unit=ids.canonical_unit))
    with pytest.raises(DerivedStateMismatch) as failure:
        k.rebuild_into(tmp_path / "rebuilt.db")
    assert failure.value.problems and all("needs adapter" in p and ids.adapter1 in p for p in failure.value.problems)
    assert not (tmp_path / "rebuilt.db").exists()
    assert answers(k) == honest


def test_derived_state_restored_at_open_is_unverified_until_re_derived_and_then_equals_what_was_derived(world, db_path):
    """Opened with no adapter installed, every derivation comes back exactly as recorded, but only those the gates decide without
    adapter code (e.g. an unregistered source) can be re-derived; every answer resting on the rest says DERIVATION_UNVERIFIED
    and is not actionable.  Installing the adapters re-derives them - each against the governance in force at its own event,
    including a mapping revoked since - and then everything equals what was derived, actionability included."""
    k = rich_history(world)
    adapters = dict(k._adapters)
    tables, honest = {t: dump(k, t) for t in DERIVED}, answers(k)
    k.close()
    cold = EvidenceKernel(db_path, world.clock, {})
    restored = {t: dump(cold, t) for t in DERIVED}
    assert restored["interpretation"] != tables["interpretation"]                               # the verified flag differs ...
    unflagged = lambda dumped: {t: rows if t != "interpretation" else [r[:-2] + r[-1:] for r in rows] for t, rows in dumped.items()}  # noqa: E731
    assert unflagged(restored) == unflagged(tables)                                              # ... nothing else does
    assert 0 < len(cold.unverified_derivations()) < len(tables["interpretation"])
    was_actionable = 0
    for (_, _, was), (_, _, now) in zip(honest, answers(cold), strict=True):
        assert replace(now, uncertainties=was.uncertainties, actionable=was.actionable) == was
        assert not now.actionable
        was_actionable += was.actionable
        if now.supporting or now.conflicting:
            assert Reason.DERIVATION_UNVERIFIED in now.uncertainties
    assert was_actionable
    for ref, adapter in adapters.items():
        cold.install_adapter(ref, adapter)
    assert cold.unverified_derivations() == []
    assert ({t: dump(cold, t) for t in DERIVED}, answers(cold)) == (tables, honest)


def test_a_crashed_derivation_stays_visible_through_a_rebuild_and_only_an_explicit_reinterpret_repairs_it(world, tmp_path, monkeypatch):
    """A rebuild reproduces what was decided, faithfully: a payload whose derivation never committed stays uninterpreted (and is
    surfaced by projections), rather than being silently derived by the rebuild.  Repair is an explicit, recorded act."""
    k = world.kernel
    real = k._derive_entry
    monkeypatch.setattr(k, "_derive_entry", lambda *a, **kw: (_ for _ in ()).throw(RuntimeError("power cut")))
    with pytest.raises(RuntimeError):
        receipt_seq = k.last_seq + 1
        k.ingest(world.ids.s1, thermostat_payload(T0))
    monkeypatch.setattr(k, "_derive_entry", real)
    assert [e.reasons for e in k.quarantine_inspect()] == [(Reason.UNINTERPRETED,)]            # visible, not hidden
    rebuilt = k.rebuild_into(tmp_path / "rebuilt.db")
    assert [e.reasons for e in rebuilt.quarantine_inspect()] == [(Reason.UNINTERPRETED,)]
    p = rebuilt.project(world.ids.zone, world.ids.temperature, now=T0)
    assert p.status is Status.UNKNOWN and p.quarantined_raw_seqs == (receipt_seq,)
    rebuilt.reinterpret([receipt_seq], actor="operator")
    assert rebuilt.quarantine_inspect() == []
    assert rebuilt.project(world.ids.zone, world.ids.temperature, now=T0).status is Status.KNOWN


def test_rebuild_refuses_a_target_that_already_has_history(world, tmp_path):
    other = build_world(tmp_path / "busy.db", ids=world.ids)
    other.kernel.close()
    with pytest.raises(GovernanceError, match="empty"):
        world.kernel.rebuild_into(tmp_path / "busy.db")


def test_rebuilt_ledger_is_byte_identical_including_the_hash_chain(world, tmp_path):
    k = rich_history(world)
    rebuilt = k.rebuild_into(tmp_path / "rebuilt.db")
    head = lambda kernel: kernel._conn.execute("SELECT row_hash FROM ledger ORDER BY seq DESC LIMIT 1").fetchone()[0]    # noqa: E731
    assert head(rebuilt) == head(k)
