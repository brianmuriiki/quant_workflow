"""Expression variation engine with multi-level diversity & novelty scoring.

Diversity checks:
1. Exact expression fingerprint.
2. Canonical AST fingerprint (commutativity-aware).
3. Structural operator-signature similarity (Jaccard).
4. Field-set + operator-multiset equivalence.
5. Hypothesis parameter matrix (explored vs unexplored combinations).

Every generated variation is validated with ``field_count_rule="2_or_3"`` and
``max_operators=8``; non-compliant variants are rejected, never queued.
"""

from __future__ import annotations

import re
from typing import Any

from brain_research.expression_intelligence.validator import (
    ast_operator_sequence,
    canonical_ast_fingerprint,
    expression_fingerprint,
    validate_expression,
)
from brain_research.hypothesis_optimization.expression_generator import (
    generate_initial_expressions,
)

DEFAULT_LOOKBACKS = (5, 10, 20, 40, 60, 90, 120, 180, 250)
DEFAULT_DECAYS = (0, 2, 4, 5, 6, 8, 10, 12, 16)
DEFAULT_NEUTRALIZATIONS = ("NONE", "INDUSTRY", "SUBINDUSTRY", "SECTOR", "MARKET")
DEFAULT_TRUNCATIONS = (0.03, 0.05, 0.08)
DEFAULT_GROUPS = ("subindustry", "industry", "sector")


def structural_signature(expression: str) -> str:
    """Return sorted operator-call signature representing mathematical shape."""
    seq = ast_operator_sequence(expression)
    return "|".join(sorted(seq)) if seq else "none"


def structural_similarity(expr_a: str, expr_b: str) -> float:
    """Return Jaccard similarity in [0, 1] between two expressions' AST ops."""
    ops_a = set(ast_operator_sequence(expr_a))
    ops_b = set(ast_operator_sequence(expr_b))
    if not ops_a and not ops_b:
        return 1.0
    if not ops_a or not ops_b:
        return 0.0
    return round(len(ops_a & ops_b) / len(ops_a | ops_b), 4)


def compute_novelty_score(
    expression: str,
    settings: dict,
    existing_experiments: list[dict],
) -> tuple[float, dict[str, Any]]:
    """Score novelty in [0, 1] against previously recorded experiments."""
    fp = expression_fingerprint(expression)
    ast_fp = canonical_ast_fingerprint(expression)
    sig = structural_signature(expression)
    cfg_key = (
        str(settings.get("region") or "").upper(),
        str(settings.get("universe") or ""),
        int(settings.get("delay", 1)),
        settings.get("decay"),
        settings.get("neutralization"),
        settings.get("truncation"),
    )

    exact_match = False
    ast_match = False
    exact_config_match = False
    max_sim = 0.0

    for item in existing_experiments:
        item_cfg = (
            str(item.get("region") or "").upper(),
            str(item.get("universe") or ""),
            int(item.get("delay", 1)),
            item.get("decay"),
            item.get("neutralization"),
            item.get("truncation"),
        )
        if item.get("expression_fingerprint") == fp:
            exact_match = True
            if item_cfg == cfg_key:
                exact_config_match = True
        if item.get("canonical_ast_fingerprint") == ast_fp:
            ast_match = True
            if item_cfg == cfg_key:
                exact_config_match = True
        if item.get("expression"):
            sim = structural_similarity(expression, item["expression"])
            if sim > max_sim:
                max_sim = sim

    if exact_config_match:
        score = 0.0
    elif exact_match or ast_match:
        # Same math with new simulation config can still be a valid config test.
        score = 0.25
    else:
        same_sig = any(item.get("structural_signature") == sig for item in existing_experiments)
        score = max(0.05, round((1.0 - 0.65 * max_sim) * (0.75 if same_sig else 1.0), 4))

    return score, {
        "expression_fingerprint": fp,
        "canonical_ast_fingerprint": ast_fp,
        "structural_signature": sig,
        "exact_match": exact_match,
        "canonical_ast_match": ast_match,
        "exact_config_match": exact_config_match,
        "max_structural_similarity": max_sim,
    }


