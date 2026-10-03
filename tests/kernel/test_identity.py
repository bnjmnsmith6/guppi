"""Decision 4: an adapter version's identity is the text of the code that actually runs.

The identity (``adapter_identity``) records, for every class in the adapter's hierarchy, the sha256 of the source text of the
module that defined it.  These tests pin how that text is found and checked (``interpret._defining_source``):

* the module is the one the class-body functions were compiled in, whatever else the class holds;
* the text is compiled (never executed) and every function of every class in the hierarchy - properties and decorated
  functions included - and every function of the module they call must equal the loaded code; otherwise the instance has no
  identity, so it is never run, proposed or archived;
* a class is identified once, at install, by the text its code was compiled from; later edits of the file change nothing;
* a genuine older version restored beside the current one is identified exactly as it was when it was current.

Not checked, and documented: values (module and class constants, default arguments) edited between import and identification.
"""
from __future__ import annotations

import hashlib
import importlib.util
import sys
from typing import NamedTuple

import pytest

from guppi.kernel import SourceMapping
from guppi.kernel.contract import canon_json
from guppi.kernel.interpret import adapter_identity, module_sha256
from synthetic import zone_line, zone_sensor_cases, zone_sensor_mapping
from test_authorization import CODE_V1, mapping_pin


def load(path, name, text=None, *, register=False):
    if text is not None:
        path.write_text(text)
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    if register:
        sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


@pytest.fixture
def registered():
    names: list[str] = []
    yield names
    for name in names:
        sys.modules.pop(name, None)


def test_an_adapter_is_identified_once_by_the_text_its_code_was_compiled_from(world, tmp_path):
    """Identification (at install) reads the module's text and checks it against the loaded code.  An edit of the file after
    that changes nothing: the code that runs is still the approved code, and its identity stays the text it came from."""
    k, ids, path = world.kernel, world.ids, tmp_path / "drifting.py"
    adapter = load(path, "guppi_test_drifting", CODE_V1).CodeVersionedAdapter(zones={"upstairs": ids.zone}, property=ids.temperature)
    k.install_adapter("drifting", adapter)
    path.write_text(CODE_V1.replace("ZoneSensorAdapter.parse(self, payload)", "ZoneSensorAdapter.parse(self, payload.upper())"))
    k.register_source("s5", "a zone sensor", actor="operator")
    mapping_id = k.propose_mapping(SourceMapping("s5", "1", "drifting", zone_sensor_mapping(ids).targets), actor="operator")
    k.approve_mapping(mapping_id, actor="operator", rationale="reproduced", cases=zone_sensor_cases(ids))
    path.write_text("# the file is gone\n")
    assert mapping_pin(k, mapping_id) == module_sha256(adapter) == hashlib.sha256(canon_json(adapter_identity(adapter))).hexdigest()
    assert adapter_identity(adapter)["module_source_sha256"]["guppi_test_drifting"] == hashlib.sha256(CODE_V1.encode()).hexdigest()
    assert k.ingest("s5", zone_line(world.clock.now, "75.2", "F")).reasons == ()


CODE_EDITABLE = """import functools


def helper(v):
    return v - 0  # helper


def logged(f):
    @functools.wraps(f)
    def wrapper(self, v):
        return f(self, v)
    return wrapper


class Base:
    def declared_version(self, payload):
        return "1"

    def adjust(self, v):
        return v + 0  # base


class Adapter(Base):
    @property
    def offset(self):
        return 0  # offset

    @logged
    def scale(self, v):
        return v * 1  # scaled

    def parse(self, payload):
        return helper(self.scale(self.adjust(self.offset)))
"""
EDITS = {                                    # the approved line, and the line the loaded code was compiled from instead
    "a base-class method in the same module": ("return v + 0  # base", "return v + 9  # base"),
    "a property getter": ("return 0  # offset", "return 9  # offset"),
    "a decorated method": ("return v * 1  # scaled", "return v * 2  # scaled"),
    "a module function the class calls": ("return v - 0  # helper", "return v - 9  # helper"),
}


@pytest.mark.parametrize("edit", sorted(EDITS))
def test_an_adapter_whose_file_was_edited_before_it_was_identified_cannot_be_identified(tmp_path, registered, edit):
    approved, loaded = EDITS[edit]
    path = tmp_path / "editable.py"
    registered.append("guppi_test_editable")
    module = load(path, "guppi_test_editable", CODE_EDITABLE.replace(approved, loaded), register=True)
    path.write_text(CODE_EDITABLE)                                     # the file now says the approved text; the code is not that
    with pytest.raises(TypeError, match="no longer matches the loaded code"):
        module_sha256(module.Adapter())


def test_unedited_the_same_module_is_identified(tmp_path, registered):
    registered.append("guppi_test_editable")
    module = load(tmp_path / "editable.py", "guppi_test_editable", CODE_EDITABLE, register=True)
    identity = adapter_identity(module.Adapter())
    assert identity["classes"] == [["guppi_test_editable", "Adapter"], ["guppi_test_editable", "Base"]]
    assert identity["module_source_sha256"] == {"guppi_test_editable": hashlib.sha256(CODE_EDITABLE.encode()).hexdigest()}


