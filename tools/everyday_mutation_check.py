"""Mutation check for Everyday 0.1 (AC9): break the new code on purpose, one defect at a time, and confirm the Everyday suite notices.

Same method as tools/mutation_check.py (which is untouched: F8): every mutant runs in its own temporary copy of the working tree, `.git`
is not copied (the two git-history tests skip there, so a mutant must be killed by a behavioural test), and the checkout is never modified.

    python3 tools/everyday_mutation_check.py                  # all mutants, in parallel
    python3 tools/everyday_mutation_check.py --only E01 E17   # mutants whose name contains any of these substrings
    python3 tools/everyday_mutation_check.py --list
    python3 tools/everyday_mutation_check.py --fault-run-only --only E01 E02   # judge those mutants by the randomized run alone

Exit status: 0 only if the unmutated baseline passes, every pattern applies exactly once, every mutant is killed, and every mutant listed
in EQUIVALENT survives.  AC9: at least 95% killed, each survivor justified or tested.
"""
from __future__ import annotations

import argparse
import os
import re
import shutil
import subprocess
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
E = "src/guppi/everyday/"
S = "src/guppi/sources/"

MUTANTS: list[tuple[str, str, str, str]] = [
    # -- outcome evidence: what may count (5.2, 5.3)
    ("E01 verify: a hub report is accepted as independent outcome evidence", E + "verify.py",
     " and self._evidence.qualifies(b.resource_id, o.source_id)]", "]"),
    ("E02 verify: the skew margin is ignored", E + "verify.py",
     "o.earliest_us > req.t_issue_us + self._params.eps_s * 1_000_000", "o.earliest_us > req.t_issue_us"),
    ("E03 verify: event time after the issue is not required (a cached state counts)", E + "verify.py",
     "and o.earliest_us is not None\n                and o.earliest_us > req.t_issue_us + self._params.eps_s * 1_000_000)", "and o.earliest_us is not None)"),
    ("E04 verify: arrival after the issue (sequence) is not required", E + "verify.py", "o.raw_seq > req.n", "True"),
    ("E05 verify: a dispute is not reported as a conflict", E + "verify.py", "if proj.status is Status.DISPUTED and post:", "if False:"),
    ("E06 verify: a state already held is claimed as the command's effect", E + "verify.py",
     "effect_attributable=req.baseline != want", "effect_attributable=True"),
    ("E07 verify: an unchanged device is reported as some other state", E + "verify.py",
     "if req.baseline is not None and latest.value == req.baseline:", "if False:"),
    ("E08 verify: an estimate-only report is called a hub report", E + "verify.py",
     'if all(o.basis == "estimated" for o in post):', 'if all(o.basis != "estimated" for o in post):'),
    ("E09 verify: invalid evidence is not surfaced", E + "verify.py", "if proj.status is Status.INVALID:", "if False:"),
    ("E10 verify: stale evidence is not surfaced", E + "verify.py", "if proj.status is Status.STALE:", "if False:"),
    ("E11 verify: a blocked source is not surfaced", E + "verify.py",
     "if Reason.QUARANTINED_PAYLOADS_FROM_MAPPED_SOURCE in proj.reasons:", "if False:"),
    ("E12 evidence policy: an undeclared source is trusted as a probe", E + "evidence_policy.py",
     "return self._classes.get((resource_id, source_id), ProvenanceClass.HUB_REPORTED)",
     "return self._classes.get((resource_id, source_id), ProvenanceClass.PROBE_MEASURED)"),
    # -- one request, one authorization, one call (4.4)
    ("E13 state: an authorization nonce is not consumed at the write-ahead record", E + "state.py", 'f.consumed.add(body["nonce"])', "pass"),
    ("E14 engine: the authorization window is not enforced", E + "engine.py", "elif to_us(now) > expires_us:", "elif False:"),
    ("E15 engine: a household pause is not honored at issue", E + "engine.py", "if self._f.paused:\n            lapse = \"paused\"", "if False:\n            lapse = \"paused\""),
    ("E16 engine: authority is not re-checked at issue", E + "engine.py", "elif not self._policy.decide(who, Capability(r.capability)).allow:", "elif False:"),
    ("E17 engine: an automatic retry after a failed call", E + "engine.py",
     'self._append("issue_failed", request_id, {"error": str(exc)})',
     'self._actuator.execute(TypedAction(capability, r.param))\n            self._append("issue_failed", request_id, {"error": str(exc)})'),
    ("E18 engine: a duplicate submission creates a second request", E + "engine.py", "if (who.id, key) in self._f.by_key:", "if False:"),
    ("E19 engine: an untrusted channel can make a request", E + "engine.py",
     'if channel is not Channel.PRINCIPAL_DIRECT:\n            return self._refuse("not_a_principal_channel", who, channel, str(action))',
     'if False:\n            return self._refuse("not_a_principal_channel", who, channel, str(action))'),
    ("E20 engine: an authorization is not bound to the exact action", E + "engine.py",
     "if (authorization is not None and authorization.action_hash != r.action_hash) or \\\n                (confirmed_action_hash is not None and confirmed_action_hash != r.action_hash):",
     "if False:"),
    ("E21 engine: a restart does not lapse pending authority", E + "engine.py",
     "            if r.state in (State.REQUESTED, State.AUTHORIZED):\n                self._append(\"lapsed\", rid, {\"reason\": \"restart\"})",
     "            if False:\n                self._append(\"lapsed\", rid, {\"reason\": \"restart\"})"),
    ("E22 engine: a crash after the write-ahead record is not recovered as unknown", E + "engine.py", "elif r.state is State.ISSUE_STARTED:", "elif False:"),
    ("E23 engine: the evidence-gap note repeats on every evaluation", E + "engine.py",
     "if (b.resource_id, b.property, episode) not in self._f.gaps:", "if True:"),
    # -- who may do what (3.5)
    ("E24 policy: a recognized voice satisfies a consequential rule", E + "policy.py",
     "if principal.strength < AuthStrength.SIMULATED_STRONG:", "if principal.strength < AuthStrength.NONE:"),
    ("E25 policy: a grant is not required", E + "policy.py", "if (principal.id, capability) not in self._grants:", "if False:"),
    # -- the lock (3.4)
    ("E26 registry: a command on the lock can be registered", E + "registry.py",
     "if spec.role is Role.LOCK_STATE and spec.kind is not Kind.READ:", "if False:"),
    ("E27 registry: the deny list is empty", E + "registry.py",
     'NEVER_REGISTERED = frozenset({"lock.unlock", "lock.open", "lock.lock"})', "NEVER_REGISTERED = frozenset()"),
    ("E28 interpreter: a spoken unlock is understood", E + "interpreter.py",
     '_LOCK_READ = re.compile(r"(?:is the front door', '_LOCK_READ = re.compile(r"(?:unlock the front door|is the front door'),
    ("E29 translator: the table gains an unlock row", S + "ha_sim_commands.py",
     '    (Capability.LAMP_POWER_SET, "on"): ("light", "turn_on"),',
     '    (Capability.LAMP_POWER_SET, "on"): ("light", "turn_on"),\n    (Capability.LOCK_STATE_READ, None): ("lock", "unlock"),'),
    ("E30 translator: the closed-table check is removed", S + "ha_sim_commands.py",
     "if (call.domain, call.service) not in ALLOWED_SERVICES or not isinstance(call.entity_id, str) \\\n                or call.entity_id not in (self.tv_entity, self.lamp_entity):",
     "if False:"),
    # -- the lookup seam (6)
    ("E31 lookup: free text is accepted as a subject", E + "lookup.py",
     "if not isinstance(self.subject, League) or self.subject not in CATALOG[self.topic]:", "if False:"),
    ("E32 lookup: an unapproved provider is called", E + "lookup.py",
     "if self.provider.provider_id not in self._approved or isinstance(self.provider, NullProvider):", "if isinstance(self.provider, NullProvider):"),
    ("E33 lookup: an outbound query accepts any field values", E + "lookup.py",
     "        if not (isinstance(self.topic, Topic) and isinstance(self.subject, League) and type(self.date_from) is date and type(self.date_to) is date):",
     "        if False:"),
    # -- the log
    ("E34 log: a broken hash chain is accepted on open", E + "log.py", "        if bad is not None:\n            self._conn.close()", "        if False:\n            self._conn.close()"),
    # -- the AC3 bypass found in review: the recorded authorization is the only source of truth, and the fold refuses illegal transitions
    ("E35 engine: a request need not hold its own recorded authorization to issue", E + "engine.py",
     "if r.state is not State.AUTHORIZED or recorded is None:", "if False:"),
    ("E36 engine: a presented authorization is not compared with the recorded one", E + "engine.py",
     "if authorization is not None and not self._repeats(authorization, r.request_id, recorded):", "if False:"),
    ("E37 engine: a presented authorization may belong to another request", E + "engine.py",
     "return (presented.request_id == request_id and presented.nonce == recorded[\"nonce\"]", "return (presented.nonce == recorded[\"nonce\"]"),
    ("E38 engine: a presented authorization may carry a different expiry", E + "engine.py",
     "and to_us(presented.expires_at) == recorded[\"expires_us\"]", ""),
    ("E39 state: issue_started may follow requested", E + "state.py",
     '"issue_started": {State.AUTHORIZED},', '"issue_started": {State.AUTHORIZED, State.REQUESTED},'),
    ("E40 state: issue_started need not carry the nonce that was granted", E + "state.py",
     'if auth is None or body["nonce"] != auth["nonce"] or auth["action_hash"] != r.action_hash:', "if auth is None:"),
    ("E41 state: issue_started after the recorded window is accepted", E + "state.py",
     'if body["t_issue_us"] > auth["expires_us"]:', "if False:"),
    ("E42 engine: a record is written before it is checked", E + "engine.py",
     "st.check(self._f, kind, request_id, body)                       # an impossible record is refused before it is written", "pass"),
]

