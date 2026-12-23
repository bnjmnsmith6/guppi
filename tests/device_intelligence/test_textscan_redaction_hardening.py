"""Hardening of ``textscan.redact_url`` after PR #60 (percent-encoded credential parameter names).

Closes the gaps recorded by the PR #60 reviews, all synthetic (``.test`` hosts, made-up values):

* ``+`` in a query or fragment name is a space to a form decoder (``urllib.parse.parse_qsl``): ``token+`` is ``token `` and
  ``api+key`` is ``api key``.  ``%2B`` is a literal ``+`` and is not a space.
* ``%20`` inside a name is a space too (``api%20key``).
* compound credential names that DI-0-SPEC 4.5 ("name contains ... key") covers but the exact list missed: ``access_key``,
  ``private_key``, ``AWSAccessKeyId``, ``oauth``; and the hyphen spelling ``api-key``.
* single-page-app fragments that carry the query after a route: ``#/cb?sig=...``.
* a parameter value that is itself a URL with a credential query: ``?next=https://e.test/?token=...``.
* PR #60 mutant M02 (drop the raw-name check) is not equivalent: ``?%2apikey=...`` needs the raw spelling.
* boundary inputs must not raise, and benign names and values must stay byte for byte.
"""
from __future__ import annotations

from urllib.parse import parse_qsl

import pytest

from guppi.device_intelligence import identity
from guppi.device_intelligence import textscan
from guppi.device_intelligence.textscan import redact_url

S = "SYNTHSECRET1"


def _leaks(text: str, secret: str = S) -> bool:
    return secret in redact_url(text)


# ---------------------------------------------------------------- '+' and spaces in parameter names
PLUS_NAMES = [
    "token+", "token++", "+sig", "pwd+", "sig+", "auth+", "key+", "+key", "+auth", "+code", "+p",
    "api+key", "api%20key", "api+%20key", "x+auth", "session+id", "%20token+", "token+%20", "+token+",
    "my+secret", "API+KEY", "%74oken+",
]


@pytest.mark.parametrize("name", PLUS_NAMES)
@pytest.mark.parametrize("where", ["?", "#"])
def test_a_plus_or_space_in_a_credential_name_is_redacted(name, where):
    url = f"https://cam.test/x{where}{name}={S}&b=2"
    tail = url.split(where, 1)[1]
    decoded = [n for n, _ in parse_qsl(tail.replace(";", "&"), keep_blank_values=True)]
    # a form decoder reads a credential name, possibly with spaces where the stored spelling has '_' (``api key`` is ``api_key``)
    assert any(textscan._sensitive_name(n) or textscan._sensitive_name("_".join(n.split())) for n in decoded), (url, decoded)
    out = redact_url(url)
    assert S not in out, out
    assert out == f"https://cam.test/x{where}{name}=REDACTED&b=2"                   # the name itself is kept as written


def test_plus_names_separated_by_semicolons_and_inside_text():
    assert not _leaks("https://cam.test/x?a=1;token+=" + S)
    assert not _leaks("see https://cam.test/x?api+key=" + S + " now")
    assert not _leaks("//cam.test/x?token+=" + S)


def test_reconciliation_stores_no_value_of_a_plus_padded_credential_name():
    rec = {"record_id": "r1", "channel": "mdns", "keys": {"name": "https://cam.test/x?token+=" + S, "model": "m"}}
    assert S not in identity.sanitize_record(rec)["keys"]["name"]


LITERAL_PLUS_OR_BENIGN_PLUS = [
    "https://cam.test/x?api%2Bkey=KEEP",          # %2B is a literal '+', not a space
    "https://cam.test/x?q=a+b",
    "https://cam.test/x?sort=name+asc",
    "https://cam.test/x?a+b=c",
    "https://cam.test/x?user+name=bob",
    "https://cam.test/x?page=2+3",
    "https://cam.test/x?hot+key=1",
]


@pytest.mark.parametrize("text", LITERAL_PLUS_OR_BENIGN_PLUS)
def test_literal_plus_and_benign_plus_names_are_left_alone(text):
    assert redact_url(text) == text


