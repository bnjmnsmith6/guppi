"""redact_url must judge a query or fragment parameter name as a URL parser (and a server) reads it: percent-decoded.

``?%74oken=...`` is the parameter ``token`` to ``urllib.parse.parse_qsl`` and to HTTP servers, but ``redact_url`` compared the raw
spelling of the name, so the credential-like value stayed in the text that reconciliation stores and research events report.
DI-0-SPEC 4.5: "Query values whose name contains token, key, secret, password, auth or sig are replaced with REDACTED when stored."
All hosts and values here are synthetic (``.test``)."""
from __future__ import annotations

from urllib.parse import parse_qsl

import pytest

from guppi.device_intelligence import identity
from guppi.device_intelligence.textscan import redact_url

ENCODED = [
    ("https://cam.test/x?%74oken=SYNTHSECRET1", "SYNTHSECRET1"),
    ("https://cam.test/x?api%5Fkey=SYNTHSECRET2", "SYNTHSECRET2"),
    ("https://cam.test/x?pass%77ord=SYNTHSECRET3", "SYNTHSECRET3"),
    ("https://cam.test/x?%73ig=SYNTHSECRET4", "SYNTHSECRET4"),
    ("https://cam.test/x#%74oken=SYNTHSECRET5", "SYNTHSECRET5"),
    ("https://cam.test/x?to%6Ben=SYNTHSECRET7", "SYNTHSECRET7"),
    ("https://cam.test/x?access_%74oken=SYNTHSECRET8", "SYNTHSECRET8"),
    ("https://cam.test/x?%54OKEN=SYNTHSECRET9", "SYNTHSECRET9"),
    ("see https://cam.test/x?%74oken=SYNTHSECRET10 now", "SYNTHSECRET10"),
    ("//cam.test/x?%74oken=SYNTHSECRET11", "SYNTHSECRET11"),
    ("https://cam.test/x?a=1&%70assword=SYNTHSECRET12;b=2", "SYNTHSECRET12"),
]


def _decoded_names(url: str) -> list[str]:
    tail = url.split("#", 1)[1] if "#" in url else url.split("?", 1)[1]
    return [n for n, _ in parse_qsl(tail.replace(";", "&"), keep_blank_values=True)]


@pytest.mark.parametrize("url,secret", ENCODED)
def test_a_percent_encoded_credential_name_is_redacted(url, secret):
    assert any(n.lower() in ("token", "api_key", "password", "sig", "access_token") for n in _decoded_names(url)), url
    out = redact_url(url)
    assert secret not in out, out
    assert "REDACTED" in out, out


def test_reconciliation_stores_no_value_of_a_percent_encoded_credential_name():
    rec = {"record_id": "r1", "channel": "mdns", "keys": {"name": "https://cam.test/x?%74oken=SYNTHSECRET1", "model": "m"}}
    assert "SYNTHSECRET1" not in identity.sanitize_record(rec)["keys"]["name"]


def test_the_encoded_name_itself_is_kept_byte_for_byte():
    assert redact_url("https://cam.test/x?%74oken=SYNTHSECRET1&b=2") == "https://cam.test/x?%74oken=REDACTED&b=2"


UNCHANGED = [
    "https://cam.test/x?model=TCL",
    "https://cam.test/x?%6dodel=TCL",                       # decodes to the harmless name "model"
    "https://cam.test/x?%2574oken=LITERAL",                 # decodes once to "%74oken", which is not a credential name
    "https://cam.test/x?%zz=KEEP",                          # an invalid escape is left as written
    "https://cam.test/x?%FF=KEEP&b=2",                      # an escape that is not UTF-8 does not raise
    "https://cam.test/a%2Fb?x=1",                           # encoded characters in the path are untouched
    "plain text with %74oken=NOTAURL",
]


@pytest.mark.parametrize("text", UNCHANGED)
def test_names_that_do_not_decode_to_a_credential_name_are_left_alone(text):
    assert redact_url(text) == text


def test_plain_credential_names_are_still_redacted():
    assert redact_url("https://cam.test/x?token=S&model=TCL") == "https://cam.test/x?token=REDACTED&model=TCL"
