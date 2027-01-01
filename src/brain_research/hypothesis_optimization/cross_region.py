"""Cross-region hypothesis validation using verified regional compatibility.

Never assumes a field ID exists in another region without explicit catalogue
evidence, and never substitutes unrelated fields just to make a test run.
Every cross-region expression is validated against the 2/3-field and <=8-op
AST complexity rules before queueing.
"""

from __future__ import annotations

from typing import Any

from brain_research.expression_intelligence.validator import validate_expression

UNVERIFIED_EVIDENCE = {
    "", "metadata_only", "category_metadata", "requested_unverified",
    "unverified", "inferred", "unknown",
}


def find_compatible_regions(
    required_fields: list[str],
    field_catalogue: dict,
    regional_report: dict,
    *,
    exclude_config: tuple[str, str, int] | None = None,
    max_targets: int = 6,
) -> list[dict[str, Any]]:
    """Return verified ``(region, universe, delay)`` configs holding ALL fields."""
    fields_by_id = {
        str(f["id"]): f
        for f in (field_catalogue or {}).get("fields", [])
        if isinstance(f, dict) and f.get("id")
    }
    unique_fields = list(dict.fromkeys(str(f) for f in required_fields if f))
    if len(unique_fields) not in (2, 3):
        return []
    if any(fid not in fields_by_id for fid in unique_fields):
        return []

    per_field_configs: list[set[tuple[str, str, int]]] = []
    for fid in unique_fields:
        configs: set[tuple[str, str, int]] = set()
        for obs in fields_by_id[fid].get("compatibility", []) or []:
            if not isinstance(obs, dict):
                continue
            ev = str(obs.get("evidence") or "").strip().lower()
            if ev in UNVERIFIED_EVIDENCE:
                continue
            reg = str(obs.get("region") or "").upper()
            uni = str(obs.get("universe") or "")
            delay = obs.get("delay")
            if not reg or not uni or delay is None:
                continue
            configs.add((reg, uni, int(delay)))
        per_field_configs.append(configs)

    common = set.intersection(*per_field_configs) if per_field_configs else set()
    regions_meta = (regional_report or {}).get("regions") or {}

    targets: list[dict[str, Any]] = []
    for reg, uni, delay in sorted(common):
        if exclude_config and (reg, uni, delay) == exclude_config:
            continue
        reg_entry = regions_meta.get(reg) or {}
        if reg_entry.get("status") != "verified":
            continue
        uni_entry = (reg_entry.get("universes") or {}).get(uni)
        if not uni_entry:
            continue
        delays = uni_entry.get("delays") or reg_entry.get("delays") or []
        if delay not in delays:
            continue
        targets.append({
            "region": reg,
            "universe": uni,
            "delay": int(delay),
            "field_mapping": {fid: fid for fid in unique_fields},
        })
        if len(targets) >= max_targets:
            break
    return targets


def build_cross_region_candidates(
    hypothesis: dict,
    expression: str,
    field_catalogue: dict,
    operator_index: Any,
    regional_report: dict,
    *,
    max_targets: int = 6,
    max_operators: int = 8,
) -> dict[str, Any]:
    """Validate expression and prepare compatible cross-region test configs."""
    validation = validate_expression(
        expression,
        field_catalogue,
        operator_index,
        field_count_rule="2_or_3",
        max_operators=max_operators,
    )
    if not validation["valid"]:
        return {
            "valid": False,
            "rejection_reason": validation["rejection_reason"],
            "targets": [],
            "unavailable_regions": [],
            "validation": validation,
        }

    base = (
        str(hypothesis.get("region") or "").upper(),
        str(hypothesis.get("universe") or ""),
        int(hypothesis.get("delay", 1)),
    )
    targets = find_compatible_regions(
        validation["fields"],
        field_catalogue,
        regional_report,
        exclude_config=base,
        max_targets=max_targets,
    )
    covered_regions = {base[0]} | {t["region"] for t in targets}
    requested = list((regional_report or {}).get("requested_regions") or [])
    unavailable = [r for r in requested if r not in covered_regions]

    candidates = []
    base_settings = dict(hypothesis.get("settings") or {})
    for target in targets:
        settings = {
            **base_settings,
            "instrumentType": "EQUITY",
            "language": "FASTEXPR",
            "region": target["region"],
            "universe": target["universe"],
            "delay": target["delay"],
        }
        candidates.append({
            "hypothesis_id": hypothesis["hypothesis_id"],
            "stage": "cross_region",
            "expression": expression,
            "region": target["region"],
            "universe": target["universe"],
            "delay": target["delay"],
            "settings": settings,
            "field_mapping": target["field_mapping"],
            "operator_count": validation["operator_count"],
            "distinct_field_count": validation["distinct_field_count"],
            "field_ids": validation["fields"],
            "operators": validation["function_operators"],
            "max_operators": max_operators,
            "expression_fingerprint": validation["fingerprint"],
            "canonical_ast_fingerprint": validation["canonical_ast_fingerprint"],
            "validation_result": validation["validation_result"],
            "rejection_reason": validation["rejection_reason"],
            "novelty_score": 0.85,
        })
    return {
        "valid": True,
        "rejection_reason": None,
        "targets": candidates,
        "unavailable_regions": unavailable,
        "validation": validation,
    }


def classify_generalization(cross_region_rows: list[dict]) -> str:
    """Classify hypothesis generalization strictly from actual test results."""
    passed_regions = {
        str(r["region"]).upper()
        for r in cross_region_rows
        if str(r.get("status") or "").upper() in ("PASSED", "QUALIFIED", "SUBMISSION_READY")
    }
    if len(passed_regions) >= 3:
        return "broadly_generalizable"
    if len(passed_regions) >= 2:
        return "multi_region"
    if len(passed_regions) == 1:
        return "region_specific"
    return "insufficient_evidence"
