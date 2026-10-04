"""B-F2-3, independent corroboration (docs/experiments/02-b-f2-3-specification.md, version 1).

Whether a reference source whose separation from a subject is evidenced agrees with one subject sample, under declared and
tested assumptions, closely enough to discriminate the declared alternative meanings.  A synthetic research slice: it
reads the evidence kernel through its public interface, writes nothing, and its output is never an input to eligibility.
"""
from .contract import CrossAssessment, EvaluationContext, StandingResult, SubjectRef
from .standing import standing_at

__all__ = ["CrossAssessment", "EvaluationContext", "StandingResult", "SubjectRef", "standing_at"]
