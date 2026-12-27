"""What GUPPI says to the person (design 5.3, AC12): `matched` is the only result that reports success.  Everything else is said in
plain words that do not claim the thing happened."""
from __future__ import annotations

from .contract import Capability, TypedAction

_THING = {
    Capability.TV_POWER_SET: "the TV",
    Capability.TV_INPUT_SELECT: "the TV input",
    Capability.LAMP_POWER_SET: "the lamp",
}

_UNVERIFIED = {
    "evidence_invalid": "I sent the command, but {thing} is reporting something I cannot read, so I do not know what happened.",
    "evidence_stale": "I sent the command, but my last report from {thing} is too old to say anything about it.",
    "source_blocked": "I sent the command, but I cannot trust what {thing} is reporting right now, so I do not know what happened.",
    "assumed_state_only": "I sent the command, but the only thing reporting back is an assumed state for {thing}, which proves nothing.",
    "hub_report_only": "I sent the command and the hub says it went through, but nothing independent has confirmed it for {thing}.",
    "no_post_issue_evidence": "I sent the command but have not seen {thing} change yet.",
}
_OBSERVED = {
    "unchanged": "I sent the command, but {thing} did not change.",
    "other_state": "I sent the command, but {thing} is not in the state I asked for.",
    "conflicting": "I sent the command, but my sources disagree about {thing}, so I cannot say what happened.",
}
_REFUSALS = {
    "capability_not_registered": "I cannot do that. It is not something I am able to do.",
    "unsupported_request": "I did not understand that as something I can do.",
    "unsupported_capability": "That device cannot do that.",
    "not_a_principal_channel": "I only act on requests made to me directly.",
    "paused": "I am paused, so I will not act right now.",
    "not_a_command": "That is not a command.",
    "no_authorization": "I have no authorization for that, so I did nothing.",
    "nonce_consumed": "That authorization was already used, so I did nothing.",
    "action_mismatch": "That approval was for a different action, so I did nothing.",
    "lookup_not_allowed": "I cannot look that up for you.",
    "invalid_parameter": "That is not a setting I can use, so I did nothing.",
    "authorization_mismatch": "That approval is not the one I recorded for this request, so I did nothing.",
    "insufficient_strength": "You are not verified strongly enough to continue that request, so I did nothing.",
}
_LAPSED = {
    "window_expired": "The approval ran out before I could act, so I did nothing. Ask again to start over.",
    "paused": "I was paused before I could act, so I did nothing.",
    "restart": "I restarted before I could act, so I did nothing. Ask again to start over.",
    "grant_revoked": "The permission was withdrawn before I could act, so I did nothing.",
}


def say(action: TypedAction, token: str, *, effect_attributable: bool = True) -> str:
    thing = _THING.get(action.capability, "that")
    if isinstance(token, str):
        token = str.__str__(token)          # judged by its text: a subclass may override __eq__, startswith, endswith or split
    if token == "matched":
        return (f"Done. I saw {thing} change." if effect_attributable
                else f"{thing[0].upper()}{thing[1:]} was already in that state, and I confirmed it still is.")
    if token == "denied":
        return "I am not allowed to do that for you, so I did nothing."
    if token.startswith("unverified:"):
        return _UNVERIFIED[token.split(":", 1)[1]].format(thing=thing)
    if token.startswith("Refusal(") and token.endswith(")"):
        return _REFUSALS[token[8:-1]]
    if token.startswith("LAPSED(") and token.endswith(")"):
        return _LAPSED[token[7:-1]]
    return _OBSERVED[token].format(thing=thing)


def all_tokens() -> list[str]:
    from .contract import LAPSE_REASONS, REFUSAL_REASONS, UNVERIFIED_REASONS, VERDICTS
    return (list(VERDICTS) + [f"unverified:{r}" for r in UNVERIFIED_REASONS] + [f"Refusal({r})" for r in REFUSAL_REASONS]
            + [f"LAPSED({r})" for r in LAPSE_REASONS] + ["denied"])
