"""Run one scripted household scenario and print the tail hashes of the execution log and the evidence ledger.  Used by F6, which runs
it under three different PYTHONHASHSEED values and requires identical output."""
import sys
import tempfile
from pathlib import Path

from guppi.everyday.contract import Capability, TypedAction
from rig import ANN, Rig
from sim_ha import kernel_world as kw


class _Tmp:
    pass


def main() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        rig = Rig(Path(tmp), ids=kw.CANONICAL, lamp=("push", True), tv=("opt", True))
        rig.baseline("lamp", False)
        rig.baseline("tv", "on")
        rig.to(0)
        lamp = rig.run(ANN, TypedAction(Capability.LAMP_POWER_SET, "on"), "k1")
        rig.sim.probe_reports_truth("probe-lamp", rig.t(3))
        tv = rig.run(ANN, TypedAction(Capability.TV_POWER_SET, "off"), "k2")
        rig.sim.forge_hub(rig.ids.tv_entity, rig.t(4), "on")
        rig.sim.run_until(rig.t(20))
        rig.engine.evaluate_due()
        print(rig.engine.view(lamp.request_id).token, rig.engine.view(tv.request_id).token)
        print(rig.log.records()[-1].row_hash)
        print(rig.kernel.diagnostics())
        print(sorted(rig.engine.folded.dump()["requests"]))
        rig.close()


if __name__ == "__main__":
    sys.exit(main())