# a mutant claimed to be equivalent that a test kills means the claim is wrong
EQUIVALENT: dict[str, str] = {
    "E39": "two independent guards stand in front of the write-ahead record: the predecessor table (a request must be AUTHORIZED) and the "
           "check that the request holds its own recorded authorization; a REQUESTED request has none, so removing REQUESTED from the "
           "first leaves the second refusing the same record (kept as belt and braces; E35 and E40 kill the second guard)",
}

PYTEST = [sys.executable, "-m", "pytest", "-q", "-x", "-p", "no:cacheprovider", "-rfE"]


def _copy(dest: Path) -> None:
    shutil.copytree(ROOT, dest, ignore=shutil.ignore_patterns(".git", "__pycache__", ".pytest_cache", "*.db"))


def _run(name: str, rel: str, old: str, new: str, scratch: Path, suite: list[str]) -> tuple[str, str, str]:
    work = scratch / name.split()[0]
    _copy(work)
    try:
        path = work / rel
        text = path.read_text()
        if text.count(old) != 1:
            return name, "PATTERN", f"expected text found {text.count(old)} times in {rel}: the catalogue is stale"
        path.write_text(text.replace(old, new))
        r = subprocess.run(PYTEST + suite, cwd=work, capture_output=True, text=True, timeout=1800)
        failed = re.findall(r"^(?:FAILED|ERROR) (\S+)", r.stdout, re.M)
        if r.returncode == 0:
            return name, "SURVIVED", r.stdout.strip().splitlines()[-1]
        return name, "KILLED", failed[0] if failed else ((r.stdout.strip() or r.stderr.strip() or "no output").splitlines() or ["no output"])[-1]
    finally:
        shutil.rmtree(work, ignore_errors=True)


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--only", nargs="*", default=[])
    ap.add_argument("--jobs", type=int, default=os.cpu_count() or 1)
    ap.add_argument("--list", action="store_true")
    ap.add_argument("--fault-run-only", action="store_true", help="judge the chosen mutants by the randomized fault run alone")
    args = ap.parse_args()
    chosen = [m for m in MUTANTS if not args.only or any(s in m[0] for s in args.only)]
    if args.list:
        for name, rel, _, _ in chosen:
            print(f"{name}  [{rel}]")
        return 0
    suite = ["tests/everyday/test_fault_run.py"] if args.fault_run_only else ["tests/everyday"]
    scratch = Path(tempfile.mkdtemp(prefix="guppi-everyday-mutants-"))
    try:
        base = scratch / "baseline"
        _copy(base)
        r = subprocess.run(PYTEST + suite, cwd=base, capture_output=True, text=True, timeout=1800)
        print("baseline:", r.stdout.strip().splitlines()[-1], flush=True)
        if r.returncode != 0:
            print(r.stdout[-3000:])
            return 2
        shutil.rmtree(base, ignore_errors=True)
        with ThreadPoolExecutor(max_workers=max(1, args.jobs)) as pool:
            futures = [pool.submit(_run, *m, scratch, suite) for m in chosen]
            results = []
            for f in futures:
                results.append(f.result())
                name, status, detail = results[-1]
                print(f"{status:8} {name}\n         {detail}", flush=True)
    finally:
        shutil.rmtree(scratch, ignore_errors=True)
    expected = lambda n, s: s == ("SURVIVED" if n.split()[0] in EQUIVALENT else "KILLED")      # noqa: E731
    killed = sum(s == "KILLED" for _, s, _ in results)
    equivalent = [n for n, s, _ in results if n.split()[0] in EQUIVALENT and s == "SURVIVED"]
    bad = [(n, s) for n, s, _ in results if not expected(n, s)]
    print(f"\n{len(results)} mutants: {killed} killed, {len(equivalent)} equivalent (survived as expected), {len(bad)} unexpected")
    for n in equivalent:
        print(f"  EQUIVALENT: {n} - {EQUIVALENT[n.split()[0]]}")
    for n, s in bad:
        print(f"  {s}: {n}")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
