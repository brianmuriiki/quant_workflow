"""Global priority & fair experiment selector for the 4-slot controller.

Priority tiers (highest first):
1. Repairing promising candidates (``repair``).
2. Cross-region validation of promising hypotheses (``cross_region``).
3. Region-agnostic validation (``raa``).
4. Exploring new hypotheses / variations (``variation`` / ``initial``).

Fair scheduling interleaves across distinct hypotheses inside each tier so no
single hypothesis monopolizes all 4 simulation slots.
"""

from __future__ import annotations

from collections import defaultdict
from typing import Any

STAGE_PRIORITY = {
    "repair": 0,
    "cross_region": 1,
    "raa": 2,
    "variation": 3,
    "initial": 4,
}


def select_next_experiments(
    candidates: list[dict[str, Any]],
    *,
    available_slots: int,
) -> list[dict[str, Any]]:
    """Select up to ``available_slots`` valid experiments fairly by tier."""
    if available_slots <= 0 or not candidates:
        return []

    eligible = [
        c for c in candidates
        if c.get("validation_result", "valid") == "valid"
        and int(c.get("distinct_field_count", 0)) in (2, 3)
        and int(c.get("operator_count", 99)) <= int(c.get("max_operators") or 8)
    ]

    tiers: dict[int, dict[str, list[dict[str, Any]]]] = defaultdict(lambda: defaultdict(list))
    for item in eligible:
        stage = str(item.get("stage") or "initial").lower()
        tier = STAGE_PRIORITY.get(stage, 4)
        hid = str(item.get("hypothesis_id") or "unknown")
        tiers[tier][hid].append(item)

    selected: list[dict[str, Any]] = []
    for tier in sorted(tiers):
        buckets = tiers[tier]
        for hid in buckets:
            buckets[hid].sort(
                key=lambda x: (-float(x.get("novelty_score") or 0.0), str(x.get("expression_fingerprint") or ""))
            )
        keys = sorted(buckets)
        while keys and len(selected) < available_slots:
            next_keys = []
            for hid in keys:
                if len(selected) >= available_slots:
                    break
                selected.append(buckets[hid].pop(0))
                if buckets[hid]:
                    next_keys.append(hid)
            keys = next_keys
        if len(selected) >= available_slots:
            break
    return selected
