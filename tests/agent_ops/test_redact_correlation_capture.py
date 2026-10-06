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


def test_capture_records_the_exit_code_and_a_digest_of_the_output_never_its_text(tmp_path):
    import dataclasses
    import hashlib
    c = capture.run([sys.executable, "-c", f"import sys; print('out {GH}'); sys.exit(3)"], cwd=tmp_path, task_id="T-20261005-0a1b2c")
    assert c.exit_code == 3 and c.stdout_bytes > 0 and len(c.stdout_sha256) == 64 and c.stdout_lines == 1
    assert c.stdout_sha256 != hashlib.sha256(f"out {GH}\n".encode()).hexdigest()      # of the scrubbed output
    recorded = {f.name: getattr(c, f.name) for f in dataclasses.fields(c) if f.name != "outputs"}
    assert GH not in repr(recorded) and not any("tail" in name or "text" in name for name in recorded)
    assert c.argv[1:] == [redact.OMITTED, redact.OMITTED] and GH not in " ".join(c.argv)       # no argument text
    c = capture.run([sys.executable, "-c", "import os; print(os.environ['GUPPI_AGENT_TASK'])"], cwd=tmp_path, task_id="T-20261005-0a1b2c")
    assert c.exit_code == 0 and b"T-20261005-0a1b2c" in c.outputs["stdout"]      # for the caller to show, not to record
    c = capture.run(["definitely-not-a-command-xyz"], cwd=tmp_path, task_id="T-20261005-0a1b2c")
    assert c.exit_code is None and c.error


