"""Continuous, evidence-grounded candidate generation for autonomous runs.

Generation is deterministic for a given cycle/seed, uses only catalogued
fields/operators with verified region/universe/delay compatibility, enforces
the strict two-or-three distinct-field rule, and never repeats an expression
already recorded in the ledger. Actual simulation feedback is used to order
configurations and families, never to claim performance that was not observed.
"""

from __future__ import annotations

import hashlib
import json
from collections import defaultdict
from pathlib import Path

from brain_research.alpha_research.engine import build_candidate
from brain_research.autonomous.feedback import (
    candidate_priority_from_feedback,
    experiment_family,
    rank_generation_options,
)
from brain_research.expression_intelligence.templates import (
    available_templates,
    field_term,
    render_template,
)
from brain_research.expression_intelligence.validator import (
    validate_expression,
)
from brain_research.hypothesis_engine.engine import (
    HYPOTHESIS_FAMILIES,
    _priority,
    _candidate_fields,
    _candidate_item,
    _supplement_same_category,
    field_matches_profile,
    profile_compatibility_evidence,
)
from brain_research.ledger import (
    add_event,
    add_experiment,
    get_experiment,
    list_experiments,
    utc_now,
)
from brain_research.simulation.exceptions import QueueRejectionError
from brain_research.simulation.queue import (
    enqueue_experiment,
    list_jobs,
)
from brain_research.synchronization.multi_region import build_sync_plan


UNVERIFIED_EVIDENCE = {
    "metadata_only",
    "category_metadata",
    "requested_unverified",
    "unverified",
    "inferred",
    "unknown",
}

PARAMETER_ROTATIONS = {
    "d": [5, 10, 20, 40, 60],
    "window": [60, 120, 252],
    "decay": [0, 2, 4, 5, 8],
    "neutralization": ["SUBINDUSTRY", "INDUSTRY", "MARKET", "SECTOR"],
    "group": ["subindustry", "industry", "sector"],
}

_TS_UNARY_OPS = (
    "ts_zscore",
    "ts_rank",
    "ts_mean",
    "ts_delta",
    "ts_av_diff",
    "ts_decay_linear",
    "ts_std_dev",
    "ts_ir",
)
_CS_UNARY_OPS = ("rank", "zscore", "scale", "normalize", "winsorize")
_BINARY_COMBINE_OPS = ("add", "subtract", "multiply", "divide")
_GROUP_OPS = ("group_neutralize", "group_rank", "group_zscore", "group_scale")


