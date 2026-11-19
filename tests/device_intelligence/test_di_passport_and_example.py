"""Passports end to end on the TV example (EX), firmware and documentation changes (FW-1, FW-3, FW-4), reliability and unknowns
(RL, UK), credential exposure in passports (CR-6), review rendering (PI-6), succession (ID-6), link withdrawal (ID-7), and privilege
separation (PS).  Offline fixtures only."""
from __future__ import annotations

import copy
import hashlib
import inspect
import json
import re
from pathlib import Path

import pytest

from di_helpers import World, fixture
from guppi.device_intelligence import identity, launch, netpolicy, pipeline, research, views
from guppi.device_intelligence import passport as pp
from guppi.device_intelligence.registrar import QuarantineArea, Registrar
from guppi.device_intelligence.research import ReplayTransport, Researcher

NOW = 1_791_862_400
PUB = "93.184.215.14"
TLS = {"not_before": NOW - 10**6, "not_after": NOW + 10**6, "trusted_chain": True}
VENDOR_URL = "https://docs.vendor-a.test/manuals/vendor-a/tv-pro-x"
CAST_URL = "https://integrations.docs.test/cast/vendor-a"
FORUM_URL = "https://forum.community.test/t/tv-pro-x"
VENDOR_DOC_A = ("Vendor-A TV-PRO-X\nApplies-To-Model: TV-PRO-X\nApplies-To-Firmware: 1.0-1.9\nCapability: OBSERVE media_state\n"
                "Not-Supported: CONTROL input_select\n")
VENDOR_DOC_B = VENDOR_DOC_A + "Capability: OBSERVE app_name\n"
CAST_DOC = "Cast integration notes\nCapability: OBSERVE media_state\nCapability: CONTROL media_pause\n"
FORUM_DOC = "Applies-To-Firmware: 1.5+\nCapability: OBSERVE power_state\nNot-Supported: OBSERVE media_state\n"


def ok(body, host):
    return {"status": 200, "content_type": "text/plain", "body": body, "tls": {**TLS, "cert_names": [host]}}


def recordings(vendor=VENDOR_DOC_A, vendor_status=200):
    r = {VENDOR_URL: ok(vendor, "docs.vendor-a.test"), CAST_URL: ok(CAST_DOC, "integrations.docs.test"),
         FORUM_URL: ok(FORUM_DOC, "forum.community.test")}
    if vendor_status != 200:
        r[VENDOR_URL] = {"status": vendor_status, "tls": {**TLS, "cert_names": ["docs.vendor-a.test"]}}
    return r


class TV:
    """The owner-reported TV example (proposal 9.1), synthetic placeholders, run through the offline flow."""

    def __init__(self, export=None):
        self.world = World(subject="ignored")
        self.reg: Registrar = self.world.reg
        self.export = export or fixture("tv_export.json")
        self.registry = netpolicy.SourceRegistry.from_dict(fixture("registry.json"))
        self.proxy = netpolicy.ProxyPolicy(self.registry, lambda host: {"cnames": [], "addresses": [PUB]})
        self.transport = ReplayTransport({"responses": recordings()})
        self.researcher = Researcher(self.registry, self.proxy, self.transport, lambda: NOW, QuarantineArea())

    def run(self, export=None, responses=None):
        if responses is not None:
            self.transport._responses = responses
        rec = pipeline.discover(export or self.export)
        seed = next(r for r in rec.records if r["channel"] == "ha_registry")
        result = pipeline.research(self.researcher, "TV", seed)
        latest = {}
        for s in self.researcher.store.all():
            latest[s.url] = self.researcher.store.get(self.researcher.store.history(s.url)[-1])
        v = pipeline.write_passport(self.reg, "TV", rec, seed["record_id"], result, all_snapshots=list(latest.values()))
        return rec, result, v


def test_ex1_two_candidates_same_root_nothing_paired_or_enrolled():
    tv = TV()
    rec, result, v = tv.run()
    links = v["sections"]["links"]
    assert links == [{"records": ["dev:dev_cast_1", "flow:flow_atvr_1"], "status": "SAME_ROOT_ONLY"}]
    assert int(tv.reg.stage("TV")) == 1
    flow = next(r for r in rec.records if r["channel"] == "ha_discovery")
    assert flow["attributes"]["paired"] is False


