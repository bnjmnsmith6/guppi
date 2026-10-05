#!/usr/bin/env python3
"""Read the B-F2-3 standard base world's ledger, once, into standard_world_ledger.json (an input of generator.py).

It builds the standard world with ``bf23_support.build_standard_world`` (allowed to the blind author) and reads it ONLY
through the kernel's public interface: ``events("raw")`` (the payload bytes, decoded here with the public CW-3 parser and
the RM-1 JSON format), ``events("mapping_proposed")`` / ``events("mapping_approved")``, and the evaluation context's
plans, declarations and case files (data the harness hands to every evaluation).  It never touches the harness's
simulator objects (``world.notes['installations']``) or anything under ``guppi.corroboration`` except nothing at all.

Run from the repository root:  python3 <OUT>/extract_standard.py <OUT>/standard_world_ledger.json
"""
from __future__ import annotations

import base64
import hashlib
import json
import sys

sys.path[:0] = ["src", "tests"]

import bf23_support as B                                         # noqa: E402
from guppi.kernel.contract import to_us                           # noqa: E402
from guppi.sources.compressor_monitor import parse_frame          # noqa: E402


def main(path: str) -> None:
    world = B.build_standard_world()
    k = world.kernel
    raws, sha_to_seq = [], {}
    for e in k.events("raw"):
        body = e["body"]
        sha = hashlib.sha256(body).hexdigest()
        sha_to_seq[sha] = e["seq"]
        rec = {"seq": e["seq"], "source": e["source_id"], "received_us": to_us(e["at"]), "sha256": sha}
        if e["source_id"] == "cw3-collector":
            f = parse_frame(body)
            h = f.header
            rec["frame"] = {"ftype": f.ftype, "ID": h["ID"], "SQ": int(h["SQ"]), "FV": int(h["FV"]),
                            "TB": int(h["TB"], 16) if "TB" in h else None, "CY": int(h["CY"]) if "CY" in h else None,
                            "NP": int(h["NP"]) if "NP" in h else None, "RR": int(h["RR"]) if "RR" in h else None,
                            "samples": [[a, {kk: int(v) for kk, v in s.items()}] for a, s in f.samples]}
        else:
            rec["reading"] = json.loads(body)
        raws.append(rec)
    nonvalid = []
    for e in k.events("derivation"):
        for ent in e["body"]["entries"]:
            if ent["interpretation"][4] != "interpreted":
                nonvalid.append({"raw_seq": ent["raw_seq"], "quarantined": ent["interpretation"][5]})
            for o in ent["observations"]:
                if o[16] != "valid":
                    nonvalid.append({"raw_seq": o[0], "property": o[5], "reasons": json.loads(o[17])})
    proposals = [{"seq": e["seq"], "source": e["source_id"], "schema": e["body"]["mapping"]["schema_version"],
                  "revision": e["body"]["mapping"]["revision"], "adapter_ref": e["body"]["mapping"]["adapter_ref"],
                  "actor": e["body"]["actor"], "adapter_sha256": e["body"]["adapter_sha256"],
                  "targets": [[t["resource_id"], t["property"]] for t in e["body"]["mapping"]["targets"]]}
                 for e in k.events("mapping_proposed")]
    approvals = [{"seq": e["seq"], "mapping_id": e["body"]["mapping_id"], "actor": e["body"]["actor"],
                  "case_payload_sha256": [c["payload_sha256"] for c in e["body"]["cases"]]} for e in k.events("mapping_approved")]
    ctx = world.context
    cases = []
    for sha, c in sorted(ctx.cases.items()):
        payloads = []
        for p in c["payloads"]:
            psha = hashlib.sha256(base64.b64decode(p["b64"])).hexdigest()
            payloads.append({"source": p["source"], "received_at": p["received_at"], "sha256": psha, "raw_seq": sha_to_seq.get(psha)})
        cases.append({"sha256": sha, **{kk: v for kk, v in c.items() if kk != "payloads"}, "payloads": payloads})
    out = {"_about": "The B-F2-3 standard world's ledger as read through EvidenceKernel.events() and the evaluation context, "
                     "for the blind withheld-case generator. Payload bodies are decoded, not copied.",
           "last_seq": k.last_seq, "raws": raws, "nonvalid": nonvalid, "proposals": proposals, "approvals": approvals,
           "plans": [{"digest": d, "seq": s, "plan": p} for d, (p, s) in sorted(ctx.plans.items())],
           "declarations": [{"digest": d, "seq": s, "declaration": dd} for d, (dd, s) in sorted(ctx.declarations.items())],
           "cases": cases}
    with open(path, "w") as fh:
        json.dump(out, fh, sort_keys=True, separators=(",", ":"))
        fh.write("\n")
    print(f"wrote {path}: {len(raws)} raws, {len(cases)} case files, last_seq {k.last_seq}")


if __name__ == "__main__":
    main(sys.argv[1])
