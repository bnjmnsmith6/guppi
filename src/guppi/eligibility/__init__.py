"""The assessment-aware eligibility gate (Milestone B, B-F2-5): a pure, read-only, monotonic research signal.

It never makes anything actionable: it can only report that an answer the kernel authorises should not be relied on, and why.
It reads the kernel only through ``guppi.expectations`` and the kernel's public interface; nothing imports it, and it has no
consumer.  See docs/experiments/02-eligibility-gate.md.
"""
from .contract import AssessmentPlan, Denial, Eligibility, Finding, PlanEntry, Requirement
from .core import assessment_ref, decide, evidence_record, gate, gate_all

__all__ = ["AssessmentPlan", "Denial", "Eligibility", "Finding", "PlanEntry", "Requirement", "assessment_ref", "decide", "evidence_record", "gate",
           "gate_all"]