HELPER_FIRST = """import json

from guppi.sources.zone_sensor import ZoneSensorAdapter


class HelperFirstAdapter(ZoneSensorAdapter):
    loads = staticmethod(json.loads)          # a function of another module, held first

    def parse(self, payload):
        return ZoneSensorAdapter.parse(self, payload)  # v1
"""


def test_the_identity_is_the_text_of_the_adapters_own_module_whatever_else_the_class_holds(tmp_path):
    first = load(tmp_path / "h1.py", "guppi_test_helper_first", HELPER_FIRST).HelperFirstAdapter(zones={"upstairs": "r"})
    second = load(tmp_path / "h2.py", "guppi_test_helper_first", HELPER_FIRST.replace("# v1", "# v2")).HelperFirstAdapter(zones={"upstairs": "r"})
    assert adapter_identity(first)["module_source_sha256"]["guppi_test_helper_first"] == hashlib.sha256(HELPER_FIRST.encode()).hexdigest()
    assert module_sha256(first) != module_sha256(second)


GENUINE = {
    "two class-level lambdas": "class A:\n    to_c = staticmethod(lambda v: v - 1)\n    to_f = staticmethod(lambda v: v + 1)\n\n    def f(self):\n        return 1\n",
    "a method chosen by a condition": "import sys\n\n\nclass A:\n    if sys.maxsize > 1:\n        def f(self):\n            return 1\n"
                                      "    else:\n        def f(self):\n            return 2\n",
    "a UTF-8 byte-order mark": "\ufeffclass A:\n    def f(self):\n        return 'é'\n",
    "a latin-1 coding cookie": "# -*- coding: latin-1 -*-\nclass A:\n    def f(self):\n        return 'é'\n",
    "no final newline": "class A:\n    def f(self):\n        return 1",
}


@pytest.mark.parametrize("shape", sorted(GENUINE))
def test_a_genuine_version_is_identified_also_when_restored_beside_the_current_one(tmp_path, registered, shape):
    path = tmp_path / "genuine.py"
    path.write_bytes(GENUINE[shape].encode("latin-1" if "latin-1" in shape else "utf-8"))
    registered.append("guppi_test_genuine")
    current = load(path, "guppi_test_genuine", register=True)
    pinned = module_sha256(current.A())
    beside = load(path, "guppi_test_genuine")                          # restored beside it, under the same name
    assert beside is not sys.modules["guppi_test_genuine"] and module_sha256(beside.A()) == pinned


# ------------------------------------------------------------------ regressions found by the last review of round 4

class Routed(NamedTuple):
    """An adapter whose configuration is its fields."""
    zone: str
    resource: str


def test_configuration_held_as_container_contents_is_part_of_the_identity():
    assert [x[1] for x in adapter_identity(Routed("upstairs", "r1"))["configuration"][1]] != \
        [x[1] for x in adapter_identity(Routed("downstairs", "r1"))["configuration"][1]]
    assert module_sha256(RoutingTable({"upstairs": "r1"})) != module_sha256(RoutingTable({"downstairs": "r1"}))


class RoutingTable(dict):
    """An adapter that is its own routing table."""

    def parse(self, payload):
        return self


RELOADED = """def helper(v):
    return v + {offset}


class Adapter:
    def parse(self, payload):
        return helper(payload)
"""


def test_a_reloaded_module_is_identified_again(tmp_path, registered):
    """importlib.reload rewrites the module in place: an old instance's methods now call the new helper, so its identity is
    taken again (from the new text) - it no longer passes for the version that was approved."""
    path = tmp_path / "reload_mod.py"
    registered.append("guppi_test_reload")
    module = load(path, "guppi_test_reload", RELOADED.format(offset=0), register=True)
    old = module.Adapter()
    pinned = module_sha256(old)
    path.write_text(RELOADED.format(offset=12) + "# a different length, so the import system sees the change\n")
    module.__spec__.loader.exec_module(module)                          # what importlib.reload does: the same namespace, re-run
    assert old.parse(3) == 15 and module_sha256(old) != pinned


SIBLINGS = """class Base:
    def parse(self, payload):
        return payload


class Variant(Base):
    def declared_version(self, payload):
        return "1"
"""


def test_one_loaded_module_is_identified_by_one_text(tmp_path, registered):
    """Base is identified first; then a comment is added to the file (no loaded code changes).  Variant, from the same loaded
    module, is identified by the same text - not refused as coming from another version of its module."""
    path = tmp_path / "siblings.py"
    registered.append("guppi_test_siblings")
    module = load(path, "guppi_test_siblings", SIBLINGS, register=True)
    first = module_sha256(module.Base())
    path.write_text(SIBLINGS + "# a comment added later\n")
    assert adapter_identity(module.Variant())["module_source_sha256"]["guppi_test_siblings"] == hashlib.sha256(SIBLINGS.encode()).hexdigest()
    assert module_sha256(module.Base()) == first


def test_identifying_an_adapter_keeps_nothing_alive(tmp_path):
    import gc
    import weakref
    from guppi.kernel import interpret
    module = load(tmp_path / "transient.py", "guppi_test_transient", SIBLINGS)
    module_sha256(module.Variant())
    gone = weakref.ref(module.Variant)
    del module
    gc.collect()
    assert gone() is None and not any(entry[0]() is None for entry in interpret._IDENTIFIED.values())