# ---------------------------------------------------------------- compound credential names (DI-0-SPEC 4.5 drift)
COMPOUND = [
    "access_key", "ACCESS_KEY", "Access-Key", "accessKey", "access+key", "private_key", "privateKey", "private-key",
    "AWSAccessKeyId", "awsaccesskeyid", "aws_access_key_id", "oauth", "OAuth", "api-key", "x-api-key", "X-Api-Key",
    "%61ccess_key", "access%5Fkey",
]


@pytest.mark.parametrize("name", COMPOUND)
def test_compound_credential_names_are_redacted(name):
    assert redact_url(f"https://cam.test/x?{name}={S}") == f"https://cam.test/x?{name}=REDACTED"
    assert redact_url(f"https://cam.test/x#{name}={S}") == f"https://cam.test/x#{name}=REDACTED"


BENIGN_KEY_LIKE = [
    "monkey", "keyboard", "turkey", "keynote", "keyword", "keys", "hockey", "donkey", "jockey", "turnkey", "hotkey",
    "sort_key", "cache_key", "primary_key", "public_key", "foreign_key", "key_id", "key_name", "key_type", "key_count",
    "oauth_provider", "access_keys", "author", "signal", "country_code", "country-code", "design", "assign", "model",
    "sig-nal", "monkey_key_board", "keyboard_layout",
]


@pytest.mark.parametrize("name", BENIGN_KEY_LIKE)
def test_benign_names_that_merely_contain_key_are_left_alone(name):
    text = f"https://cam.test/x?{name}=KEEP&b=2"
    assert redact_url(text) == text


# ---------------------------------------------------------------- single-page-app fragments
SPA = [
    "https://app.test/#/cb?sig=", "https://app.test/#/cb?code=", "https://app.test/#/cb?auth=", "https://app.test/#/cb?key=",
    "https://app.test/#/cb?token=", "https://app.test/#/x/y?%73ig=", "https://app.test/#/cb?token+=", "https://app.test/#/cb?api+key=",
    "https://app.test/#!?sig=",
]


@pytest.mark.parametrize("prefix", SPA)
def test_a_query_inside_a_fragment_route_is_redacted(prefix):
    assert redact_url(prefix + S) == prefix + "REDACTED"
    assert redact_url(prefix + S + "&state=xyz") == prefix + "REDACTED&state=xyz"


def test_fragment_routes_with_benign_parameters_are_left_alone():
    for text in ["https://app.test/#/cb?state=xyz", "https://app.test/#/home", "https://app.test/#section", "https://app.test/#/a?b=c"]:
        assert redact_url(text) == text


# ---------------------------------------------------------------- a URL nested in a parameter value
NESTED = [
    ("https://cam.test/x?next=https://e.test/?token=" + S, "https://cam.test/x?next=https://e.test/?token=REDACTED"),
    ("https://cam.test/x?next=https://e.test/?token=" + S + "&z=2", "https://cam.test/x?next=https://e.test/?token=REDACTED&z=2"),
    ("https://cam.test/x?next=//e.test/?sig=" + S, "https://cam.test/x?next=//e.test/?sig=REDACTED"),
    ("https://cam.test/x?next=https://e.test/?%74oken=" + S, "https://cam.test/x?next=https://e.test/?%74oken=REDACTED"),
    ("https://cam.test/x?next=https://u:" + S + "@e.test/", "https://cam.test/x?next=https://REDACTED@e.test/"),
    ("https://cam.test/x#next=https://e.test/?token=" + S, "https://cam.test/x#next=https://e.test/?token=REDACTED"),
    ("https://cam.test/x?a=https://e.test/?next=https://f.test/?sig=" + S,
     "https://cam.test/x?a=https://e.test/?next=https://f.test/?sig=REDACTED"),
]


@pytest.mark.parametrize("text,expected", NESTED)
def test_a_url_nested_in_a_parameter_value_is_redacted_too(text, expected):
    assert redact_url(text) == expected


def test_nested_benign_urls_and_question_marks_in_values_are_left_alone():
    for text in ["https://cam.test/x?redirect=https://e.test/?model=TCL", "https://cam.test/x?next=/home?tab=2",
                 "https://cam.test/x?note=see?token=notasecret", "https://cam.test/x?flag"]:
        assert redact_url(text) == text
    assert redact_url("https://cam.test/x?token=ab?cd") == "https://cam.test/x?token=REDACTED"