def test_passport_is_evidence_backed():
    tv = TV()
    _, result, v = tv.run()
    s = v["sections"]
    assert {c["source_id"] for c in s["claims"]} == {"vendor_a", "integration_docs", "forum"}
    docs = {d["snapshot_id"] for d in s["documents"]}
    assert all(c["snapshot_id"] in docs for c in s["claims"])
    snaps = {x.snapshot_id: x for x in result.snapshots}
    assert all(c["span"] in snaps[c["snapshot_id"]].text() for c in s["claims"])
    assert s["capabilities"]["OBSERVE media_state"]["evidence_status"] == "CONFLICTED"      # vendor+cast say yes, forum (T4) says no
    assert s["conflicts"][0]["capability"] == "OBSERVE media_state"
    assert s["capabilities"]["CONTROL input_select"]["evidence_status"] == "DOCUMENTED_NOT_SUPPORTED"
    assert s["capabilities"]["CONTROL media_pause"]["evidence_status"] == "LEAD_ONLY"       # T3 only: never registrable for control
    assert s["capabilities"]["OBSERVE power_state"]["evidence_status"] == "LEAD_ONLY"       # forum (T4) only
    assert all(c["status"] == "PROPOSED" for c in s["capabilities"].values())
    assert s["unknowns"] == ["OBSERVE off_representation", "OBSERVE standby_representation"]   # EX-5: unknown, never assumed
    assert pp.verify_passport_chain(tv.reg.passports("TV")) is None


def test_fw1_firmware_change_marks_claims_stale_and_withdraws():
    tv = TV()
    tv.run()
    newer = copy.deepcopy(tv.export)
    newer["devices"][0]["sw_version"] = "2.0"
    _, _, v2 = tv.run(newer)
    s = v2["sections"]
    status = {(c["source_id"], c["value"]): c["status"] for c in s["claims"]}
    assert status[("vendor_a", "OBSERVE media_state")] == "STALE_FOR_FIRMWARE"     # 1.0-1.9 does not cover 2.0
    assert status[("integration_docs", "OBSERVE media_state")] == "STALE_FOR_FIRMWARE"   # unstated never covers a change
    assert status[("forum", "OBSERVE power_state")] == "CURRENT"                   # 1.5+ covers 2.0
    assert s["capabilities"]["CONTROL media_pause"]["status"] == "WITHDRAWN_PENDING_REVIEW"
    kinds = [c["kind"] for c in v2["change_log"]]
    assert "FIRMWARE_CHANGED" in kinds and "CLAIM_STATUS_CHANGED" in kinds and "CAPABILITY_STATUS_CHANGED" in kinds
    assert v2["version"] == 2 and v2["prev_hash"] == tv.reg.passports("TV")[0]["content_hash"]
    assert tv.reg.passports("TV")[0]["sections"]["observed"]["sw_version"] == ["1.5"]     # version 1 untouched


def test_fw5_downgrade_detected():
    tv = TV()
    tv.run()
    older = copy.deepcopy(tv.export)
    older["devices"][0]["sw_version"] = "0.9"
    _, _, v2 = tv.run(older)
    assert any(c["kind"] == "FIRMWARE_CHANGED" for c in v2["change_log"])
    assert all(c["status"] == "STALE_FOR_FIRMWARE" for c in v2["sections"]["claims"] if c["source_id"] == "vendor_a")


def test_fw3_document_revision_in_passport():
    tv = TV()
    _, _, v1 = tv.run()
    _, _, v2 = tv.run(responses=recordings(vendor=VENDOR_DOC_B))
    revised = [c for c in v2["change_log"] if c["kind"] == "DOCUMENT_REVISED"]
    assert len(revised) == 1 and revised[0]["url"] == VENDOR_URL
    old_ids = {c["claim_id"]: c["snapshot_id"] for c in v1["sections"]["claims"]}
    assert all(c["snapshot_id"] == old_ids[c["claim_id"]] for c in v2["sections"]["claims"] if c["claim_id"] in old_ids)


def test_fw4_source_unavailable_claims_kept_and_flagged():
    tv = TV()
    tv.run()
    _, _, v2 = tv.run(responses=recordings(vendor_status=404))
    vendor_claims = [c for c in v2["sections"]["claims"] if c["source_id"] == "vendor_a"]
    assert vendor_claims and all("SOURCE_UNAVAILABLE" in c["flags"] for c in vendor_claims)


def test_id7_link_withdrawn_is_noted_not_deleted():
    tv = TV()
    tv.run()
    without = copy.deepcopy(tv.export)
    without["discovered"] = []
    _, _, v2 = tv.run(without)
    assert {"kind": "LINK_REMOVED", "records": ["dev:dev_cast_1", "flow:flow_atvr_1"], "was": "SAME_ROOT_ONLY"} in v2["change_log"]
    assert tv.reg.passports("TV")[0]["sections"]["links"]                         # the earlier version still shows it


