"""The expectation contract (Milestone B): declared expectations, and typed assessments of evidence against them.

Generic and source-blind: it reads the evidence kernel through its public interface and knows no source, domain or property.
Domain-specific declarations live in ``guppi.domains``.  See docs/experiments/02-expectation-contract.md.
"""
from .contract import (
    Alignment, Assessment, Assumption, ContextInput, ContextValue, Expectation, Independence, InputRef, ObservedInput, Outcome,
    Sidedness, Standing, Term, Why, UNEVALUABLE_REASONS, observation_key, standing,
)
from .engine import evaluate

__all__ = [
    "Alignment", "Assessment", "Assumption", "ContextInput", "ContextValue", "Expectation", "Independence", "InputRef",
    "ObservedInput", "Outcome", "Sidedness", "Standing", "Term", "UNEVALUABLE_REASONS", "Why", "evaluate", "observation_key",
    "standing",
]
