"""The stable building blocks: secret detection, the correlation id, and captured execution."""
from __future__ import annotations

import sys
from datetime import datetime, timezone

import pytest

from agent_ops import capture, correlation, redact
from agent_ops.experiment import sandbox as S

# Credential-shaped strings, assembled at run time so that no literal credential sits in the repository.
GH = "ghp_" + "a1B2c3D4e5F6g7H8i9J0k1L2m3N4o5P6q7R8"
AWS = "AKIA" + "ABCDEFGHIJKLMNOP"
PK = "-----BEGIN " + "RSA PRIVATE KEY-----"


@pytest.mark.parametrize("text", [GH, AWS, PK, "Authorization: Bearer abcdefghijklmnop123", "password=hunter2hunter2",
                                  "https://user:s3cretpass@example.com/repo.git", "api_key: 'abcdef123456'"])
def test_credential_shaped_text_is_found_and_scrubbed(text):
    assert redact.find_secrets(f"before {text} after")
    scrubbed, n = redact.scrub(f"before {text} after")
    assert n >= 1 and not redact.find_secrets(scrubbed)


def test_ordinary_text_is_not_a_secret():
    for text in ("the test reading_at_ttl_is_stale failed", "token budget exceeded in the planner", "sha256 deadbeef" * 3,
                 "git diff --binary base head", "verifier: worker-b"):
        assert redact.find_secrets(text) == [], text


def test_sensitive_keys_and_nested_values_are_found():
    assert ("$.body.token", "sensitive_key") in redact.find_secrets({"body": {"token": "x"}})
    assert redact.find_secrets({"body": {"token": redact.REDACTED}}) == []
    found = redact.find_secrets({"a": [{"b": f"see {GH}"}]})
    assert found and found[0][0] == "$.a[0].b"
    assert redact.find_secrets({GH: 1}) and GH not in str(redact.find_secrets({GH: 1}))   # a secret key is never echoed


def test_task_ids_are_strict_and_deterministic_when_asked():
    t = correlation.new_task_id(datetime(2026, 10, 5, tzinfo=timezone.utc), "0a1b2c")
    assert t == "T-20261005-0a1b2c" and correlation.is_task_id(t)
    for bad in ("T-2026105-0a1b2c", "T-20261005-0A1B2C", "T-20261005-0a1b2c\n", "x T-20261005-0a1b2c", None, 5):
        assert not correlation.is_task_id(bad)
    with pytest.raises(ValueError):
        correlation.new_task_id(token="zz")


def test_the_id_travels_through_branch_trailer_and_pr_body():
    t = "T-20261005-0a1b2c"
    assert correlation.branch_name(t, "Fix TTL boundary!") == f"agent/{t}/fix-ttl-boundary"
    assert correlation.from_branch(f"agent/{t}/fix") == t and correlation.from_branch("main") is None
    msg = f"fix: restore the strict boundary\n\n{correlation.trailer(t)}\nCo-Authored-By: x"
    assert correlation.extract(commit_message=msg, branch=f"agent/{t}/fix")["task_id"] == t


def test_ci_extraction_never_passes_through_injected_text_and_shows_conflicts():
    t, u = "T-20261005-0a1b2c", "T-20261005-ffffff"
    injected = f"Agent-Task: {t}\n::set-output name=x::y\nAgent-Task: $(rm -rf /)\nAgent-Task: {t} ; echo"
    r = correlation.extract(pr_body=injected)
    assert r["task_id"] == t and r["conflict"] is False
    r = correlation.extract(branch=f"agent/{t}/x", commit_message=f"Agent-Task: {u}")
    assert r["task_id"] is None and r["conflict"] is True and set(r["sources"]) == {"branch", "commit_trailer"}
    assert correlation.extract()["task_id"] is None


def test_capture_records_exit_code_hashes_tail_and_scrubs(tmp_path):
    c = capture.run([sys.executable, "-c", f"import sys; print('out {GH}'); sys.exit(3)"], cwd=tmp_path, task_id="T-20261005-0a1b2c")
    assert c.exit_code == 3 and c.stdout_bytes > 0 and len(c.stdout_sha256) == 64
    assert GH not in c.stdout_tail and redact.REDACTED in c.stdout_tail and c.redactions >= 1
    assert GH not in " ".join(c.argv)
    c = capture.run([sys.executable, "-c", "import os; print(os.environ['GUPPI_AGENT_TASK'])"], cwd=tmp_path, task_id="T-20261005-0a1b2c")
    assert c.exit_code == 0 and "T-20261005-0a1b2c" in c.stdout_tail
    c = capture.run(["definitely-not-a-command-xyz"], cwd=tmp_path, task_id="T-20261005-0a1b2c")
    assert c.exit_code is None and c.error


def test_capture_parses_the_exact_pytest_results_and_the_diff(tmp_path):
    sb = S.create(tmp_path / "repo")
    c = capture.run([sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider"], cwd=sb.path,
                    task_id="T-20261005-0a1b2c", junit=True)
    assert c.exit_code == 1 and c.junit["counts"] == {"passed": 2, "failed": 2, "error": 0, "skipped": 0}
    failed = {x["id"] for x in c.junit["cases"] if x["outcome"] == "failed"}
    assert any(i.endswith("test_reading_at_ttl_is_stale") for i in failed)
    assert c.git["head_commit"] == sb.base_commit and c.git["dirty"] is False
    d = capture.diff_facts(sb.path, sb.good_commit, sb.base_commit)
    assert d["files"] == [{"path": "freshness.py", "status": "M", "added": 1, "removed": 1}] and len(d["diff_sha256"]) == 64
    assert capture.diff_facts(sb.path, sb.good_commit, sb.base_commit)["diff_sha256"] == d["diff_sha256"]
    assert any("<=" in line for line in capture.added_lines(sb.path, sb.good_commit, sb.base_commit, "freshness.py"))