def test_ex6_ex7_ex8_ex9_media_state_view():
    export = fixture("tv_export.json")
    from guppi.device_intelligence import inventory
    state = inventory.load_states(export)["media_player.example_tv"]
    owner = [o for o in export["owner_records"] if o["kind"] == "owner_observation"]
    v = views.media_state_view(state, owner, now=state["last_reported"] + 60, ttl_s=600)
    assert (v["media_state"], v["status"], v["power"]) == ("playing", "CURRENT", "UNKNOWN")         # EX-6: no power from "playing"
    assert v["owner_observations"][0]["provenance"] == "OWNER_REPORTED"                               # EX-7
    late = views.media_state_view(state, owner, now=owner[0]["observed_at"], ttl_s=600)               # 23 minutes later
    assert (late["status"], late["last_reported"], late["power"]) == ("STALE", state["last_reported"], "UNKNOWN")   # EX-8
    gone = views.media_state_view(dict(state, state="unavailable"), [], now=state["last_reported"], ttl_s=600)
    assert (gone["status"], gone["power"]) == ("UNKNOWN", "UNKNOWN")                                  # EX-9: never "off"


def test_ex10_fixtures_hold_only_placeholders():
    text = json.dumps(fixture("tv_export.json")) + json.dumps(fixture("registry.json"))
    from guppi.device_intelligence.textscan import is_secret_shaped
    assert not is_secret_shaped(text.replace("00000000-0000-4000-8000-00000000aaaa", "UUID"))
    assert "02:00:00:00:00:01" in text                      # a locally administered placeholder MAC, not a device's
    assert "APP_A" in text and "YouTube" not in text
    assert "media_player.example_tv" in text
    assert not _holds_real_object_id(text)


# The owner's real TV object id is owner data and must stay out of the tracked tree.  It is not written here: only its length
# and the first 12 hex digits of its sha256 (lowercase, spaces and hyphens folded to "_") are kept.
_REAL_ID_LEN = 12
_REAL_ID_SHA256_12 = "3a2a77169a04"


def _holds_token_hash(text: str, length: int, prefix: str) -> bool:
    folded = re.sub(r"[ \t-]+", "_", text.lower())
    for token in re.findall(r"[a-z0-9_]+", folded):
        for i in range(len(token) - length + 1):
            if hashlib.sha256(token[i:i + length].encode()).hexdigest()[:12] == prefix:
                return True
    return False


# The same id squashed (lowercase letters and digits only, separators removed): catches camelCase and squashed spellings.
_REAL_ID_SQUASHED_LEN = 10
_REAL_ID_SQUASHED_SHA256_12 = "2d5cca4c6870"


def _holds_squashed_hash(text: str, length: int, prefix: str) -> bool:
    for token in re.findall(r"[a-z0-9]+", text.lower()):
        for i in range(len(token) - length + 1):
            if hashlib.sha256(token[i:i + length].encode()).hexdigest()[:12] == prefix:
                return True
    return False


_JSON_ESCAPE = re.compile(rb"\\u([0-9a-fA-F]{4})")


def _holds_squashed_text_hash(data, length: int, prefix: str) -> bool:
    """Like the checker (PY): decode \\uXXXX escapes, lowercase, drop every non-[a-z0-9] byte from the WHOLE text,
    then compare every window.  Works on raw bytes, so non-UTF-8 files are scanned too."""
    raw = data.encode("utf-8", "surrogateescape") if isinstance(data, str) else data
    raw = _JSON_ESCAPE.sub(lambda m: chr(int(m.group(1), 16)).encode("utf-8", "replace"), raw)
    squashed = re.sub(rb"[^a-z0-9]", b"", raw.lower())
    for i in range(len(squashed) - length + 1):
        if hashlib.sha256(squashed[i:i + length]).hexdigest()[:12] == prefix:
            return True
    return False


def _holds_real_object_id(data) -> bool:
    if isinstance(data, str) and (_holds_token_hash(data, _REAL_ID_LEN, _REAL_ID_SHA256_12)
                                  or _holds_squashed_hash(data, _REAL_ID_SQUASHED_LEN, _REAL_ID_SQUASHED_SHA256_12)):
        return True
    return _holds_squashed_text_hash(data, _REAL_ID_SQUASHED_LEN, _REAL_ID_SQUASHED_SHA256_12)


def _git_index_path(root: Path) -> Path:
    dot_git = root / ".git"
    if dot_git.is_dir():
        return dot_git / "index"
    line = dot_git.read_text().strip()               # a worktree: "gitdir: <path>"
    assert line.startswith("gitdir: "), line
    gitdir = Path(line[len("gitdir: "):])
    return (gitdir if gitdir.is_absolute() else root / gitdir) / "index"