# ---------------------------------------------------------------- PR #60 mutant M02 and older mutation gaps
def test_m02_the_raw_name_check_is_needed_when_an_escape_eats_a_letter():
    # '%2a' decodes to '*', so the decoded name '*pikey' is not sensitive but the raw name '%2apikey' ends with 'apikey'
    assert redact_url("https://cam.test/x?%2apikey=" + S) == "https://cam.test/x?%2apikey=REDACTED"


def test_an_equals_sign_inside_a_credential_value_is_redacted_whole():
    assert redact_url("https://cam.test/x?token=a=b=c") == "https://cam.test/x?token=REDACTED"


def test_space_padding_around_a_credential_name_is_redacted():
    assert redact_url("https://cam.test/x?%20sig=" + S) == "https://cam.test/x?%20sig=REDACTED"
    assert redact_url("https://cam.test/x?sig%20=" + S) == "https://cam.test/x?sig%20=REDACTED"


def test_part_and_separator_rules_are_pinned():
    assert redact_url("https://cam.test/x?x.auth=" + S) == "https://cam.test/x?x.auth=REDACTED"
    assert redact_url("https://cam.test/x?x-session=" + S) == "https://cam.test/x?x-session=REDACTED"
    assert redact_url("https://cam.test/x?data[jwt]=" + S) == "https://cam.test/x?data[jwt]=REDACTED"
    assert redact_url("https://cam.test/x?credential=" + S) == "https://cam.test/x?credential=REDACTED"


# ---------------------------------------------------------------- boundary inputs: never raise, never change non-URLs
BOUNDARY = [None, 5, b"https://a.test/?token=S", "", "https://", "?", "#", "https://a.test/?", "https://a.test/#",
            "https://a.test/?=", "https://a.test/?=token", "https://a.test/?%ED%A0%80token=" + S, "https://a.test/?%FF%FE=S",
            "https://a.test/?%%37%34oken=" + S, "https://a.test/?%2574oken=LITERAL", "https://a.test/?TOKEN=" + S,
            "HTTPS://A.TEST/?token+=" + S, "http://[::1]/?token=" + S, "https://a.test/?token", "https://a.test/?&token=" + S,
            "https://a.test/?token=" + S + "#", "javascript:alert(1)?token=" + S, "plain text with token+=NOTAURL",
            "https://a.test/?next=https://a.test/?next=https://a.test/?token=" + S, "https://a.test/?+++++=S",
            "https://a.test/#?", "https://a.test/?%", "https://a.test/?%2", "https://a.test/?+", "https://a.test/?+=" + S]


@pytest.mark.parametrize("text", BOUNDARY)
def test_boundary_inputs_do_not_raise(text):
    out = redact_url(text)
    if not isinstance(text, str):
        assert out is text


def test_boundary_inputs_that_carry_a_credential_are_redacted():
    for text in ["HTTPS://A.TEST/?token+=" + S, "http://[::1]/?token=" + S, "https://a.test/?&token=" + S,
                 "https://a.test/?next=https://a.test/?next=https://a.test/?token=" + S, "https://a.test/?%ED%A0%80token=" + S]:
        assert S not in redact_url(text), text


def test_non_url_text_is_returned_unchanged():
    for text in ["plain text with token+=NOTAURL", "Kitchen:Speaker", "SN:ABC123", "?token+=" + S]:
        assert redact_url(text) == text


def test_other_public_functions_reject_non_strings_without_raising():
    for bad in [None, 5, b"password: x", [], {}]:
        assert textscan.is_secret_shaped(bad) is False
        assert textscan.is_instruction_like(bad) is False
        assert textscan.has_keyword_secret(bad) is False
        assert textscan.looks_like_url(bad) is False


# ---------------------------------------------------------------- mutation pins (commit 3)
def test_fragment_route_tail_is_taken_after_the_last_question_mark():
    assert redact_url("https://app.test/#/a?b?sig=" + S) == "https://app.test/#/a?b?sig=REDACTED"


def test_fragment_route_tail_reads_plus_as_space():
    for prefix in ["https://app.test/#/cb?sig+=", "https://app.test/#/cb?+sig=", "https://app.test/#/cb?auth+="]:
        assert redact_url(prefix + S) == prefix + "REDACTED", prefix


