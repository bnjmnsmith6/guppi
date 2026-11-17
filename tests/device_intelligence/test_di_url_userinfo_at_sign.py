"""redact_url must redact the whole userinfo of a URL whose password holds a raw ``@`` (Phase 1 practice fix).

URL parsers (``urllib.parse.urlsplit``, browsers, HTTP clients) take the userinfo up to the *last* ``@`` of the authority, so in
``https://admin:hun@ter2@cam.test/`` the password is ``hun@ter2`` and the host is ``cam.test``.  Before this fix ``redact_url``
stopped at the first ``@`` and kept ``ter2@`` in the redacted text.  All hosts here are synthetic (``.test``)."""
from __future__ import annotations

import re
from urllib.parse import urlsplit

import pytest

from guppi.device_intelligence.textscan import redact_url

LEAKS = [
    ("https://admin:hun@ter2@cam.test/x", "ter2"),
    ("https://admin:a@b@c@cam.test/x", "b@c"),
    ("//admin:hun@ter2@cam.test/x", "ter2"),
    ("http:\\\\admin:hun@ter2@cam.test", "ter2"),
    ("see https://admin:hun@ter2@cam.test/x now", "ter2"),
    ("https://admin:hun@ter2@cam.test?sig=S1", "ter2"),
]


@pytest.mark.parametrize("url,secret", LEAKS)
def test_no_part_of_a_password_holding_an_at_sign_survives(url, secret):
    out = redact_url(url)
    assert secret not in out, out
    assert "hun" not in out and "admin" not in out, out


@pytest.mark.parametrize("url", ["https://admin:hun@ter2@cam.test/x", "https://u:a@b@c@cam.test:8443/x?q=1"])
def test_the_host_left_after_redaction_is_the_host_a_parser_sees(url):
    out = redact_url(url)
    assert urlsplit(out).hostname == urlsplit(url).hostname, out
    assert out.startswith("https://REDACTED@" + urlsplit(url).netloc.rpartition("@")[2]), out


@pytest.mark.parametrize("url,expected", [
    ("https://cam.test/a@b", "https://cam.test/a@b"),                      # an @ in the path is not userinfo
    ("https://u@cam.test/a@b", "https://REDACTED@cam.test/a@b"),           # userinfo ends at the authority, not at a later @
    ("https://u:p@cam.test/x", "https://REDACTED@cam.test/x"),             # the ordinary case is unchanged
    ("mail me at a@cam.test", "mail me at a@cam.test"),                    # not a URL
])
def test_an_at_sign_outside_the_authority_is_left_alone(url, expected):
    assert redact_url(url) == expected



_FIRST_AT_RULE = re.compile(r"(?i)([a-z][a-z0-9+.-]*:[/\\]*|(?<![^\s\"'(<=])//)([^\s/\\@<>]+@)")     # the rule before this fix


@pytest.mark.parametrize("url", ["https://cam.test?next=a@b", "https://admin:p@ss@cam.test#frag@x", "https://cam.test/?q=a@b",
                                 "https://u:p@cam.test/x", "https://admin:hun@ter2@cam.test/x"])
def test_redaction_never_keeps_more_than_the_first_at_rule_kept(url):
    """The fix only extends a userinfo match to a later @ before the path; it never redacts less than before (an @ after ? or #
    is still over-redacted, as it was)."""
    before = _FIRST_AT_RULE.sub(lambda m: m.group(1) + "REDACTED@", url)
    out = redact_url(url)
    if "REDACTED@" not in before:
        assert out == url == before
    else:
        prefix, _, kept = out.partition("REDACTED@")
        assert before.startswith(prefix + "REDACTED@") and before.endswith(kept), (out, before)
