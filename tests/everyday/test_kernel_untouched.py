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


def test_the_baseline_commit_is_available():
    # not a skip: if the history is shallow the guard below would silently prove nothing
    assert _git("cat-file", "-e", f"{BASE}^{{commit}}").returncode == 0, "fetch full history (CI uses fetch-depth: 0)"


@pytest.mark.case("F1")
def test_the_kernel_and_its_neighbours_are_byte_identical_to_the_design_base():
    diff = _git("diff", BASE, "--", *UNCHANGED)
    assert diff.returncode == 0 and diff.stdout == "", diff.stdout[:400]
    assert PATCH.read_bytes() == b"", "the committed patch must be empty"


def test_no_historical_report_changed():
    diff = _git("diff", "--name-only", BASE, "--", "docs/experiments", "docs/research", "pyproject.toml")
    assert diff.stdout.strip() == ""
