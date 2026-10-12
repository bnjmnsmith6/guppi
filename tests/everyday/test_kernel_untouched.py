"""F1 / AC7 / boundary test 7: Everyday 0.1 changes nothing in the kernel or the layers beside it.  The baseline is the design's base
commit (main after PR #8); the committed patch is empty and must stay empty."""
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
BASE = "a50e65729cd23838edadaf3d01518c6e330afe7f"
PATCH = ROOT / "docs" / "everyday" / "kernel-diff-since-design-base.patch"
UNCHANGED = ["src/guppi/kernel", "src/guppi/eligibility", "src/guppi/expectations", "src/guppi/domains", "src/guppi/corroboration"]


def _git(*args):
    return subprocess.run(["git", *args], cwd=ROOT, capture_output=True, text=True)


def _history_or_skip():
    """A checkout has the history (CI fetches all of it).  A scratch copy made by the mutation tool has no .git at all and, like the
    existing freeze-diff test, skips there; a repository whose history is *shallow* fails loudly instead of proving nothing."""
    if not (ROOT / ".git").exists():
        pytest.skip("no .git in this copy (a mutation-tool scratch copy); the kernel-diff tests run in every real checkout and in CI")
    assert _git("cat-file", "-e", f"{BASE}^{{commit}}").returncode == 0, "fetch full history (CI uses fetch-depth: 0)"


def test_the_baseline_commit_is_available():
    _history_or_skip()


@pytest.mark.case("F1")
def test_the_kernel_and_its_neighbours_are_byte_identical_to_the_design_base():
    _history_or_skip()
    diff = _git("diff", BASE, "--", *UNCHANGED)
    assert diff.returncode == 0 and diff.stdout == "", diff.stdout[:400]
    assert PATCH.read_bytes() == b"", "the committed patch must be empty"


def test_no_historical_report_changed():
    _history_or_skip()
    diff = _git("diff", "--name-only", BASE, "--", "docs/experiments", "docs/research", "pyproject.toml")
    assert diff.stdout.strip() == ""
