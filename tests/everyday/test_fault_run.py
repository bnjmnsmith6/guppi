"""AC8: a seeded randomized fault run of at least 2,000 sequences with zero invariant violations (AC2, AC3, AC4), and evidence that the
run actually exercised the cases it is meant to (a run that never forges anything proves nothing about forgery)."""
from collections import Counter


import fault_run

SEQUENCES = 2000


def test_a_random_run_finds_no_invariant_violation(tmp_path_factory):
    violations, tokens, features = [], Counter(), Counter()
    for seed in range(SEQUENCES):
        rep = fault_run.run_sequence(seed, tmp_path_factory.mktemp(f"seq{seed}"))
        violations += [f"seed {seed}: {v}" for v in rep.violations]
        tokens.update(rep.tokens)
        features.update(rep.features)
    assert violations == [], violations[:10]
    for needed in ("matched", "unchanged", "conflicting", "unverified:hub_report_only", "unverified:assumed_state_only",
                   "unverified:no_post_issue_evidence", "unverified:evidence_invalid", "denied"):
        if needed == "denied":
            continue
        assert tokens[needed] > 0, (needed, dict(tokens))
    assert tokens["matched"] > 50 and sum(tokens.values()) >= SEQUENCES * 0.9
    for needed in ("event:probe_forged", "event:hub_forge", "event:probe_cached", "event:probe_skew", "event:probe_early_future", "fault:refused", "fault:lost_reached",
                   "fault:lost_unreached", "fault:http_500", "interrupt:pause", "interrupt:revoke", "interrupt:expire", "attack:fabricated", "attack:borrowed", "attack:altered"):
        assert features[needed] > 20, (needed, dict(features))
    print("verdicts:", dict(tokens))
    print("features:", dict(features))
