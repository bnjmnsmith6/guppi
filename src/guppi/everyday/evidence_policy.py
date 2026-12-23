"""Which registered source counts as what kind of evidence for which resource (design 5.2).

The class belongs to a *source registration*, declared by the composition config, and never to payload content: nothing here takes a
payload, so a report that asserts its own provenance or verification cannot change anything.  An undeclared source is a hub report,
the class that can never qualify as outcome evidence."""
from __future__ import annotations

from .contract import ProvenanceClass


def _text(value):
    """The text of a string (including a `ProvenanceClass` member), so a `str` subclass is read by what it spells and never by
    its own `__eq__`/`__hash__`."""
    return str.__str__(value) if isinstance(value, str) else value


class EvidencePolicy:
    def __init__(self) -> None:
        self._classes: dict[tuple[str, str], ProvenanceClass] = {}

    def declare(self, resource_id: str, source_id: str, provenance: ProvenanceClass) -> None:
        self._classes[(_text(resource_id), _text(source_id))] = ProvenanceClass(_text(provenance))

    def classify(self, resource_id: str, source_id: str) -> ProvenanceClass:
        return self._classes.get((_text(resource_id), _text(source_id)), ProvenanceClass.HUB_REPORTED)

    def qualifies(self, resource_id: str, source_id: str) -> bool:
        return self.classify(resource_id, source_id) is ProvenanceClass.PROBE_MEASURED