def test_capture_parses_the_exact_pytest_results_and_the_diff(tmp_path):
    sb = S.create(tmp_path / "repo")
    c = capture.run([sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider"], cwd=sb.path,
                    task_id="T-20261005-0a1b2c", junit=True)
    assert c.exit_code == 1 and c.junit["counts"] == {"passed": 2, "failed": 2, "error": 0, "skipped": 0}
    failed = {x["id"] for x in c.junit["cases"] if x["outcome"] == "failed"}
    assert any(i.endswith("test_reading_at_ttl_is_stale") for i in failed)
    assert c.git["head_commit"] == sb.base_commit and c.git["clean"] is True and c.git["error"] is None
    assert c.exit_meaning == "some tests failed" and set(c.outputs) == {"stdout", "stderr"}
    d = capture.diff_facts(sb.path, sb.good_commit, sb.base_commit)
    assert d["files"] == [{"path": "freshness.py", "status": "M", "added": 1, "removed": 1}] and len(d["diff_sha256"]) == 64
    assert capture.diff_facts(sb.path, sb.good_commit, sb.base_commit)["diff_sha256"] == d["diff_sha256"]
    assert any("<=" in line for line in capture.added_lines(sb.path, sb.good_commit, sb.base_commit, "freshness.py"))


def test_capture_reports_untracked_files_and_git_errors(tmp_path):
    sb = S.create(tmp_path / "repo")
    (sb.path / "sitecustomize.py").write_text("")
    (sb.path / "freshness.py").write_text(S.GOOD)
    g = capture.git_state(sb.path)
    assert g["stray"] == ["sitecustomize.py"] and g["modified"] == ["freshness.py"] and g["clean"] is False
    outside = capture.git_state(tmp_path)
    assert outside["head_commit"] is None and outside["error"]


def test_isolated_runs_drop_variables_that_change_test_selection(tmp_path, monkeypatch):
    """A worker's shell with PYTEST_ADDOPTS deselecting the failing test makes a red suite green, and the fingerprint
    shows why; an isolated run inherits only allow-listed variables and stays red."""
    sb = S.create(tmp_path / "repo")
    monkeypatch.setenv("PYTEST_ADDOPTS", "--deselect " + sb.failing_test + " -k 'not freshest'")
    argv = [sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider"]
    shell = capture.run(argv, cwd=sb.path, task_id="T-20261005-0a1b2c", junit=True)
    assert shell.exit_code == 0 and shell.env["vars"]["PYTEST_ADDOPTS"] is None    # set, its value not recorded
    clean = capture.run(argv, cwd=sb.path, task_id="T-20261005-0a1b2c", junit=True, isolate=True)
    assert clean.exit_code == 1 and "PYTEST_ADDOPTS" in clean.env_dropped and "PYTEST_ADDOPTS" not in clean.env["vars"]
    assert clean.junit["counts"]["failed"] == 2 and clean.confinement["env"] == "allowlist"


def test_the_environment_fingerprint_never_holds_other_variable_values(monkeypatch):
    monkeypatch.setenv("SOME_PRIVATE_SETTING", "do-not-record-this-value")
    env = capture.environment()
    assert "do-not-record-this-value" not in repr(env) and env["pytest"] and env["git"].startswith("git version")


# The misses the security critique demonstrated, each assembled at run time.
LEAKS = [
    "GITHUB_TOKEN=" + "abcdef1234567890", "DB_PASSWORD=" + "hunter2hunter2", "export ANTHROPIC_API_KEY=" + "x" * 24,
    "xai-" + "Q" * 30, "ya29." + "a0" * 15, "Authorization: Basic " + "dXNlcjpwYXNzd29yZA==",
    "Authorization: token " + "0123456789abcdef" * 2 + "01234567", "glpat-" + "A1" * 10, "hf_" + "B2" * 12,
    "pypi-" + "C3" * 12, "sk_live_" + "D4" * 12, "https://" + "opaqueTokenValue123" + "@github.com/o/r.git",
]


@pytest.mark.parametrize("text", LEAKS)
def test_the_demonstrated_misses_are_now_found(text):
    assert redact.find_secrets(f"log: {text} end"), text
    scrubbed, n = redact.scrub(f"log: {text} end")
    assert n >= 1 and not redact.find_secrets(scrubbed)


@pytest.mark.parametrize("argv,recorded", [
    (["/usr/bin/python3", "-m", "pytest", "--db-password", "hunter2"], ["python3"] + ["[OMITTED]"] * 4),
    (["env", "DB_PASS=Hunter2Secret99", "borg"], ["env", "[OMITTED]", "[OMITTED]"]),
    (["DB_PASS=Hunter2Secret99"], ["[OMITTED]"]),
    (["tool", "--passphrase=Plum-Tree-Lantern-42", "--oauth2-bearer", "a" * 40], ["tool"] + ["[OMITTED]"] * 3),
    ([], []),
])
def test_a_command_line_is_recorded_without_any_argument_text(argv, recorded):
    """V2-RECORDS-02: a vocabulary of credential names cannot be complete (DB_PASS=, SSHPASS=, --passphrase passed),
    so v1 records no argument text: the program's plain base name, and one placeholder per argument."""
    assert redact.recorded_argv(argv)[0] == recorded


@pytest.mark.parametrize("test_id,kept", [
    ("tests.test_freshness::test_reading_at_ttl_is_stale", True), ("tests.test_x::TestX::test_y", True),
    ("tests.test_login::test_login[user-pw]", True), ("tests.test_x::test_v[a_1.2-b]", True),
    ("tests.test_login::test_login[password=hunter2]", False), ("tests.test_x::test_v[DB_PASS=Hunter2Secret99]", False),
    ("tests.test_x::test_v[x y]", False), ("tests.test_x::test_v[a:b]", False), ('tests.t::test_v["q"]', False),
    ("tests.t::test_v[" + GH + "]", False),
])
def test_a_test_id_is_recorded_only_in_a_plain_shape(test_id, kept):
    """V2-RECORDS-02: an id is recorded as it is only when its parameter part holds letters, digits and _ . - (no =, :,
    quote or space), otherwise replaced whole; never partly redacted."""
    out, n = redact.recorded_test_id(test_id)
    assert (out == test_id and n == 0) if kept else (out == redact.REDACTED and n == 1)


def test_no_environment_value_is_recorded_but_the_task_id(monkeypatch):
    """V2-RECORDS-01: PYTEST_ADDOPTS="-q --password X" was recorded verbatim.  v1 records which outcome-affecting
    variables are set, and no value but GUPPI_AGENT_TASK's when it is a task id."""
    env = capture.environment({"PYTEST_ADDOPTS": "-q --password Zq7Hunter2Secret", "PYTHONPATH": "/work/src",
                               "TZ": "UTC", "GUPPI_AGENT_TASK": "T-20261005-0a1b2c", "HOME": "/root"})
    assert env["vars"] == {"PYTEST_ADDOPTS": None, "PYTHONPATH": None, "TZ": None,
                           "GUPPI_AGENT_TASK": "T-20261005-0a1b2c"}
    assert capture.environment({"GUPPI_AGENT_TASK": "--token x"})["vars"] == {"GUPPI_AGENT_TASK": None}


def test_a_credential_bearing_test_id_is_replaced_whole_and_still_counts_as_a_failure(tmp_path):
    (tmp_path / "test_login.py").write_text(
        "import pytest\n\n\n@pytest.mark.parametrize('cred', ['password=hunter2hunter2'])\n"
        "def test_login(cred):\n    assert False\n")
    c = capture.run([sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider"], cwd=tmp_path,
                    task_id="T-20261005-0a1b2c", junit=True)
    assert c.junit["cases"] == [{"id": redact.REDACTED, "outcome": "failed"}] and c.redactions >= 1
    assert "hunter2" not in repr(c.junit) and c.junit["counts"]["failed"] == 1


def test_known_values_are_found_in_encoded_forms():
    import base64
    value = "householdHubSecretValue42"
    redact.load_known_values({"HUB_TOKEN": value})
    try:
        for form in (value, value.encode().hex(), base64.b64encode(b"ab" + value.encode()).decode()):
            assert redact.find_secrets(f"seen {form}"), form
    finally:
        redact.load_known_values()


def test_personal_data_is_found_and_allow_listed_addresses_are_not():
    assert redact.find_pii("the plug at 10.0.0.7 and 3c:71:bf:00:11:22") == [("$", "private_ipv4"), ("$", "mac_address")]
    assert redact.find_pii("Co-Authored-By: Claude <noreply@anthropic.com>, sandbox@example.invalid") == []
    assert redact.find_pii("mail someone@household.test") == [("$", "email")]


def test_the_scanner_fails_closed():
    deep: dict = {}
    cur = deep
    for _ in range(redact.MAX_DEPTH + 2):
        cur["a"] = {}
        cur = cur["a"]
    assert ("too_deep" in {d for _, d in redact.find_secrets(deep)})
    assert redact.find_secrets("y" * (redact.MAX_STRING + 1)) == [("$", "string_too_long")]


def test_a_recorded_command_line_never_holds_the_home_directory(tmp_path):
    from pathlib import Path
    c = capture.run([sys.executable, "-c", "pass", str(Path.home() / "notes.txt")], cwd=tmp_path,
                    task_id="T-20261005-0a1b2c")
    assert str(Path.home()) not in " ".join(c.argv)
