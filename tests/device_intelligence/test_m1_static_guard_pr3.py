"""DI-1 / M1 (offline awareness), PR 3: the PR 3 test helper is test-only too (extends critique C3 without editing the PR 1 guard)."""
from __future__ import annotations

import ast
from pathlib import Path

SRC = Path(__file__).resolve().parents[2] / "src" / "guppi"


def test_nothing_under_src_imports_the_pr3_scene_helper():
    offenders = []
    for path in SRC.rglob("*.py"):
        for node in ast.walk(ast.parse(path.read_text())):
            names = [a.name for a in node.names] if isinstance(node, (ast.Import, ast.ImportFrom)) else []
            module = node.module if isinstance(node, ast.ImportFrom) and node.module else ""
            if any("m1_scenes" in n.split(".") for n in [*names, *module.split(".")]):
                offenders.append(str(path.relative_to(SRC)))
    assert offenders == []


def test_replay_and_timeline_exist_and_only_replay_ingests():
    assert (SRC / "awareness" / "replay.py").exists() and (SRC / "awareness" / "timeline.py").exists()
    assert ".ingest(" not in (SRC / "awareness" / "timeline.py").read_text()
