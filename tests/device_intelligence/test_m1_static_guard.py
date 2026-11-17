"""DI-1 / M1 (offline awareness): the static surface of the new code (docs/integration/M1-AWARENESS-SPEC.md, sections 2 and 8, and
critique C3).  Covers every file in `src/guppi/awareness/` and, once it exists, the adapter `src/guppi/sources/sim_ha_snapshot.py`.
The DI-0 guard (`test_di_offline_guard.py`) covers only `device_intelligence/*.py`; this one is stricter and separate.  Written before
the implementation."""
from __future__ import annotations

import ast
from pathlib import Path

SRC = Path(__file__).resolve().parents[2] / "src" / "guppi"
AWARENESS = SRC / "awareness"
ADAPTER = SRC / "sources" / "sim_ha_snapshot.py"
REPLAY = "awareness/replay.py"

FORBIDDEN_MODULES = {"socket", "ssl", "urllib", "http", "ftplib", "smtplib", "subprocess", "multiprocessing", "asyncio", "threading",
                     "requests", "httpx", "aiohttp", "scrapy", "twisted", "importlib", "ctypes", "pickle", "marshal", "shelve",
                     "yaml", "webbrowser", "telnetlib", "xmlrpc", "socketserver", "selectors", "select", "os", "shutil", "sqlite3",
                     "tempfile", "pathlib", "io", "glob"}
ALLOWED_GUPPI = {"guppi.kernel", "guppi.kernel.contract", "guppi.sources._wire", "guppi.sources.sim_ha_snapshot",
                 "guppi.device_intelligence.inventory", "guppi.device_intelligence.identity", "guppi.device_intelligence.textscan"}
FORBIDDEN_CALLS = {"exec", "eval", "compile", "__import__", "open", "breakpoint", "input", "EvidenceKernel"}
FORBIDDEN_ATTR_CALLS = {"system", "popen", "fork", "load_module", "import_module", "loads", "load"}
GOVERNANCE = {"register_resource", "register_source", "propose_mapping", "approve_mapping", "revoke_mapping", "reinterpret",
              "install_adapter", "install_archived_adapter", "rebuild_into"}
SERVICE_VERBS = {"turn_on", "turn_off", "toggle", "media_play", "media_pause", "media_stop", "media_play_pause", "play_media",
                 "select_source", "volume_set", "volume_mute", "volume_up", "volume_down", "open_cover", "close_cover",
                 "set_temperature", "press", "send_command"}
TEST_ONLY = ("m1_world", "m1_helpers", "di_helpers", "conftest")


def _docstrings(tree: ast.AST) -> set[int]:
    out = set()
    for node in ast.walk(tree):
        if isinstance(node, (ast.Module, ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)) and node.body:
            first = node.body[0]
            if isinstance(first, ast.Expr) and isinstance(first.value, ast.Constant) and isinstance(first.value.value, str):
                out.add(id(first.value))
    return out


def _imports(tree: ast.AST, package: str) -> list[str]:
    names = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            names += [a.name for a in node.names]
        elif isinstance(node, ast.ImportFrom):
            if node.level:
                base = package.rsplit(".", node.level - 1)[0] if node.level > 1 else package
                names.append(f"{base}.{node.module}" if node.module else base)
            else:
                names.append(node.module or "")
    return names


def surface_problems(source: str, rel: str) -> list[str]:
    """Every rule violation in one file.  ``rel`` is the path below src/guppi, e.g. 'awareness/snapshot.py'."""
    tree = ast.parse(source)
    package = "guppi." + rel.rsplit("/", 1)[0].replace("/", ".")
    own = package if package == "guppi.awareness" else None
    problems = []
    for name in _imports(tree, package):
        top = name.split(".")[0]
        if top in FORBIDDEN_MODULES:
            problems.append(f"{rel}: imports {name}")
        if top in TEST_ONLY or name.split(".")[-1] in TEST_ONLY:
            problems.append(f"{rel}: imports test code {name}")
        if top == "guppi" and name not in ALLOWED_GUPPI and not (own and name.startswith("guppi.awareness")) \
                and not (rel.startswith("sources/") and name in ("guppi.sources", "guppi.sources._wire")):
            problems.append(f"{rel}: imports {name}")
    skip = _docstrings(tree)
    for node in ast.walk(tree):
        if isinstance(node, ast.Call):
            fn = node.func
            if isinstance(fn, ast.Name) and fn.id in FORBIDDEN_CALLS:
                problems.append(f"{rel}:{node.lineno}: calls {fn.id}")
            if isinstance(fn, ast.Attribute):
                if fn.attr in FORBIDDEN_ATTR_CALLS or fn.attr.startswith(("exec", "spawn")):
                    problems.append(f"{rel}:{node.lineno}: calls .{fn.attr}")
                if fn.attr in GOVERNANCE or (isinstance(fn, ast.Attribute) and fn.attr == "EvidenceKernel"):
                    problems.append(f"{rel}:{node.lineno}: governance call .{fn.attr}")
                if fn.attr == "ingest" and rel != REPLAY:
                    problems.append(f"{rel}:{node.lineno}: .ingest outside {REPLAY}")
        if isinstance(node, ast.Constant) and isinstance(node.value, str) and id(node) not in skip:
            text = node.value
            if "/api/" in text or text.rsplit(".", 1)[-1] in SERVICE_VERBS or text in SERVICE_VERBS:
                problems.append(f"{rel}:{node.lineno}: service-shaped string {text!r}")
    return problems


