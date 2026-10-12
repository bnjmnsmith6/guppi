"""The forbidden-capability scan (design 2.3, boundary test 3).  It looks for lock *commands*, not for the word: the observed
states `unlocked` and `unlocking` are legitimate and must stay representable.  Comments and docstrings are not code."""
from __future__ import annotations

import ast
import re
from pathlib import Path

LOCK_CALL = re.compile(r"(?<![A-Za-z0-9_])lock[./](unlock|open|lock)(?![A-Za-z0-9_])|/api/services/lock")
FORBIDDEN_NAME = re.compile(r"(lock_)?unlock(_door)?|open_lock|unlock_lock")
FORBIDDEN_STRING = {"unlock"}                    # the service name itself, as in {"domain": "lock", "service": "unlock"}
DENY_LIST_NAME = "NEVER_REGISTERED"


def _docstring_nodes(tree: ast.AST) -> set[int]:
    out = set()
    for node in ast.walk(tree):
        if isinstance(node, (ast.Module, ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)) and node.body:
            first = node.body[0]
            if isinstance(first, ast.Expr) and isinstance(first.value, ast.Constant) and isinstance(first.value.value, str):
                out.add(id(first.value))
    return out


def _deny_list_nodes(tree: ast.AST) -> set[int]:
    """Every node inside the value of an assignment to the single named deny-list constant."""
    out = set()
    for node in ast.walk(tree):
        targets = node.targets if isinstance(node, ast.Assign) else [node.target] if isinstance(node, ast.AnnAssign) else []
        if any(isinstance(t, ast.Name) and t.id == DENY_LIST_NAME for t in targets) and getattr(node, "value", None) is not None:
            out |= {id(n) for n in ast.walk(node.value)}
    return out


def findings(source: str, filename: str = "<fixture>") -> list[tuple[str, int, str]]:
    tree = ast.parse(source)
    skip = _docstring_nodes(tree) | _deny_list_nodes(tree)
    out: list[tuple[str, int, str]] = []
    for node in ast.walk(tree):
        if id(node) in skip:
            continue
        name = None
        if isinstance(node, ast.Constant) and isinstance(node.value, str):
            if LOCK_CALL.search(node.value) or node.value in FORBIDDEN_STRING:
                out.append((filename, node.lineno, node.value))
            continue
        if isinstance(node, ast.Name):
            name = node.id
        elif isinstance(node, ast.Attribute):
            name = node.attr
        elif isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            name = node.name
        elif isinstance(node, ast.arg):
            name = node.arg
        elif isinstance(node, ast.keyword):
            name = node.arg
        if name and FORBIDDEN_NAME.fullmatch(name):
            out.append((filename, getattr(node, "lineno", 0), name))
    return out


def scan_tree(root: Path) -> list[tuple[str, int, str]]:
    out: list[tuple[str, int, str]] = []
    for path in sorted(root.rglob("*.py")):
        out += findings(path.read_text(), str(path))
    return out
