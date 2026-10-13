"""DI-AC4: the offline guard holds, and it is proven to fire (test plan section 1)."""
from __future__ import annotations

import ast
import pathlib
import socket
import subprocess
import urllib.request

import pytest

import di_offline_guard as conftest

PKG = pathlib.Path(__file__).resolve().parents[2] / "src" / "guppi" / "device_intelligence"


@pytest.mark.offline_guard_meta
@pytest.mark.parametrize("attempt", [
    lambda: socket.socket(),
    lambda: socket.getaddrinfo("docs.vendor-a.test", 443),
    lambda: socket.create_connection(("127.0.0.1", 9)),
    lambda: urllib.request.urlopen("https://docs.vendor-a.test/"),
    lambda: subprocess.run(["true"]),
], ids=["socket", "getaddrinfo", "create_connection", "urlopen", "subprocess"])
def test_guard_refuses_and_records(attempt):
    before = len(conftest.ATTEMPTS)
    with pytest.raises(Exception):
        attempt()
    assert len(conftest.ATTEMPTS) > before, "the attempt was not seen by the audit hook"


def test_guard_hook_is_installed():
    import sys
    assert getattr(sys, "_guppi_di_offline_hook", False)


FORBIDDEN_MODULES = {"socket", "ssl", "urllib", "http", "ftplib", "smtplib", "subprocess", "multiprocessing", "asyncio",
                     "requests", "httpx", "aiohttp", "scrapy", "twisted", "importlib", "ctypes", "pickle", "marshal", "shelve",
                     "yaml", "webbrowser", "telnetlib", "xmlrpc", "socketserver", "selectors", "select"}
FORBIDDEN_CALLS = {"exec", "eval", "compile", "__import__", "open", "breakpoint", "input"}
FORBIDDEN_ATTR_CALLS = {"system", "popen", "fork", "load_module", "import_module", "loads"}
FORBIDDEN_GUPPI = ("guppi.kernel", "guppi.everyday", "guppi.sources", "guppi.eligibility", "guppi.corroboration",
                   "guppi.expectations", "guppi.domains")


def _modules():
    files = sorted(PKG.glob("*.py"))
    assert files, "the device_intelligence package is missing"
    return [(f, ast.parse(f.read_text(), filename=str(f))) for f in files]


def test_ps5_ps6_static_surface():
    """PS-5 / PS-6: the package imports nothing that can reach a network, run a process, load code or touch other GUPPI layers, and
    calls no exec/eval/open.  (File access is the tests' and fixtures' business, never the package's.)"""
    problems = []
    for f, tree in _modules():
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                names = [a.name for a in node.names]
            elif isinstance(node, ast.ImportFrom):
                names = [("." * node.level) + (node.module or "")]
            else:
                names = []
            for n in names:
                top = n.lstrip(".").split(".")[0]
                if not n.startswith(".") and top in FORBIDDEN_MODULES and n != "urllib.parse":   # parsing only, no I/O
                    problems.append(f"{f.name}: imports {n}")
                if n.startswith(FORBIDDEN_GUPPI):
                    problems.append(f"{f.name}: imports {n}")
            if isinstance(node, ast.Call):
                fn = node.func
                if isinstance(fn, ast.Name) and fn.id in FORBIDDEN_CALLS:
                    problems.append(f"{f.name}:{node.lineno}: calls {fn.id}")
                if isinstance(fn, ast.Attribute) and (fn.attr in FORBIDDEN_ATTR_CALLS or fn.attr.startswith(("exec", "spawn"))):
                    problems.append(f"{f.name}:{node.lineno}: calls .{fn.attr}")
    assert not problems, problems
