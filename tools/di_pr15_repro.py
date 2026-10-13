"""Reproduces the four findings of the owner-requested review of PR #15 against any revision (run from the repository root).

Output on 0afb691 (before the fixes) is recorded in docs/integration/DI-0-RESULTS.md."""
import sys, time, json
sys.path[:0] = ["src", "tests/device_intelligence"]
from guppi.device_intelligence import identity, netpolicy, extract
from guppi.device_intelligence import passport as pp
from guppi.device_intelligence.registrar import QuarantineArea
from guppi.device_intelligence.research import ReplayTransport, Researcher
from guppi.device_intelligence.snapshots import Snapshot
# P1
for n in (1000, 3000):
    t=time.monotonic(); r=identity.reconcile([{"record_id":f"r{i}","channel":"mdns","keys":{"mac":"02:00:00:00:00:01"}} for i in range(n)])
    print(f"P1 n={n}: pairs={len(r.pairs)} seconds={time.monotonic()-t:.1f}  (10,000 records -> 49,995,000 pairs)")
# P2
NOW=1_800_000_000; TLS={"not_before":0,"not_after":NOW*2,"trusted_chain":True,"cert_names":["docs.vendor-a.test"]}
src=dict(json.load(open("tests/device_intelligence/fixtures/registry.json"))["sources"][0], max_pages=3, max_depth=1, max_bytes=1_000_000)
reg=netpolicy.SourceRegistry.from_dict({"sources":[src]}); proxy=netpolicy.ProxyPolicy(reg, lambda h:{"cnames":[],"addresses":["93.184.215.14"]})
farm="\n".join(f"https://docs.vendor-a.test/manuals/missing-{i}" for i in range(5000))
tr=ReplayTransport({"responses":{"https://docs.vendor-a.test/manuals/vendor-a/tv-pro-x":{"status":200,"content_type":"text/plain","body":farm,"tls":TLS}}})
r=Researcher(reg,proxy,tr,lambda:NOW,QuarantineArea()).research("S",{"manufacturer":"vendor-a","model":"tv-pro-x"})
print(f"P2 max_pages=3: requests attempted={len(tr.requests)} events={len(r.events)}")
# P3
body=b"Capability: OBSERVE power_state\n"
a=Snapshot.create(url="https://docs.vendor-a.test/m",source_id="vendor_a",tier="T1",body=body,content_type="text/plain",retrieved_at=1,policy_version="t")
b=Snapshot.create(url="https://forum.community.test/t",source_id="forum",tier="T4",body=body,content_type="text/plain",retrieved_at=2,policy_version="t")
s=pp.compose([],identity.reconcile([]),extract.parse_document(a)[0]+extract.parse_document(b)[0],snapshots=[a,b])
print("P3 documents in passport:", [(d["source_id"],d["tier"]) for d in s["documents"]], "same snapshot_id:", a.snapshot_id==b.snapshot_id)
# P4
tr=ReplayTransport({"responses":{"https://docs.vendor-a.test/manuals/vendor-a/tv-pro-x":{"status":200,"content_type":"text/plain","body":"https://docs.vendor-a.test/manuals/next?uid=abc","tls":TLS},
   "https://docs.vendor-a.test/manuals/next?uid=abc":{"status":200,"content_type":"text/plain","body":"x","tls":TLS}}})
Researcher(reg,proxy,tr,lambda:NOW,QuarantineArea()).research("S",{"manufacturer":"vendor-a","model":"tv-pro-x"})
print("P4 requests:", [u for _,u in tr.requests])