def test_a_sensitive_name_that_contains_a_question_mark_is_still_redacted():
    # the route check must only add redaction, never take it away from a name that is already sensitive
    assert redact_url("https://app.test/x?auth.sig?b=" + S) == "https://app.test/x?auth.sig?b=REDACTED"
    assert redact_url("https://app.test/x#auth.sig?b=" + S) == "https://app.test/x#auth.sig?b=REDACTED"


def test_deeply_nested_urls_neither_crash_nor_leak():
    deep = "https://a.test/?" + "n=https://a.test/?" * 300 + "token=" + S
    assert S not in redact_url(deep)
    deep_frag = "https://a.test/#" + "n=https://a.test/#" * 300 + "sig=" + S
    assert S not in redact_url(deep_frag)
    benign = "https://a.test/?" + "n=https://a.test/?" * 5 + "model=TCL"
    assert redact_url(benign) == benign


def test_past_the_nesting_cap_only_values_that_hold_a_url_are_redacted_whole():
    prefix = "https://a.test/?" + "n=https://a.test/?" * 32      # the innermost URL is processed at the cap
    assert redact_url(prefix + "b=2") == prefix + "b=2"
    assert S not in redact_url(prefix + "https://b.test/?token=" + S)


# ---------------------------------------------------------------- linear-time redaction (audit report 2026-12-22-13 blocker)
def _seconds(text: str) -> float:
    import time
    start = time.perf_counter()
    redact_url(text)
    return time.perf_counter() - start


def _nested(levels: int, tail: str) -> str:
    return "https://a.test/" + "?n=https://a.test/" * levels + "?q=" + tail


def test_nested_urls_with_a_long_letter_tail_are_redacted_in_linear_time():
    # 22.7 s on the previous head: nesting re-ran the quadratic URL pattern once per level
    assert _seconds(_nested(32, "a" * 10000)) < 1.0
    assert _seconds(_nested(32, "a" * 100000)) < 1.0
    assert S not in redact_url(_nested(32, "a" * 10000) + "&token=" + S)


def test_repeated_scheme_colons_are_redacted_in_linear_time():
    assert _seconds("https://a.test/?q=" + "a:" * 50000) < 1.0
    assert _seconds("https://a.test/?q=" + "a:" * 100000) < 1.0
    assert _seconds("https://a.test/?q=" + "a:" * 100000 + "u@h") < 1.0


def test_repeated_letters_plus_dots_and_dashes_are_redacted_in_linear_time():
    assert _seconds("a+" * 50000) < 1.0
    assert _seconds("a+" * 100000) < 1.0
    assert _seconds("https://a.test/?q=" + "a" * 100000) < 1.0
    assert _seconds("https://a.test/?q=" + "a+" * 100000) < 1.0
    assert _seconds("a." * 50000) < 1.0
    assert _seconds("a-" * 50000) < 1.0
    assert _seconds("aA" * 50000) < 1.0
    assert _seconds("https://a.test/?" + "token" * 100000) < 1.0


def test_linear_patterns_keep_redacting_credentials():
    assert redact_url("a+a+ https://u:" + S + "@h.test/x?sig=" + S) == "a+a+ https://REDACTED@h.test/x?sig=REDACTED"
    assert redact_url("a:a:a://cam.test/?token=" + S) == "a:a:a://cam.test/?token=REDACTED"
    assert redact_url("see //cam.test/x?pwd=" + S) == "see //cam.test/x?pwd=REDACTED"
    assert redact_url("_https://cam.test/?sig=" + S) == "_https://cam.test/?sig=" + S      # no word boundary: unchanged
    assert redact_url("http:/" + S) == "http:/" + S                                        # one slash and nothing else: no URL


# ---------------------------------------------------------------- mutation pins (audit report 2026-12-22-13)
def test_dot_before_oauth_is_a_compound_separator():
    # kills dropping "." from the compound-name separator class
    assert redact_url("https://a.test/?.oauth=" + S) == "https://a.test/?.oauth=REDACTED"
    assert redact_url("https://a.test/#/cb?.oauth=" + S) == "https://a.test/#/cb?.oauth=REDACTED"


def test_trailing_underscore_after_private_key_is_stripped():
    # kills dropping .strip("_") from the compound-name normalisation
    assert redact_url("https://a.test/?privateKey_=" + S) == "https://a.test/?privateKey_=REDACTED"
    assert redact_url("https://a.test/?_privateKey=" + S) == "https://a.test/?_privateKey=REDACTED"