def synthesize_dynamic_expression(
    field_ids,
    operator_names,
    *,
    variation,
    d,
    window,
    group="subindustry",
):
    """Synthesize a structurally varied 2- or 3-field Fast Expression.

    ``field_ids`` may be bare IDs or reduced terms such as ``vec_avg(id)``.
    Uses only operators present in ``operator_names``. Callers MUST pass the
    result through ``validate_expression(..., field_count_rule='2_or_3')``.
    Returns ``(expression, used_operators, name)`` or ``None`` if too few
    catalogued operators exist.
    """
    known = {str(op).lower() for op in operator_names}
    count = len(field_ids)
    if count not in (2, 3):
        return None

    ts_ops = [op for op in _TS_UNARY_OPS if op in known]
    cs_ops = [op for op in _CS_UNARY_OPS if op in known]
    bin_ops = [op for op in _BINARY_COMBINE_OPS if op in known]
    grp_ops = [op for op in _GROUP_OPS if op in known]
    if not (ts_ops and cs_ops and bin_ops and grp_ops):
        return None

    used = []

    def _track(op):
        if op not in used:
            used.append(op)
        return op

    def _term(field_id, idx):
        ts_op = _track(ts_ops[(variation + idx * 3) % len(ts_ops)])
        cs_op = _track(cs_ops[(variation // 3 + idx) % len(cs_ops)])
        lookback = d if ts_op in ("ts_delta", "ts_mean", "ts_av_diff") else window
        return f"{cs_op}({ts_op}({field_id}, {lookback}))"

    # Special 2-field correlation / interaction branch when ts_corr is available.
    if count == 2 and "ts_corr" in known and (variation % 7 == 0):
        grp_op = _track(grp_ops[variation % len(grp_ops)])
        cs_op = _track(cs_ops[(variation // 2) % len(cs_ops)])
        _track("ts_corr")
        expr = f"{grp_op}({cs_op}(ts_corr({field_ids[0]}, {field_ids[1]}, {window})), {group})"
        return expr, used, f"dynamic_corr_{grp_op}"

    # Build combined expression for 2 or 3 distinct fields (<= 8 BRAIN ops).
    b1 = _track(bin_ops[variation % len(bin_ops)])
    sym_map = {"add": "+", "subtract": "-", "multiply": "*", "divide": "/"}
    t0 = _term(field_ids[0], 0)
    t1 = _term(field_ids[1], 1)
    if count == 2:
        combined = f"{b1}({t0}, {t1})"
    else:
        s1 = sym_map.get(bin_ops[variation % len(bin_ops)], "+")
        s2 = sym_map.get(bin_ops[(variation // 5 + 1) % len(bin_ops)], "+")
        t2 = _term(field_ids[2], 2)
        combined = f"(({t0} {s1} {t1}) {s2} {t2})"

    grp_op = _track(grp_ops[(variation // 11) % len(grp_ops)])
    if count == 2 and "signed_power" in known and (variation % 5 == 0):
        _track("signed_power")
        expr = f"{grp_op}(signed_power({combined}, 0.5), {group})"
        return expr, used, f"dynamic_power_{b1}_{grp_op}"
    expr = f"{grp_op}({combined}, {group})"
    return expr, used, f"dynamic_{b1}_{grp_op}"


def _stable_int(*parts):
    raw = "|".join(str(part) for part in parts)
    return int(hashlib.sha256(raw.encode("utf-8")).hexdigest()[:12], 16)


def _verified_field_pool(field_catalogue, region, universe, delay):
    pool = []
    for field in field_catalogue.get("fields", []):
        if not isinstance(field, dict) or not field.get("id"):
            continue
        if not field_matches_profile(field, region, universe, delay):
            continue
        valid = False
        for observation in field.get("compatibility", []) or []:
            if not isinstance(observation, dict):
                continue
            if (
                observation.get("region") == region
                and observation.get("universe") == universe
                and observation.get("delay") == delay
                and str(observation.get("evidence") or "").strip()
                and str(observation.get("evidence")).strip().lower()
                not in UNVERIFIED_EVIDENCE
            ):
                valid = True
                break
        if valid:
            pool.append(field)
    pool.sort(key=lambda item: str(item.get("id")))
    return pool


def _existing_expression_fingerprints(conn):
    fingerprints = set()
    for record in list_experiments(conn):
        value = record.get("expression_fingerprint")
        if value:
            fingerprints.add(str(value))
        # Also suppress legacy rows that only stored a simulation fingerprint.
        if not value and record.get("expression"):
            from brain_research.expression_intelligence.validator import (
                expression_fingerprint,
            )

            fingerprints.add(expression_fingerprint(record["expression"]))
    return fingerprints


def _existing_candidate_fingerprints(conn):
    values = set()
    for record in list_experiments(conn):
        if record.get("fingerprint"):
            values.add(str(record["fingerprint"]))
    for job in list_jobs(conn):
        if job.get("candidate_fingerprint"):
            values.add(str(job["candidate_fingerprint"]))
    return values


def _open_family_counts(conn):
    """Count queued and running candidates per idea family."""
    counts = defaultdict(int)
    for job in list_jobs(conn):
        if job["status"] not in ("completed", "failed"):
            experiment = get_experiment(conn, job["experiment_id"])
            counts[experiment_family(experiment)] += 1
    return counts


def _select_field_tuple(pool, count, offset, step):
    if len(pool) < count:
        return None
    selected = []
    index = offset % len(pool)
    attempts = 0
    while len(selected) < count and attempts < len(pool) * 2:
        candidate = pool[(index + attempts * step) % len(pool)]
        if candidate.get("id") not in {item.get("id") for item in selected}:
            selected.append(candidate)
        attempts += 1
    if len(selected) < count:
        return None
    return selected


def _family_fields(fields, family, region, universe, delay):
    if family.get("key") == "cross_category":
        categories = defaultdict(list)
        subcategories = defaultdict(list)
        for field in fields:
            categories[str(field.get("category") or "")].append(field)
            subcategories[str(field.get("subcategory") or "")].append(field)
        if len(categories) >= 2:
            ordered = sorted(
                (cat for cat in categories if cat),
                key=lambda cat: (_stable_int(cat, "cross_category") % 997, cat),
            )
            return [
                field for cat in ordered for field in categories[cat]
            ], "category"
        if len(subcategories) >= 2:
            ordered = sorted(
                (sub for sub in subcategories if sub),
                key=lambda sub: (_stable_int(sub, "cross_category") % 997, sub),
            )
            return [
                field for sub in ordered for field in subcategories[sub]
            ], "subcategory"
        return [], None

    matched = _candidate_fields(
        fields,
        family.get("keywords") or [],
        region,
        universe,
        delay,
    )
    return [item["field"] for item in matched], "keywords"


def _choose_fields(pool, count, offset, step, cross_diversity=None):
    if cross_diversity and len(pool) >= count:
        # Pick one field from each of the first `count` distinct groups.
        groups = []
        seen = set()
        for field in pool:
            key = field.get(cross_diversity)
            if key and key not in seen:
                groups.append([f for f in pool if f.get(cross_diversity) == key])
                seen.add(key)
            if len(groups) >= count:
                break
        if len(groups) >= count:
            selected = []
            for group in groups[:count]:
                selected.append(group[offset % len(group)])
            if len({f.get("id") for f in selected}) == count:
                return selected
    return _select_field_tuple(pool, count, offset, step)


def generate_candidates(
    conn,
    config,
    *,
    field_catalogue,
    operator_index,
    regional_report,
    policy,
    feedback=None,
    cycle_index=0,
    limit=4,
    queued_buffer=None,
):
    """Generate, validate, record, and enqueue new 2/3-field candidates.

    Only fields with verified compatibility for the exact configuration are
    used. Existing expression fingerprints are never repeated. No network
    calls are made.
    """
    if limit <= 0:
        return {
            "generated_at": utc_now(),
            "cycle_index": cycle_index,
            "candidates_created": 0,
            "candidates_enqueued": 0,
            "candidate_experiments": [],
            "skipped": {},
            "configurations": [],
        }

    allowed_counts = {
        int(item)
        for item in getattr(
            policy, "allowed_distinct_field_counts", (2, 3)
        )
    }
    allowed_counts = {item for item in allowed_counts if item in (2, 3)}
    if not allowed_counts:
        allowed_counts = {2, 3}

    existing_expression_fps = _existing_expression_fingerprints(conn)
    existing_candidate_fps = _existing_candidate_fingerprints(conn)
    operator_names = operator_index.names()
    plan = build_sync_plan(regional_report)

    # Order configurations by feedback evidence, with deterministic rotation
    # across cycles so every verified region gets scheduled fairly.
    feedback = feedback or {}
    config_scores = {
        key: entry
        for key, entry in (feedback.get("by_configuration") or {}).items()
        if isinstance(entry, dict)
    }

    def config_rank(target):
        key = f"{target['region']}/{target['universe']}/D{target['delay']}"
        entry = config_scores.get(key) or {}
        score = 0.0
        if entry.get("avg_sharpe") is not None:
            score += float(entry["avg_sharpe"])
        if entry.get("avg_fitness") is not None:
            score += float(entry["avg_fitness"])
        if entry.get("qualifying"):
            score += 2.0
        rotation = _stable_int(
            config.get("autonomous", {}).get("seed", 20270101),
            cycle_index,
            key,
        )
        return (-score, rotation % 100000, key)

    ordered_plan = sorted(plan, key=config_rank)
    # Rotate start each cycle among top-ranked configs while preserving score.
    if ordered_plan:
        shift = (
            cycle_index
            * int(config.get("autonomous", {}).get("candidates_per_cycle", 4))
        ) % len(ordered_plan)
        ordered_plan = ordered_plan[shift:] + ordered_plan[:shift]

    skipped = defaultdict(int)
    configuration_stats = []
    created_experiments = []
    queued_jobs = []
    candidates_created = 0
    candidates_enqueued = 0
    family_counts = defaultdict(int)
    field_count_distribution = defaultdict(int)
    failed_field_sets = set(feedback.get("failed_field_sets") or [])

    # Refills usually ask for one candidate at a time, so the limit has to
    # cover what is already queued or running, not just this call.
    family_limit = int(
        config.get("autonomous", {}).get("max_open_candidates_per_family", 2)
    )
    open_families = _open_family_counts(conn)

    def family_is_full(key):
        count = open_families.get(key, 0) + family_counts.get(key, 0)
        return 0 < family_limit <= count

    seed = int(config.get("autonomous", {}).get("seed", 20270101))
    default_decay = int(
        (config.get("alpha_generation") or {}).get("default_decay", 5)
    )
    if default_decay not in PARAMETER_ROTATIONS["decay"]:
        PARAMETER_ROTATIONS["decay"] = sorted(
            set(PARAMETER_ROTATIONS["decay"]) | {default_decay}
        )

    # Feedback-guided parameter ordering (keeps untried options exploring).
    ranked_decays = rank_generation_options(
        feedback, PARAMETER_ROTATIONS["decay"], "by_decay"
    )
    ranked_neutralizations = rank_generation_options(
        feedback, PARAMETER_ROTATIONS["neutralization"], "by_neutralization"
    )
    family_feedback = (feedback.get("by_family") or {})

    for target in ordered_plan:
        if candidates_created >= limit:
            break
        region = target.get("region")
        universe = target.get("universe")
        delay = int(target.get("delay", 1))
        config_key = f"{region}/{universe}/D{delay}"
        fields = _verified_field_pool(
            field_catalogue, region, universe, delay
        )
        entry = {
            "configuration": config_key,
            "verified_field_count": len(fields),
            "generated": 0,
            "status": "ready" if fields else "no_verified_fields",
            "reasons": [],
        }
        if not fields:
            skipped["configuration_without_verified_fields"] += 1
            configuration_stats.append(entry)
            continue

        # Combine base priority with actual observed family feedback.
        def _family_sort_key(fam):
            entry = family_feedback.get(str(fam.get("key"))) or {}
            fb_score = 0.0
            if entry.get("avg_sharpe") is not None:
                fb_score += float(entry["avg_sharpe"]) * 10.0
            if entry.get("avg_fitness") is not None:
                fb_score += float(entry["avg_fitness"]) * 5.0
            if entry.get("qualifying"):
                fb_score += 20.0
            return (
                -(int(fam.get("priority_base", 0)) + fb_score),
                _stable_int(seed, cycle_index, fam.get("key")) % 997,
            )

        rotated_families = sorted(HYPOTHESIS_FAMILIES, key=_family_sort_key)

        for family in rotated_families:
            if candidates_created >= limit:
                break
            if family_is_full(family.get("key")):
                skipped["family_limit_reached"] += 1
                continue
            templates = available_templates(
                family.get("template_family"), operator_names
            )
            templates = [
                template
                for template in templates
                if int(template.get("field_count", 2)) in allowed_counts
            ]
            if not templates:
                empty_reason = "no_available_template_for_field_counts"
                if empty_reason not in entry["reasons"]:
                    entry["reasons"].append(empty_reason)
                skipped[empty_reason] += 1
                continue

            pool, diversity = _family_fields(
                fields, family, region, universe, delay
            )
            if not pool:
                reason = "no_verified_fields_matching_family"
                if reason not in entry["reasons"]:
                    entry["reasons"].append(reason)
                skipped[reason] += 1
                continue

            template_rotation = _stable_int(
                seed, cycle_index, family.get("key")
            ) % len(templates)
            ordered_templates = (
                templates[template_rotation:]
                + templates[:template_rotation]
            )

            for template in ordered_templates:
                if candidates_created >= limit or family_is_full(
                    family.get("key")
                ):
                    break
                field_count = int(template.get("field_count", 2))
                if field_count not in allowed_counts:
                    skipped["field_count_not_allowed"] += 1
                    continue
                if len(pool) < field_count:
                    skipped["insufficient_fields"] += 1
                    continue

                generated_for_template = False
                attempts = 24
                base = _stable_int(
                    seed, cycle_index, config_key, family.get("key"),
                    template.get("name"),
                )
                for attempt in range(attempts):
                    if candidates_created >= limit:
                        break
                    offset = (base + attempt * 7) % max(1, len(pool))
                    step = 3 + ((base + attempt) % max(1, len(pool) - 1))
                    selected_fields = _choose_fields(
                        pool,
                        field_count,
                        offset,
                        step,
                        cross_diversity=diversity,
                    )
                    if not selected_fields:
                        continue
                    field_ids = []
                    for field in selected_fields:
                        fid = str(field.get("id"))
                        if fid not in field_ids:
                            field_ids.append(fid)
                    if len(field_ids) != field_count:
                        continue
                    field_set_key = "|".join(sorted(field_ids))
                    if (
                        attempt < attempts - 8
                        and field_set_key in failed_field_sets
                    ):
                        # Prefer untried field combinations before revisiting
                        # sets with zero qualifying results so far.
                        skipped["deprioritized_failed_field_set"] += 1
                        continue

                    variation = _stable_int(
                        seed, cycle_index, config_key, family.get("key"),
                        template.get("name"), attempt,
                    )
                    params = {
                        "d": PARAMETER_ROTATIONS["d"][
                            variation % len(PARAMETER_ROTATIONS["d"])
                        ],
                        "window": PARAMETER_ROTATIONS["window"][
                            (variation // 5) % len(PARAMETER_ROTATIONS["window"])
                        ],
                    }
                    terms = [
                        field_term(field, operator_names)
                        for field in selected_fields
                    ]
                    required_operators = list(
                        template.get("required_operators") or []
                    )
                    if terms != field_ids:
                        required_operators.append("vec_avg")
                    expression = render_template(
                        template,
                        field_a=terms[0] if len(terms) > 0 else None,
                        field_b=terms[1] if len(terms) > 1 else None,
                        field_c=terms[2] if len(terms) > 2 else None,
                        **params,
                    )
                    validation = validate_expression(
                        expression,
                        field_catalogue,
                        operator_index,
                        field_count_rule="2_or_3",
                        max_operators=getattr(policy, "max_operators", 8),
                    )
                    if not validation.get("valid"):
                        skipped["expression_validation_failed"] += 1
                        continue
                    expr_fp = validation.get("fingerprint")
                    if expr_fp in existing_expression_fps:
                        skipped["duplicate_expression_fingerprint"] += 1
                        continue
                    if int(validation.get("distinct_field_count", 0)) not in (
                        allowed_counts
                    ):
                        skipped["field_count_not_allowed"] += 1
                        continue

                    decay = ranked_decays[
                        (variation // 17) % len(ranked_decays)
                    ]
                    neutralization = ranked_neutralizations[
                        (variation // 31) % len(ranked_neutralizations)
                    ]
                    fb_priority = candidate_priority_from_feedback(
                        feedback,
                        region,
                        len(field_ids),
                        decay,
                        neutralization=neutralization,
                        family_key=family.get("key"),
                        operator_combo="+".join(
                            sorted(set(required_operators))
                        ),
                    )
                    hypothesis = {
                        "hypothesis_id": "H-AUTO-"
                        + hashlib.sha256(
                            f"{config_key}|{family.get('key')}|{expr_fp}".encode(
                                "utf-8"
                            )
                        ).hexdigest()[:10],
                        "title": (
                            f"{family.get('label')}: {', '.join(field_ids)}"
                        ),
                        "economic_rationale": family.get("rationale"),
                        "required_fields": field_ids,
                        "required_operators": required_operators,
                        "dataset_ids": sorted({
                            str(field.get("dataset_id"))
                            for field in selected_fields
                            if field.get("dataset_id")
                        }),
                        "region": region,
                        "universe": universe,
                        "delay": delay,
                        "decay_proposal": decay,
                        "neutralization_proposal": neutralization,
                        "candidate_expression": expression,
                        "research_priority": {
                            "score": round(
                                min(
                                    1.0,
                                    0.5 * (float(family.get("priority_base", 0)) / 100.0)
                                    + 0.5 * fb_priority,
                                ),
                                4,
                            ),
                            "label": "feedback_and_metadata_priority",
                        },
                        "template": {
                            "name": template.get("name"),
                            "description": template.get("description"),
                            "expression_template": template.get(
                                "expression_template"
                            ),
                        },
                    }
                    candidate = build_candidate(
                        hypothesis,
                        field_catalogue,
                        operator_index,
                        field_count_rule="2_or_3",
                        require_verified_compatibility=True,
                        max_operators=getattr(policy, "max_operators", 8),
                    )
                    if candidate["status"] != "validated":
                        skipped["candidate_validation_failed"] += 1
                        continue
                    if candidate["fingerprint"] in existing_candidate_fps:
                        skipped["duplicate_candidate_fingerprint"] += 1
                        continue
                    if (
                        candidate["expression_fingerprint"]
                        in existing_expression_fps
                    ):
                        skipped["duplicate_expression_fingerprint"] += 1
                        continue

                    experiment_id = add_experiment(
                        conn,
                        candidate["fingerprint"],
                        candidate["expression"],
                        candidate["hypothesis_title"]
                        or candidate["hypothesis_id"],
                        candidate["settings"]["region"],
                        candidate["settings"],
                        status="validated",
                        hypothesis_id=candidate["hypothesis_id"],
                        universe=candidate["settings"].get("universe"),
                        delay=candidate["settings"].get("delay"),
                        decay=candidate["settings"].get("decay"),
                        neutralization=candidate["settings"].get(
                            "neutralization"
                        ),
                        expression_fingerprint=candidate[
                            "expression_fingerprint"
                        ],
                        dataset_ids=candidate["datasets"],
                        field_ids=candidate["fields"],
                        operator_ids=candidate["operators"],
                        validation_status=candidate["validation_status"],
                        validation_errors=candidate["validation_errors"],
                        rejection_reason=candidate["rejection_reason"],
                        simulation_status="not_submitted",
                        source_catalogue_version=str(
                            field_catalogue.get("generated_at")
                            or "unknown"
                        ),
                        research_rationale=candidate["rationale"],
                        notes=(
                            f"Autonomous cycle {cycle_index}; family "
                            f"{family.get('key')}; template "
                            f"{template.get('name')}; parameters={params}; "
                            f"decay={decay}; neutralization={neutralization}"
                        ),
                    )
                    existing_candidate_fps.add(candidate["fingerprint"])
                    existing_expression_fps.add(
                        candidate["expression_fingerprint"]
                    )
                    candidates_created += 1
                    family_counts[family.get("key")] += 1
                    field_count_distribution[int(validation.get("distinct_field_count", field_count))] += 1
                    entry["generated"] += 1
                    created_experiments.append(experiment_id)
                    add_event(
                        conn,
                        experiment_id,
                        "autonomous_candidate_generated",
                        {
                            "cycle_index": cycle_index,
                            "family": family.get("key"),
                            "template": template.get("name"),
                            "parameters": params,
                            "decay": decay,
                            "neutralization": neutralization,
                        },
                    )

                    try:
                        job = enqueue_experiment(
                            conn,
                            experiment_id,
                            policy,
                            field_catalogue,
                            operator_index,
                            regional_report=regional_report,
                        )
                        queued_jobs.append(job["id"])
                        candidates_enqueued += 1
                    except QueueRejectionError as exc:
                        skipped["queue_rejection"] += 1
                        add_event(
                            conn,
                            experiment_id,
                            "autonomous_queue_rejected",
                            {"reason": str(exc)},
                        )
                    generated_for_template = True
                    break
                if generated_for_template:
                    continue

        # Dynamic AST-safe synthesis fallback: explores structurally varied
        # 2- and 3-field expressions beyond static templates when budget remains.
        if candidates_created < limit and len(fields) >= min(allowed_counts):
            dyn_counts = sorted(allowed_counts)
            for attempt in range(32):
                if candidates_created >= limit or family_is_full(
                    "dynamic_synthesis"
                ):
                    break
                variation = _stable_int(seed, cycle_index, config_key, "dynamic", attempt)
                field_count = dyn_counts[variation % len(dyn_counts)]
                if len(fields) < field_count:
                    continue
                selected_fields = _select_field_tuple(
                    fields,
                    field_count,
                    variation % len(fields),
                    3 + (variation % max(1, len(fields) - 1)),
                )
                if not selected_fields:
                    continue
                field_ids = []
                for field in selected_fields:
                    fid = str(field.get("id"))
                    if fid not in field_ids:
                        field_ids.append(fid)
                if len(field_ids) != field_count:
                    continue
                field_set_key = "|".join(sorted(field_ids))
                if attempt < 24 and field_set_key in failed_field_sets:
                    skipped["deprioritized_failed_field_set"] += 1
                    continue
                params = {
                    "d": PARAMETER_ROTATIONS["d"][variation % len(PARAMETER_ROTATIONS["d"])],
                    "window": PARAMETER_ROTATIONS["window"][(variation // 5) % len(PARAMETER_ROTATIONS["window"])],
                }
                group = PARAMETER_ROTATIONS["group"][(variation // 7) % len(PARAMETER_ROTATIONS["group"])]
                terms = [
                    field_term(field, operator_names)
                    for field in selected_fields
                ]
                synthesized = synthesize_dynamic_expression(
                    terms,
                    operator_names,
                    variation=variation,
                    d=params["d"],
                    window=params["window"],
                    group=group,
                )
                if synthesized is None:
                    break
                expression, used_ops, dyn_name = synthesized
                if terms != field_ids:
                    used_ops = [*used_ops, "vec_avg"]
                validation = validate_expression(
                    expression,
                    field_catalogue,
                    operator_index,
                    field_count_rule="2_or_3",
                    max_operators=getattr(policy, "max_operators", 8),
                )
                if not validation.get("valid"):
                    skipped["dynamic_validation_failed"] += 1
                    continue
                expr_fp = validation.get("fingerprint")
                if expr_fp in existing_expression_fps:
                    skipped["duplicate_expression_fingerprint"] += 1
                    continue
                if int(validation.get("distinct_field_count", 0)) not in allowed_counts:
                    skipped["field_count_not_allowed"] += 1
                    continue
                decay = ranked_decays[(variation // 17) % len(ranked_decays)]
                neutralization = ranked_neutralizations[(variation // 31) % len(ranked_neutralizations)]
                fb_priority = candidate_priority_from_feedback(
                    feedback,
                    region,
                    len(field_ids),
                    decay,
                    neutralization=neutralization,
                    family_key="dynamic_synthesis",
                    operator_combo="+".join(sorted(set(used_ops))),
                )
                hypothesis = {
                    "hypothesis_id": "H-DYN-" + hashlib.sha256(f"{config_key}|{expr_fp}".encode("utf-8")).hexdigest()[:10],
                    "title": f"Dynamic synthesis ({dyn_name}): {', '.join(field_ids)}",
                    "economic_rationale": (
                        f"Evidence-guided dynamic multi-field combination ({dyn_name}) "
                        f"testing interaction/composite structure across verified fields {', '.join(field_ids)}."
                    ),
                    "required_fields": field_ids,
                    "required_operators": used_ops,
                    "dataset_ids": sorted({
                        str(field.get("dataset_id"))
                        for field in selected_fields
                        if field.get("dataset_id")
                    }),
                    "region": region,
                    "universe": universe,
                    "delay": delay,
                    "decay_proposal": decay,
                    "neutralization_proposal": neutralization,
                    "candidate_expression": expression,
                    "research_priority": {"score": round(fb_priority, 4), "label": "dynamic_feedback_priority"},
                    "template": {"name": dyn_name, "description": "AST-validated dynamic synthesis"},
                }
                candidate = build_candidate(
                    hypothesis,
                    field_catalogue,
                    operator_index,
                    field_count_rule="2_or_3",
                    require_verified_compatibility=True,
                    max_operators=getattr(policy, "max_operators", 8),
                )
                if candidate["status"] != "validated":
                    skipped["candidate_validation_failed"] += 1
                    continue
                if candidate["fingerprint"] in existing_candidate_fps or candidate["expression_fingerprint"] in existing_expression_fps:
                    skipped["duplicate_candidate_fingerprint"] += 1
                    continue
                experiment_id = add_experiment(
                    conn,
                    candidate["fingerprint"],
                    candidate["expression"],
                    candidate["hypothesis_title"] or candidate["hypothesis_id"],
                    candidate["settings"]["region"],
                    candidate["settings"],
                    status="validated",
                    hypothesis_id=candidate["hypothesis_id"],
                    universe=candidate["settings"].get("universe"),
                    delay=candidate["settings"].get("delay"),
                    decay=candidate["settings"].get("decay"),
                    neutralization=candidate["settings"].get("neutralization"),
                    expression_fingerprint=candidate["expression_fingerprint"],
                    dataset_ids=candidate["datasets"],
                    field_ids=candidate["fields"],
                    operator_ids=candidate["operators"],
                    validation_status=candidate["validation_status"],
                    validation_errors=candidate["validation_errors"],
                    rejection_reason=candidate["rejection_reason"],
                    simulation_status="not_submitted",
                    source_catalogue_version=str(field_catalogue.get("generated_at") or "unknown"),
                    research_rationale=candidate["rationale"],
                    notes=(
                        f"Autonomous cycle {cycle_index}; family dynamic_synthesis; "
                        f"template {dyn_name}; parameters={params}; decay={decay}; "
                        f"neutralization={neutralization}"
                    ),
                )
                existing_candidate_fps.add(candidate["fingerprint"])
                existing_expression_fps.add(candidate["expression_fingerprint"])
                candidates_created += 1
                family_counts["dynamic_synthesis"] += 1
                field_count_distribution[int(validation.get("distinct_field_count", field_count))] += 1
                entry["generated"] += 1
                created_experiments.append(experiment_id)
                add_event(conn, experiment_id, "autonomous_candidate_generated", {
                    "cycle_index": cycle_index,
                    "family": "dynamic_synthesis",
                    "template": dyn_name,
                    "parameters": params,
                    "group": group,
                    "decay": decay,
                    "neutralization": neutralization,
                })
                try:
                    job = enqueue_experiment(
                        conn, experiment_id, policy, field_catalogue, operator_index, regional_report=regional_report
                    )
                    queued_jobs.append(job["id"])
                    candidates_enqueued += 1
                except QueueRejectionError as exc:
                    skipped["queue_rejection"] += 1
                    add_event(conn, experiment_id, "autonomous_queue_rejected", {"reason": str(exc)})

        configuration_stats.append(entry)

    return {
        "generated_at": utc_now(),
        "cycle_index": cycle_index,
        "candidates_created": candidates_created,
        "candidates_enqueued": candidates_enqueued,
        "candidate_experiments": created_experiments,
        "queued_jobs": queued_jobs,
        "skipped": dict(sorted(skipped.items())),
        "family_counts": dict(sorted(family_counts.items())),
        "field_count_distribution": {
            str(key): value
            for key, value in sorted(field_count_distribution.items())
        },
        "configurations": configuration_stats,
        "evidence_basis": (
            "verified field compatibility for exact region/universe/delay; "
            "local catalogues and ledger only"
        ),
    }
