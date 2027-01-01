"""Region-Agnostic Alpha (RAA) eligibility checker and config builder.

Never mislabels an ordinary single-region simulation as region-agnostic.
Checks whether verified ``ALL`` region metadata and multi-region field
evidence actually exist before proposing an RAA simulation payload.
"""

from __future__ import annotations

from typing import Any

from brain_research.expression_intelligence.validator import validate_expression
from brain_research.hypothesis_optimization.cross_region import UNVERIFIED_EVIDENCE


def check_raa_eligibility(
    hypothesis: dict,
    expression: str,
    field_catalogue: dict,
    operator_index: Any,
    regional_report: dict,
    *,
    min_regions: int = 2,
    max_operators: int = 8,
) -> dict[str, Any]:
    """Verify whether a hypothesis expression is eligible for RAA testing."""
    validation = validate_expression(
        expression,
        field_catalogue,
        operator_index,
        field_count_rule="2_or_3",
        max_operators=max_operators,
    )
    if not validation["valid"]:
        return {
            "eligible": False,
            "status": "INVALID_EXPRESSION",
            "supported_regions": [],
            "required_min_regions": min_regions,
            "config": None,
            "expression": expression,
            "operator_count": validation["operator_count"],
            "distinct_field_count": validation["distinct_field_count"],
            "limitation_reason": validation["rejection_reason"],
        }

    regions_meta = (regional_report or {}).get("regions") or {}
    all_entry = regions_meta.get("ALL") or {}
    all_verified = all_entry.get("status") == "verified"
    all_universes = sorted((all_entry.get("universes") or {}).keys())

    fields_by_id = {
        str(f["id"]): f
        for f in (field_catalogue or {}).get("fields", [])
        if isinstance(f, dict) and f.get("id")
    }
    region_sets = []
    has_all_field_compat = True
    for fid in validation["fields"]:
        field = fields_by_id.get(fid) or {}
        regs = set()
        all_ok = False
        for obs in field.get("compatibility", []) or []:
            if not isinstance(obs, dict):
                continue
            ev = str(obs.get("evidence") or "").strip().lower()
            if ev in UNVERIFIED_EVIDENCE:
                continue
            reg = str(obs.get("region") or "").upper()
            if reg:
                regs.add(reg)
            if reg == "ALL":
                all_ok = True
        region_sets.append(regs)
        if not all_ok:
            has_all_field_compat = False

    common_regions = sorted(set.intersection(*region_sets)) if region_sets else []
    non_all_regions = [r for r in common_regions if r != "ALL"]

    if not all_verified:
        return {
            "eligible": False,
            "status": "UNSUPPORTED_REGION_ALL",
            "supported_regions": non_all_regions,
            "required_min_regions": min_regions,
            "config": None,
            "expression": expression,
            "operator_count": validation["operator_count"],
            "distinct_field_count": validation["distinct_field_count"],
            "limitation_reason": "Region 'ALL' is not verified in regional intelligence.",
        }

    if len(non_all_regions) < min_regions and not has_all_field_compat:
        return {
            "eligible": False,
            "status": "INSUFFICIENT_MULTI_REGION_FIELDS",
            "supported_regions": non_all_regions,
            "required_min_regions": min_regions,
            "config": None,
            "expression": expression,
            "operator_count": validation["operator_count"],
            "distinct_field_count": validation["distinct_field_count"],
            "limitation_reason": (
                f"Fields are only verified in {len(non_all_regions)} region(s) "
                f"{non_all_regions}; RAA requires >= {min_regions} regions or explicit ALL compatibility."
            ),
        }

    if not has_all_field_compat:
        return {
            "eligible": False,
            "status": "FIELD_NOT_VERIFIED_FOR_ALL",
            "supported_regions": non_all_regions,
            "required_min_regions": min_regions,
            "config": None,
            "expression": expression,
            "operator_count": validation["operator_count"],
            "distinct_field_count": validation["distinct_field_count"],
            "limitation_reason": (
                f"Fields are verified across {non_all_regions}, but lack direct "
                "'ALL' compatibility evidence; use cross-region validation instead."
            ),
        }

    universe = "LARGE" if "LARGE" in all_universes else (all_universes[0] if all_universes else None)
    delays = (all_entry.get("universes") or {}).get(universe, {}).get("delays") or [1]
    if not universe:
        return {
            "eligible": False,
            "status": "NO_VERIFIED_ALL_UNIVERSE",
            "supported_regions": non_all_regions,
            "required_min_regions": min_regions,
            "config": None,
            "expression": expression,
            "operator_count": validation["operator_count"],
            "distinct_field_count": validation["distinct_field_count"],
            "limitation_reason": "No verified universe found for region 'ALL'.",
        }

    return {
        "eligible": True,
        "status": "ELIGIBLE",
        "supported_regions": common_regions,
        "required_min_regions": min_regions,
        "config": {
            "instrumentType": "EQUITY",
            "language": "FASTEXPR",
            "region": "ALL",
            "universe": universe,
            "delay": 1 if 1 in delays else delays[0],
            "decay": int((hypothesis.get("settings") or {}).get("decay", 6)),
            "neutralization": "SUBINDUSTRY",
            "truncation": float((hypothesis.get("settings") or {}).get("truncation", 0.05)),
        },
        "expression": expression,
        "operator_count": validation["operator_count"],
        "distinct_field_count": validation["distinct_field_count"],
        "limitation_reason": None,
    }
