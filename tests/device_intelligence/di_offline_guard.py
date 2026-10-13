"""State of the DI-0 offline guard (installed by this directory's conftest)."""
from __future__ import annotations

import sys

BLOCKED_EVENTS = frozenset({
    "socket.__new__", "socket.connect", "socket.bind", "socket.sendto", "socket.sendmsg",
    "socket.getaddrinfo", "socket.gethostbyname", "socket.gethostbyaddr", "socket.getnameinfo",
    "subprocess.Popen", "os.system", "os.exec", "os.posix_spawn", "os.spawn", "os.fork", "os.forkpty",
    "urllib.Request", "http.client.connect", "ftplib.connect", "smtplib.connect", "imaplib.open", "poplib.connect",
    "telnetlib.Telnet.open", "webbrowser.open", "ctypes.dlopen", "ctypes.dlsym", "ctypes.call_function", "ctypes.cdata",
    "os.startfile", "pty.spawn", "_posixsubprocess.fork_exec",
})

_state = {"active": None, "meta": False}
ATTEMPTS: list[tuple[str, str, bool]] = []      # (test id, event, provoked on purpose by a meta-test)


class OfflineGuardViolation(RuntimeError):
    pass


def _hook(event, args):
    if _state["active"] is None or event not in BLOCKED_EVENTS:
        return
    ATTEMPTS.append((_state["active"], event, _state["meta"]))
    raise OfflineGuardViolation(f"DI-0 offline guard: {event} refused")


if not getattr(sys, "_guppi_di_offline_hook", False):
    sys.addaudithook(_hook)
    sys._guppi_di_offline_hook = True