# ---------------------------------------------------------------- quadratic userinfo rescan (audit report 2026-12-22-13, PR #68 v2 blocker)
def test_nested_urls_with_repeated_colons_ending_in_slash_at_are_redacted_in_linear_time():
    # a failed userinfo match resumed at the next colon inside the same segment and rescanned it: ~20 s end to end on 09bd9e7
    assert _seconds(_nested(32, "a:" * 8000 + "/@")) < 1.0
    assert _seconds(_nested(32, "a:" * 8000 + "x/@")) < 1.0


def test_un_nested_repeated_colons_ending_in_slash_at_are_redacted_in_linear_time():
    assert _seconds("a:" * 100000 + " x/@") < 1.0
    assert _seconds("https://a.test/?q=" + "a:" * 100000 + " x/@") < 1.0


def test_a_later_scheme_inside_a_failed_segment_is_still_redacted():
    # a failed match at "au" must not skip the later "a:a://SEKRET@" start
    assert redact_url("https://h/au@a:a://SEKRET@e.test/") == "https://h/au@a:a://REDACTED@e.test/"
    assert redact_url("au@a:a://SEKRET@e.test/") == "au@a:a://REDACTED@e.test/"


# ---------------------------------------------------------------- userinfo mutation pins (audit report 2026-12-22-13, PR #68 v2)
USERINFO_PINS = [
    ('1a://u@h.test/', '1a://u@h.test/'),
    ('9https://u@h/', '9https://u@h/'),
    ('https://https://a://u@h/', 'https://https://a://REDACTED@h/'),
    ('a://+a://u@h/', 'a://+a://REDACTED@h/'),
    ('a:/==(:u@@<=', 'a:/REDACTED@<='),
    ('//a.://b@c]u@', '//a.://REDACTED@'),
    ('https://https://a@b +_', 'https://https://REDACTED@b +_'),
    ('//a//b/c:-d@', '//a//b/c:REDACTED@'),
    ("a://x'b(//u@h", "a://x'b(//REDACTED@h"),
    ('a://"//u@h/', 'a://"//REDACTED@h/'),
    ("(https://'//u@h", "(https://'//REDACTED@h"),
    ('https:/u@h', 'https:/REDACTED@h'),
    ('https://https://a@b', 'https://https://REDACTED@b'),
    ('a:/b://u@h', 'a:/b://REDACTED@h'),
    ('a:/b:\\u@h', 'a:/b:\\REDACTED@h'),
    ('foo:/bar://user@host', 'foo:/bar://REDACTED@host'),
    ('http://a://b@c', 'http://a://REDACTED@c'),
    ('https://a.test/@x', 'https://a.test/@x'),
    ('https://@h', 'https://@h'),
    ('a://@h', 'a://@h'),
    ('https://]@', 'https://REDACTED@'),
    ('//u:p@h.test/', '//REDACTED@h.test/'),
    (' //u:p@h.test/', ' //REDACTED@h.test/'),
    ('"//u@h.test/', '"//REDACTED@h.test/'),
    ('=//u@h', '=//REDACTED@h'),
    ('x//u@h.test/', 'x//u@h.test/'),
    ('@//u@h', '@//u@h'),
    ('http:\\\\u@h.test/', 'http:\\\\REDACTED@h.test/'),
    ('https:////u@h.test/', 'https:////REDACTED@h.test/'),
    ('1a://u@h', '1a://u@h'),
    ('+a://u@h', '+a://REDACTED@h'),
    ('https://h/au@a:a://SEKRET@e.test/', 'https://h/au@a:a://REDACTED@e.test/'),
    ('au@a:a://SEKRET@e.test/', 'au@a:a://REDACTED@e.test/'),
    ('//u@h//v@w', '//REDACTED@h//v@w'),
    ('https://u@h/v@w', 'https://REDACTED@h/v@w'),
]


@pytest.mark.parametrize("text,expected", USERINFO_PINS)
def test_userinfo_edge_shapes_are_redacted_exactly_as_before(text, expected):
    # scheme-relative boundaries, a leading "@" in the segment, backslash delimiters, schemes that start with a digit,
    # and later schemes after a failed segment or an earlier match
    assert redact_url(text) == expected
