"""Hypothesis-driven alpha optimization, error repair, and cross-region package.

Every expression produced, varied, repaired, cross-region-tested, or evaluated
for region-agnostic use MUST satisfy the mandatory AST complexity limits:
- Exactly 2 or 3 distinct verified data fields.
- At most 8 verified BRAIN function operator calls (raw infix arithmetic
  symbols ``+``, ``-``, ``*``, ``/`` are not counted as BRAIN operators).
"""

from brain_research.hypothesis_optimization.hypothesis_registry import (
    HYPOTHESIS_STATUSES,
    HypothesisRegistry,
)
from brain_research.hypothesis_optimization.submission_readiness import (
    READINESS_STATES,
    evaluate_submission_readiness,
)

__all__ = [
    "HYPOTHESIS_STATUSES",
    "HypothesisRegistry",
    "READINESS_STATES",
    "evaluate_submission_readiness",
]
