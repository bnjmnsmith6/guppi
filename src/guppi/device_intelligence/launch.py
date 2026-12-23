"""Launch profiles for the Device Intelligence roles (proposal section 7).

In DI-0 these are **configuration, asserted by tests**: no process is launched and no sandbox is applied, so real isolation is not
demonstrated (test plan section 6).  Before any live use the same profiles must be enforced and tested on the real host.
"""
from __future__ import annotations

PROFILES: dict[str, dict] = {
    "discovery_reader": {"network": "r0_gateway_only", "reads": ["owner_export"], "writes": ["quarantine"], "env": [],
                         "holds": [], "may_sign": False},
    "researcher": {"network": "egress_proxy_only", "reads": ["source_registry"], "writes": ["quarantine"], "env": [],
                   "holds": [], "may_sign": False},
    "extractor": {"network": "none", "reads": ["quarantine"], "writes": ["quarantine"], "env": [], "holds": [], "may_sign": False},
    "registrar": {"network": "none", "reads": ["quarantine", "key_registry_public"], "writes": ["ledger", "passports"], "env": [],
                  "holds": ["public_keys"], "may_sign": False},
    "egress_proxy": {"network": "approved_hosts_only", "reads": ["source_registry"], "writes": [], "env": [], "holds": [],
                     "may_sign": False},
    "approver_device": {"network": "none", "reads": [], "writes": [], "env": [], "holds": ["approver_private_key"], "may_sign": True},
}

LAN_TARGETS = ("lan", "home_assistant", "device")


def allowed(role: str, action: str, target: str) -> bool:
    if not (type(role) is str and type(action) is str and type(target) is str):   # a str subclass may override __eq__
        return False                                      # a non-string target could compare equal to every allowed name
    p = PROFILES.get(role)
    if p is None:
        return False
    if action == "connect":
        net = p["network"]
        if target in LAN_TARGETS:
            return False
        return (net == "egress_proxy_only" and target == "egress_proxy") or (net == "r0_gateway_only" and target == "r0_gateway") or \
            (net == "approved_hosts_only" and target == "approved_host")
    if action == "read":
        return target in p["reads"]
    if action == "write":
        return target in p["writes"]
    if action == "sign":
        return p["may_sign"]
    return False