def build_experiment_matrix(hypothesis: dict, experiments: list[dict]) -> dict:
    """Summarize explored vs unexplored dimensions for a hypothesis."""
    explored_lookbacks = sorted({int(lb) for e in experiments for lb in (e.get("lookbacks") or [])})
    explored_decays = sorted({e["decay"] for e in experiments if e.get("decay") is not None})
    explored_neuts = sorted({str(e["neutralization"]) for e in experiments if e.get("neutralization")})
    explored_sigs = sorted({str(e.get("structural_signature")) for e in experiments if e.get("structural_signature")})
    explored_trunc = sorted({float(e["truncation"]) for e in experiments if e.get("truncation") is not None})
    return {
        "hypothesis_id": hypothesis["hypothesis_id"],
        "total_experiments": len(experiments),
        "explored_lookbacks": explored_lookbacks,
        "unexplored_lookbacks": [lb for lb in DEFAULT_LOOKBACKS if lb not in explored_lookbacks],
        "explored_decays": explored_decays,
        "unexplored_decays": [d for d in DEFAULT_DECAYS if d not in explored_decays],
        "explored_neutralizations": explored_neuts,
        "unexplored_neutralizations": [n for n in DEFAULT_NEUTRALIZATIONS if n not in explored_neuts],
        "explored_truncations": explored_trunc,
        "unexplored_truncations": [t for t in DEFAULT_TRUNCATIONS if t not in explored_trunc],
        "explored_structures": explored_sigs,
    }


def supported_neutralizations(regional_report: dict | None, region: str) -> list[str]:
    """Return platform-verified neutralizations for a region, or safe defaults."""
    entry = ((regional_report or {}).get("regions") or {}).get(str(region).upper()) or {}
    raw = entry.get("neutralizations")
    if isinstance(raw, list) and raw:
        return [str(x).upper() for x in raw]
    return list(DEFAULT_NEUTRALIZATIONS)


def generate_variations(
    hypothesis: dict,
    field_catalogue: dict,
    operator_index: Any,
    existing_experiments: list[dict],
    *,
    regional_report: dict | None = None,
    lookbacks: tuple[int, ...] = (20, 60, 120, 180),
    decays: tuple[int, ...] = (4, 8, 12),
    max_variants: int = 8,
    max_operators: int = 8,
    min_novelty: float = 0.15,
) -> list[dict]:
    """Generate novel, AST-validated variations across structures and configs."""
    base_settings = dict(hypothesis.get("settings") or {})
    region = str(hypothesis.get("region") or base_settings.get("region") or "USA").upper()
    universe = str(hypothesis.get("universe") or base_settings.get("universe") or "TOP3000")
    delay = int(hypothesis.get("delay", base_settings.get("delay", 1)))
    neuts = supported_neutralizations(regional_report, region)

    results: list[dict] = []
    seen_local: list[dict] = list(existing_experiments)

    for idx, lb in enumerate(lookbacks):
        short_lb = max(5, lb // 4)
        group = DEFAULT_GROUPS[idx % len(DEFAULT_GROUPS)]
        candidates = generate_initial_expressions(
            hypothesis,
            field_catalogue,
            operator_index,
            lookback=lb,
            short_lookback=short_lb,
            group=group,
            max_operators=max_operators,
            max_candidates=6,
        )
        for cand in candidates:
            if len(results) >= max_variants:
                return results
            if not cand["valid"]:
                continue
            decay = decays[(idx + len(results)) % len(decays)]
            neut = neuts[(idx + len(results)) % len(neuts)]
            trunc = DEFAULT_TRUNCATIONS[len(results) % len(DEFAULT_TRUNCATIONS)]
            settings = {
                **base_settings,
                "instrumentType": "EQUITY",
                "language": "FASTEXPR",
                "region": region,
                "universe": universe,
                "delay": delay,
                "decay": int(decay),
                "neutralization": neut,
                "truncation": float(trunc),
            }
            novelty, meta = compute_novelty_score(cand["expression"], settings, seen_local)
            if meta["exact_config_match"] or novelty < min_novelty:
                continue
            variant = {
                "hypothesis_id": hypothesis["hypothesis_id"],
                "stage": "variation",
                "structure_name": cand["structure_name"],
                "expression": cand["expression"],
                "settings": settings,
                "lookbacks": cand["lookbacks"],
                "novelty_score": novelty,
                "expression_fingerprint": meta["expression_fingerprint"],
                "canonical_ast_fingerprint": meta["canonical_ast_fingerprint"],
                "structural_signature": meta["structural_signature"],
                "operator_count": cand["operator_count"],
                "distinct_field_count": cand["distinct_field_count"],
                "field_ids": cand["field_ids"],
                "operators": cand["validation"]["function_operators"],
                "validation_result": cand["validation_result"],
                "rejection_reason": cand["rejection_reason"],
                "validation": cand["validation"],
            }
            results.append(variant)
            seen_local.append({
                "expression": variant["expression"],
                "expression_fingerprint": variant["expression_fingerprint"],
                "canonical_ast_fingerprint": variant["canonical_ast_fingerprint"],
                "structural_signature": variant["structural_signature"],
                "region": region,
                "universe": universe,
                "delay": delay,
                "decay": decay,
                "neutralization": neut,
                "truncation": trunc,
            })
    return results
