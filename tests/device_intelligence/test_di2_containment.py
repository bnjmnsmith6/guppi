"""DI-2 (offline household awareness): containment (spec sections 3 and 5; plan HH-41..45).  Written before the code.
HH-41 (kernel diff empty) is checked by agent-ops ci-check and recorded in the results; the kernel's own stability tests also run."""
from __future__ import annotations

import ast
import dataclasses
import hashlib
from pathlib import Path

import test_m1_blockers as blockers
import test_m1_choke_point_v2 as choke
from guppi.awareness import answers, household

ROOT = Path(__file__).resolve().parents[2]
AW = ROOT / "src" / "guppi" / "awareness"
NEW = (AW / "household.py", AW / "answers.py")

# sha256 prefixes (12 hex) of the M1 modules at main 4b39b35; DI-2 may not edit them.  Landing reconciliation: explain.py
# is pinned at R0 c0398f0 (was a28412d5ef49), owner decision HH-44: the four R0 TV lines OBS_R0_MEDIA,
# UNK_R0_NO_CURRENT, NOTE_R0_CLOCK_GAP and NOTE_R0_SECOND_EPOCH.  DI-2 still edits none of these files.
M1_FILES = {"explain.py": "90daedde3738", "infer.py": "5d12e60bd620", "recognize.py": "caddc8fecb49", "replay.py": "cd098337738e",
            "snapshot.py": "4afcd4700ebf", "__init__.py": "cec1ce4dddfb"}
# every top-level definition timeline.py had at 4b39b35, by source-segment sha256 prefix: the helper may only be added
TIMELINE_DEFS = {"Point": "b9744cd1b468", "Change": "5f3b42c3e783", "Timeline": "009ae42ebbda", "observe": "362086b78705",
                 "_kind": "c1b9ef86ad84", "timeline": "d63c990df144", "may_act": "ccb562c90f70",
                 "observation_reasons": "cad4f36fc1b2", "source_descriptions": "13aef471e60d"}
GATE_SHA12 = "9078e750c5c8"


def _sha12(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()[:12]


def test_hh42_the_gate_record_is_unchanged_and_the_m1_guards_see_the_new_files():
    assert _sha12((ROOT / "docs" / "integration" / "di-enrollment-gate.json").read_bytes()) == GATE_SHA12
    scanned = blockers._scan_src()
    assert "awareness/household.py" not in scanned and "awareness/answers.py" not in scanned
    assert all(p.exists() for p in NEW)
    assert {p.name for p in sorted(AW.glob("*.py"))} >= {"household.py", "answers.py"}


def test_hh43_the_new_modules_make_no_raw_or_direct_kernel_read():
    for p in NEW:
        assert blockers.raw_reads(p) == [], p.name
        assert choke.offences(p) == [], p.name
        assert blockers._enrolls(p) == [], p.name


def test_hh44_m1_modules_are_byte_identical_and_timeline_only_gains_the_helper():
    for name, sha in M1_FILES.items():
        assert _sha12((AW / name).read_bytes()) == sha, name
    src = (AW / "timeline.py").read_text()
    defs = {n.name: _sha12(ast.get_source_segment(src, n).encode()) for n in ast.parse(src).body
            if isinstance(n, (ast.FunctionDef, ast.ClassDef))}
    assert {k: defs.get(k) for k in TIMELINE_DEFS} == TIMELINE_DEFS
    assert set(defs) - set(TIMELINE_DEFS) == {"observation_details", "ObservationDetail"}


def test_hh45_no_authority_surface_and_no_forbidden_import():
    bad_fields = {"actionable", "command", "commands", "action", "approve", "approved", "winner", "chosen", "kernel_actionable"}
    for mod in (household, answers):
        for obj in vars(mod).values():
            if dataclasses.is_dataclass(obj) and isinstance(obj, type) and obj.__module__ == mod.__name__:
                assert not {f.name for f in dataclasses.fields(obj)} & bad_fields, obj
    for p in NEW:
        for n in ast.walk(ast.parse(p.read_text())):
            mods = [a.name for a in n.names] if isinstance(n, ast.Import) else [n.module or ""] if isinstance(n, ast.ImportFrom) else []
            for m in mods:
                assert not m.startswith(("guppi.everyday", "guppi.eligibility", "guppi.corroboration", "guppi.expectations")), (p.name, m)
                assert m not in ("guppi.device_intelligence.registrar", "guppi.device_intelligence.approvals"), (p.name, m)


def test_the_new_modules_import_m1_explain_by_name_never_as_an_attribute():
    for p in NEW:
        tree = ast.parse(p.read_text())
        assert not [n for n in ast.walk(tree) if isinstance(n, ast.Attribute) and n.attr in ("explain", "events", "project", "project_all")]