def _files() -> list[tuple[str, Path]]:
    files = [(f"awareness/{p.name}", p) for p in sorted(AWARENESS.glob("*.py"))]
    if ADAPTER.exists():                                     # critique C3: covered from the moment the file lands (PR 3)
        files.append(("sources/sim_ha_snapshot.py", ADAPTER))
    return files


def test_the_awareness_package_has_the_pr1_modules():
    names = {rel for rel, _ in _files()}
    assert {"awareness/__init__.py", "awareness/snapshot.py", "awareness/recognize.py"} <= names
    assert not list(AWARENESS.glob("*/")) or all(not p.is_dir() or p.name == "__pycache__" for p in AWARENESS.iterdir())


def test_awareness_and_the_snapshot_adapter_keep_their_static_surface():
    problems = []
    for rel, path in _files():
        problems += surface_problems(path.read_text(), rel)
    assert problems == []


def test_no_other_layer_imports_awareness_and_nothing_in_src_imports_test_code():
    offenders = []
    for path in sorted(SRC.rglob("*.py")):
        rel = path.relative_to(SRC).as_posix()
        names = _imports(ast.parse(path.read_text()), "guppi." + rel.rsplit("/", 1)[0].replace("/", "."))
        if not rel.startswith("awareness/") and any(n.startswith("guppi.awareness") for n in names):
            offenders.append(rel)
        if any(n.split(".")[0] in TEST_ONLY or n.split(".")[-1] in TEST_ONLY for n in names):
            offenders.append(rel)
    assert offenders == []


# --------------------------------------------------------------------------- positive and negative controls (the guard can fail)

def test_controls_imports():
    assert surface_problems("import socket\n", "awareness/x.py")
    assert surface_problems("import os\n", "awareness/x.py")
    assert surface_problems("from guppi.everyday import engine\n", "awareness/x.py")
    assert surface_problems("from guppi.kernel.kernel import EvidenceKernel\n", "awareness/x.py")
    assert surface_problems("from guppi.device_intelligence import registrar\n", "awareness/x.py")
    assert surface_problems("import m1_world\n", "awareness/x.py")
    assert surface_problems("from ..everyday import engine\n", "awareness/x.py")
    assert surface_problems("from guppi.sources import ha_sim\n", "sources/sim_ha_snapshot.py")
    assert not surface_problems("from guppi.kernel import StateProjection\nfrom . import snapshot\nimport json\n", "awareness/x.py")
    assert not surface_problems("from guppi.kernel.contract import Claim\nfrom ._wire import parse_iso8601\n", "sources/sim_ha_snapshot.py")
    assert not surface_problems("from guppi.device_intelligence import textscan\n", "awareness/x.py")


def test_controls_calls():
    assert surface_problems("open('f')\n", "awareness/x.py")
    assert surface_problems("import json\njson.loads(b)\n", "awareness/x.py")
    assert surface_problems("k.register_source('s', 'd', 'a')\n", "awareness/x.py")
    assert surface_problems("k.approve_mapping(1, 'a', 'r', [])\n", "awareness/replay.py")
    assert surface_problems("EvidenceKernel(':memory:', clock)\n", "awareness/replay.py")
    assert surface_problems("k.ingest('s', b'')\n", "awareness/timeline.py")
    assert surface_problems("k.ingest('s', b'')\n", "sources/sim_ha_snapshot.py")
    assert not surface_problems("k.ingest('s', b'')\n", "awareness/replay.py")
    assert not surface_problems("k.project('r', 'p', now=now)\n", "awareness/timeline.py")


def test_controls_service_strings():
    assert surface_problems("S = 'media_player.turn_on'\n", "awareness/x.py")
    assert surface_problems("S = 'turn_off'\n", "awareness/x.py")
    assert surface_problems("S = '/api/services/x'\n", "awareness/x.py")
    assert not surface_problems('"""Never sends turn_on."""\nT = "call_service"\n', "awareness/x.py")