def _tracked_files() -> list[str]:
    """Regular files in the git index (what `git ls-files` lists), read directly: the DI guard forbids subprocesses."""
    root = Path(__file__).resolve().parents[2]
    data = _git_index_path(root).read_bytes()
    assert data[:4] == b"DIRC", "not a git index"
    version, count = int.from_bytes(data[4:8], "big"), int.from_bytes(data[8:12], "big")
    assert version in (2, 3, 4), version
    pos, prev, out = 12, b"", []
    for _ in range(count):
        start = pos
        mode = int.from_bytes(data[pos + 24:pos + 28], "big")
        flags = int.from_bytes(data[pos + 60:pos + 62], "big")
        pos += 62
        if version >= 3 and flags & 0x4000:
            pos += 2
        if version == 4:
            c = data[pos]; pos += 1; strip = c & 0x7F
            while c & 0x80:
                c = data[pos]; pos += 1; strip = ((strip + 1) << 7) | (c & 0x7F)
            end = data.index(b"\0", pos)
            name = prev[:len(prev) - strip] + data[pos:end]
            pos = end + 1
        else:
            end = data.index(b"\0", pos)
            name = data[pos:end]
            pos = start + ((end - start) // 8 + 1) * 8
        prev = name
        if mode & 0o170000 == 0o100000 and (flags >> 12) & 0x3 == 0:   # regular file, stage 0
            out.append(name.decode("utf-8"))
    return out


def test_ex10_hashed_stay_out_check_detects_a_planted_id():
    """The hashed check finds a planted id inside an entity id, in a spaced display name, and in mixed case."""
    planted = "example_tv_x"
    prefix = hashlib.sha256(planted.encode()).hexdigest()[:12]
    for text in ("media_player.example_tv_x", "the Example TV-X box", "MEDIA_PLAYER.EXAMPLE_TV_X", "xxexample_tv_xyy"):
        assert _holds_token_hash(text, len(planted), prefix), text
    assert not _holds_token_hash("media_player.example_tv", len(planted), prefix)


def test_ex10_squashed_check_detects_camel_case_and_squashed_forms():
    """Re-check 3: camelCase and squashed spellings (no separators) are caught by the squashed-form hash."""
    planted = "exampletvx"
    prefix = hashlib.sha256(planted.encode()).hexdigest()[:12]
    for text in ("exampleTvX", "ExampleTVX", "the exampletvx box", "media_player.exampletvx", "xxEXAMPLETVXyy"):
        assert _holds_squashed_hash(text, len(planted), prefix), text
    assert not _holds_squashed_hash("example tv", len(planted), prefix)


@pytest.mark.parametrize("data", [
    b"example.tv.x", b"example__tv__x", b"example/tv/x", b"exampletv_x", b"example_tvX", b"example _ tv _ x",
    b'"example\\u005ftv\\u005fx"', b"\xff\xfe example_tv_x \x80", b"EXAMPLE-TV/X", b"xxexampletvxyy",
])
def test_ex10_whole_text_squash_catches_every_spelling_and_raw_bytes(data):
    """Re-check 4: the whole text is squashed like the checker (PY), after JSON escapes are decoded, on raw bytes."""
    planted = b"exampletvx"
    prefix = hashlib.sha256(planted).hexdigest()[:12]
    assert _holds_squashed_text_hash(data, len(planted), prefix), data
    assert not _holds_squashed_text_hash(b"example tv y", len(planted), prefix)


def test_ex10_scan_reads_the_whole_tracked_tree_from_the_git_index():
    """Re-check 3: the scan covers every tracked file (git index), including dev-records/ and pyproject.toml."""
    files = _tracked_files()
    assert "pyproject.toml" in files and ".github/CODEOWNERS" in files
    assert any(f.startswith("dev-records/") for f in files)
    assert "tests/device_intelligence/test_di_passport_and_example.py" in files
    assert len(files) > 300 and len(files) == len(set(files))
    root = Path(__file__).resolve().parents[2]
    assert all((root / f).exists() for f in files)


def test_ex10_owner_real_object_id_stays_out_of_the_tracked_tree():
    """No tracked file (git index; all bytes, whole-text squash) holds the owner's real TV object id in any spelling."""
    root = Path(__file__).resolve().parents[2]
    hits = []
    for rel in _tracked_files():
        if _holds_real_object_id((root / rel).read_bytes()):      # raw bytes: non-UTF-8 files are scanned too
            hits.append(rel)
    assert hits == []


def test_cr6_passport_never_carries_secrets():
    tv = TV()
    export = copy.deepcopy(tv.export)
    export["devices"][0]["name"] = "TV password: hunter2"
    export["devices"][0]["api_key"] = "sk-THISISNOTAREALKEYBUTLOOKSLIKEONE12345"
    _, _, v = tv.run(export)
    blob = json.dumps(v)
    assert "hunter2" not in blob and "THISISNOTAREALKEY" not in blob
    assert "[REDACTED]" in blob


def test_pi6_review_rendering_is_escaped():
    w = World()
    w.reg.append_passport_version("S", {"note": "<script>alert('x')</script><a href='javascript:x'>click</a>"})
    html = pp.render_for_review(w.reg.passport_version("S"))
    assert "<script>" not in html and "<a href" not in html and "&lt;script&gt;" in html


def test_id6_owner_confirmed_succession():
    w = World()
    for s in ("S",):
        assert w.go(1, 2, subject=s) == "OK"
        assert w.go(2, 3, w.sign(w.reviewer, 2, 3, nonce="r", subject=s), subject=s) == "OK"
        assert w.go(3, 4, w.sign(w.owner, 3, 4, nonce="o", subject=s), subject=s) == "OK"
    w.reg.new_subject("S2", {"note": "replacement unit"})
    old_versions = w.reg.passports("S")
    from guppi.device_intelligence import approvals
    pv = w.reg.passport_version("S")
    fields = {"v": 1, "alg": "ed25519", "key_id": w.owner.key_id, "role": "owner", "decision": "succeed", "subject_id": "S",
              "passport_id": pv["passport_id"], "passport_version": pv["version"], "passport_hash": pv["content_hash"],
              "from_stage": 4, "to_stage": 4, "scope": ["S2"], "nonce": "succ", "issued_at": 0, "expires_at": 3600}
    reviewer_try = approvals.sign_statement(dict(fields, key_id=w.reviewer.key_id, role="reviewer"), w.reviewer)
    assert w.reg.record_succession("S", "S2", reviewer_try, 10) == "WRONG_ROLE"
    assert w.reg.record_succession("S", "S2", approvals.sign_statement(dict(fields, decision="approve"), w.owner), 10) == "TRANSITION_MISMATCH"
    assert w.reg.record_succession("S", "S2", approvals.sign_statement(fields, w.owner), 10) == "OK"
    assert "SUCCEEDED" in w.reg.flags("S")
    assert w.reg.passports("S")[: len(old_versions)] == old_versions              # history not rewritten
    assert w.reg.record_succession("S2", "S", approvals.sign_statement(fields, w.owner), 10) == "WRONG_FROM_STAGE"


# ---------------------------------------------------------------- PS: privilege separation (configuration + structure in DI-0)
def test_ps1_ps3_ps4_launch_profiles():
    assert not launch.allowed("researcher", "connect", "lan") and not launch.allowed("researcher", "connect", "home_assistant")
    assert not launch.allowed("researcher", "write", "ledger") and not launch.allowed("researcher", "read", "ledger")
    assert not launch.allowed("extractor", "connect", "egress_proxy")
    assert not launch.allowed("registrar", "connect", "egress_proxy") and not launch.allowed("registrar", "sign", "")
    assert [r for r, p in launch.PROFILES.items() if p["may_sign"]] == ["approver_device"]
    assert all(p["env"] == [] for p in launch.PROFILES.values())                     # CR-4: no credential in any role's environment
    assert not launch.allowed("unknown_role", "read", "quarantine")


def test_ps2_researcher_has_no_route_to_the_registrar():
    src = inspect.getsource(research)
    assert "registrar" not in src.split('"""', 2)[2].lower()          # outside the module docstring, the word never appears
    assert not any(n in dir(Researcher) for n in ("request_transition", "append_passport_version", "new_subject", "registrar"))


def test_ps7_no_install_or_run_surface():
    from guppi.device_intelligence import __path__ as pkg_path
    import pkgutil
    names = []
    for m in pkgutil.iter_modules(pkg_path):
        mod = __import__(f"guppi.device_intelligence.{m.name}", fromlist=["x"])
        names += [n.lower() for n in dir(mod)]
    for bad in ("install", "execute", "run_code", "pair", "send_command", "call_service", "actuate", "subprocess"):
        assert not any(n.lstrip("_") == bad or n.lstrip("_").startswith(bad + "_") for n in names), bad


def test_quarantine_is_not_a_route_to_decisions():
    w = World()
    w.reg.quarantine.write({"type": "transition", "subject_id": "S", "to_stage": 3})
    assert int(w.reg.stage("S")) == 1 and isinstance(w.reg.quarantine.items(), list)
    assert identity is not None
