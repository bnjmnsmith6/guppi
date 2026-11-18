"""R0-PR2: no-outbound and no-dynamic-execution guards (R0-TV-16, and the static half of R0-TV-17).

The receiver may import `socket` to bind and listen.  It may not connect, resolve names, use an HTTP client, a websocket, an HA
library, or `getattr` / `setattr` / `exec` / `eval` / `importlib`.  Written as a static scan of the receiver modules.
"""
from __future__ import annotations

import ast
from r0_helpers import REPO

R0 = REPO / "src" / "guppi" / "r0"
# Receiver-side modules in this PR (the HA sender in ha/push.py is allowed its one outbound POST).
RECEIVER_FILES = [R0 / "kill.py", R0 / "inbox.py", R0 / "receiver.py"]

FORBIDDEN_IMPORTS = {
    "urllib", "urllib.request", "urllib.client", "http.client", "httpx", "requests", "aiohttp",
    "websocket", "websockets", "ssl", "homeassistant", "hass_api", "importlib", "ctypes",
    "subprocess", "multiprocessing", "asyncio", "ftplib", "smtplib", "telnetlib", "xmlrpc",
}
# socket itself is allowed; these attributes are not.
FORBIDDEN_ATTR = {
    "connect", "create_connection", "getaddrinfo", "gethostbyname", "gethostbyaddr", "getnameinfo",
    "sendto", "sendmsg",
}
FORBIDDEN_NAMES = {"getattr", "setattr", "exec", "eval", "compile", "__import__"}
FORBIDDEN_MODULE_ATTR = {"import_module", "load_module", "exec_module"}


def _trees():
    files = []
    for path in RECEIVER_FILES:
        assert path.is_file(), f"missing {path.name}"
        files.append((path, ast.parse(path.read_text(), filename=str(path))))
    return files


def test_r0_tv_16_receiver_modules_exist():
    assert {p.name for p, _ in _trees()} == {"kill.py", "inbox.py", "receiver.py"}


def test_r0_tv_16_no_forbidden_imports():
    problems = []
    for path, tree in _trees():
        for node in ast.walk(tree):
            names = []
            if isinstance(node, ast.Import):
                names = [a.name for a in node.names]
            elif isinstance(node, ast.ImportFrom):
                names = [((node.module or "") if node.level == 0 else "relative")]
            for n in names:
                top = n.split(".")[0]
                if n in FORBIDDEN_IMPORTS or top in FORBIDDEN_IMPORTS:
                    problems.append(f"{path.name}: imports {n}")
    assert problems == []


def test_r0_tv_16_no_connect_dns_or_client_calls():
    problems = []
    for path, tree in _trees():
        for node in ast.walk(tree):
            if isinstance(node, ast.Call):
                fn = node.func
                if isinstance(fn, ast.Name) and fn.id in FORBIDDEN_NAMES:
                    problems.append(f"{path.name}:{node.lineno}: calls {fn.id}")
                if isinstance(fn, ast.Attribute) and fn.attr in FORBIDDEN_ATTR | FORBIDDEN_MODULE_ATTR:
                    problems.append(f"{path.name}:{node.lineno}: calls .{fn.attr}")
    assert problems == []


def test_r0_tv_16_no_getattr_setattr_exec_eval_importlib():
    problems = []
    for path, tree in _trees():
        for node in ast.walk(tree):
            if isinstance(node, ast.Name) and node.id in FORBIDDEN_NAMES:
                problems.append(f"{path.name}:{node.lineno}: name {node.id}")
            if isinstance(node, ast.Attribute) and node.attr in {"getattr", "setattr"}:
                problems.append(f"{path.name}:{node.lineno}: attribute {node.attr}")
    assert problems == []


def test_r0_tv_16_socket_is_used_only_to_listen():
    """socket may be imported, and bind/listen/accept/close/setsockopt/settimeout/getsockname are allowed."""
    allowed = {"socket", "AF_INET", "AF_INET6", "SOCK_STREAM", "SOL_SOCKET", "SO_REUSEADDR",
               "bind", "listen", "accept", "close", "setsockopt", "settimeout", "getsockname",
               "shutdown", "fileno", "recv", "sendall", "setblocking", "timeout", "error", "herror", "gaierror"}
    # A coarse check: every socket attribute used is in the listen-side allow list, or is the module itself.
    problems = []
    for path, tree in _trees():
        for node in ast.walk(tree):
            if isinstance(node, ast.Attribute):
                # socket.X or sock.X — we can't always tell.  Flag only attributes that are clearly outbound.
                if node.attr in FORBIDDEN_ATTR:
                    problems.append(f"{path.name}:{node.lineno}: .{node.attr}")
    assert problems == []
    # Keep `allowed` referenced so a later tightening can use it; the list documents the listen-side surface.
    assert "bind" in allowed and "connect" not in allowed


def test_r0_tv_16_scanner_catches_a_planted_connect():
    tree = ast.parse("import socket\nsocket.create_connection(('127.0.0.1', 1))\n")
    found = [n.func.attr for n in ast.walk(tree) if isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute)
             and n.func.attr in FORBIDDEN_ATTR]
    assert "create_connection" in found
