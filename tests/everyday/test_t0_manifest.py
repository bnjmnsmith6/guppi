"""T0: the pre-registration is frozen and well formed (F9)."""
import pytest

import everyday_cases as ec


@pytest.mark.case("F9")
def test_results_are_single_closed_tokens():
    assert ec.lint(ec.load()) == []


def test_lint_rejects_alternatives():
    """Positive control for F9: the lint is not vacuous."""
    for bad in ("matched or unchanged", "unverified:a/b", "either", "unverified:made_up_reason", "matched/unchanged"):
        assert ec.lint({"X1": {"id": "X1", "result": bad}}), bad
    assert ec.lint({"X1": {"id": "X1", "result": {"a": "matched", "b": "x y"}}})


def test_manifest_matches_frozen_case_file():
    assert ec.manifest_ok(), "cases.json changed without a recorded reason (update cases.sha256 and the change log in the PR)"


def test_case_file_and_design_table_list_the_same_ids():
    assert sorted(ec.doc_case_ids()) == sorted(ec.load())


def test_case_counts_match_the_design():
    by_group = {}
    for cid in ec.load():
        by_group[cid[0]] = by_group.get(cid[0], 0) + 1
    assert by_group == {"A": 11, "B": 13, "C": 19, "D": 19, "E": 13, "F": 9}
