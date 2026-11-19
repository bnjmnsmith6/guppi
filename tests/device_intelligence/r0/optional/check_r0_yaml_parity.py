"""Bedrock PR1 re-check must-fix 9: the shipped package parses identically with PyYAML (HA's loader family) and json, and each
input on which they disagree is refused by the lint's strict loader.  Runs locally only; see README.md here."""
from __future__ import annotations

import json
from pathlib import Path

import pytest

import yaml  # plain import: a missing package is a collection error, never a skip (Bedrock re-check 2, must-fix 1)

from guppi.r0 import ha_lint as L

PACKAGE = Path(__file__).resolve().parents[4] / "src" / "guppi" / "r0" / "ha" / "guppi_r0_package.yaml"


def test_shipped_package_parses_identically():
    text = PACKAGE.read_text()
    assert yaml.safe_load(text) == json.loads(text) == L.load_package(text)


@pytest.mark.parametrize("text", ['{"x": 1e3}', '{"x": "\\ud83d\\ude00"}', '{"x":\t1}'])
def test_each_yaml_json_disagreement_is_real_and_refused(text):
    try:
        same = yaml.safe_load(text) == json.loads(text)
    except Exception:
        same = False
    assert not same                                  # a real PyYAML/json disagreement (or a YAML error)
    assert _refused(text)


def test_duplicate_key_is_refused():
    """PyYAML and json both keep the last value here; the danger is silently accepting it, so the lint refuses it."""
    assert yaml.safe_load('{"x": 1, "x": 2}') == {"x": 2}
    assert _refused('{"x": 1, "x": 2}')


def _refused(text):
    try:
        L.load_package(text)
    except ValueError:
        return True
    return bool(L.check_text(text))
