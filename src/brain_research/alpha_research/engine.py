"""Controlled alpha research preparation.

Generates validated expression candidates from hypotheses and records them
in the experiment ledger. Simulation submission is intentionally absent.
"""

from __future__ import annotations

from brain_research.expression_intelligence.validator import (
    expression_fingerprint,
    validate_expression,
)
from brain_research.fingerprint import simulation_fingerprint
from brain_research.ledger import (
    add_experiment,
    find_by_fingerprint,
    get_experiment,
    update_experiment_status,
)

DEFAULT_SETTINGS = {
    "language": "FASTEXPR",
    "instrumentType": "EQUITY",
}


def build_settings(hypothesis, overrides=None):
    settings = dict(DEFAULT_SETTINGS)
    settings.update({
        "region": hypothesis.get("region"),
        "universe": hypothesis.get("universe"),
        "delay": hypothesis.get("delay"),
        "decay": hypothesis.get("decay_proposal"),
        "neutralization": hypothesis.get("neutralization_proposal"),
    })

    if overrides:
        for key, value in overrides.items():
            if value is not None:
                settings[key] = value

    return settings


def _field_supports_config(field, settings):
    for observation in field.get("compatibility", []):
        if not isinstance(observation, dict):
            continue

        if (
            observation.get("region") == settings.get("region")
            and observation.get("universe") == settings.get("universe")
            and observation.get("delay") == settings.get("delay")
            and observation.get("evidence")
        ):
            return True

    return False


def build_candidate(
    hypothesis,
    field_catalogue,
    operator_index,
    settings_overrides=None,
    field_count_rule=None,
    require_verified_compatibility=False,
    max_operators=8,
):
    """Create a candidate record (not yet persisted) with validation.

    ``field_count_rule='2_or_3'`` enforces the Phase 2 strict distinct-field
    rule. ``require_verified_compatibility`` rejects placeholder evidence
    labels such as metadata_only when verifying fields.
    """
    settings = build_settings(hypothesis, settings_overrides)
    expression = hypothesis.get("candidate_expression")

    if not expression:
        raise ValueError(
            f"Hypothesis {hypothesis.get('hypothesis_id')} has no "
            "candidate_expression."
        )

    fields_by_id = {
        str(field.get("id")): field
        for field in field_catalogue.get("fields", [])
        if isinstance(field, dict) and field.get("id")
    }

    required_fields = list(hypothesis.get("required_fields", []))
    compatibility_errors = []
    missing_field_ids = []

    for field_id in required_fields:
        field = fields_by_id.get(field_id)

        if field is None:
            missing_field_ids.append(field_id)
            continue

        compatible = _field_supports_config(field, settings)
        if compatible and require_verified_compatibility:
            unverified = {
                "metadata_only", "category_metadata",
                "requested_unverified", "unverified", "inferred", "unknown",
            }
            valid_labels = [
                observation for observation in field.get("compatibility", [])
                if isinstance(observation, dict)
                and observation.get("region") == settings.get("region")
                and observation.get("universe") == settings.get("universe")
                and observation.get("delay") == settings.get("delay")
                and str(observation.get("evidence") or "").strip().lower()
                not in unverified
                and str(observation.get("evidence") or "").strip()
            ]
            compatible = bool(valid_labels)
        if not compatible:
            compatibility_errors.append({
                "code": "field_compatibility_not_verified",
                "message": (
                    f"Field {field_id!r} has no verified compatibility "
                    f"for {settings.get('region')} "
                    f"{settings.get('universe')} D{settings.get('delay')}."
                ),
            })

    required_operators = list(
        hypothesis.get("required_operators", [])
    )
    missing_operators = [
        name for name in required_operators
        if not operator_index.has(name)
    ]

    validation = validate_expression(
        expression,
        field_catalogue,
        operator_index,
        field_count_rule=field_count_rule,
        max_operators=max_operators,
    )

    errors = list(validation["errors"])

    for field_id in missing_field_ids:
        errors.append({
            "code": "missing_required_field",
            "message": (
                f"Required field {field_id!r} is not in the local "
                "field catalogue."
            ),
        })

    errors.extend(compatibility_errors)

    for name in missing_operators:
        errors.append({
            "code": "missing_required_operator",
            "message": (
                f"Required operator {name!r} is not in the local "
                "operator catalogue."
            ),
        })

    status = "validated" if not errors else "rejected"
    rejection_reason = None

    if errors:
        rejection_reason = "; ".join(
            error["message"] for error in errors[:5]
        )

    fingerprint = simulation_fingerprint(expression, settings)

    return {
        "hypothesis_id": hypothesis.get("hypothesis_id"),
        "hypothesis_title": hypothesis.get("title"),
        "expression": expression,
        "settings": dict(settings),
        "fingerprint": fingerprint,
        "expression_fingerprint": validation["fingerprint"],
        "status": status,
        "rejection_reason": rejection_reason,
        "validation_status": "valid" if validation["valid"] else "invalid",
        "validation_result": "valid" if not errors else "invalid",
        "validation_errors": errors,
        "operator_count": validation.get("operator_count"),
        "max_operators": validation.get("max_operators"),
        "operator_limit_compliant": validation.get("operator_limit_compliant"),
        "canonical_ast_fingerprint": validation.get("canonical_ast_fingerprint"),
        "distinct_field_count": validation.get("distinct_field_count"),
        "field_count_rule": validation.get("field_count_rule"),
        "field_count_compliant": validation.get("field_count_compliant"),
        "warning_count": len(validation["warnings"]),
        "datasets": list(hypothesis.get("dataset_ids", [])),
        "fields": required_fields,
        "operators": required_operators,
        "rationale": hypothesis.get("economic_rationale"),
        "research_priority": hypothesis.get("research_priority"),
        "template_name": (
            hypothesis.get("template") or {}
        ).get("name"),
        "simulation_status": "not_submitted",
        "candidate_expression_fingerprint": (
            expression_fingerprint(expression)
        ),
    }


def prepare_candidates(
    conn,
    hypotheses_report,
    field_catalogue,
    operator_index,
    hypothesis_id=None,
    family_key=None,
    limit=None,
    settings_overrides=None,
    field_count_rule=None,
    require_verified_compatibility=False,
    allowed_field_counts=None,
    max_operators=8,
):
    """Prepare and record candidates for selected hypotheses.

    Existing experiment records with the same fingerprint are reused and
    never overwritten. Simulation submission is never performed.
    """
    hypotheses = list(hypotheses_report.get("hypotheses", []))

    if hypothesis_id:
        hypotheses = [
            item for item in hypotheses
            if item.get("hypothesis_id") == hypothesis_id
        ]

    if family_key:
        hypotheses = [
            item for item in hypotheses
            if item.get("family_key") == family_key
        ]

    hypotheses.sort(
        key=lambda item: (
            -float(
                (item.get("research_priority") or {}).get("score", 0)
            ),
            str(item.get("hypothesis_id")),
        )
    )

    if limit is not None:
        hypotheses = hypotheses[:limit]

    allowed_counts = None
    if allowed_field_counts is not None:
        allowed_counts = {int(item) for item in allowed_field_counts}
        if not allowed_counts or not allowed_counts.issubset({2, 3}):
            raise ValueError(
                "allowed_field_counts may contain only 2 and 3."
            )

    results = []
    created_count = 0
    validated_count = 0
    rejected_count = 0
    skipped_by_field_count = 0

    for hypothesis in hypotheses:
        candidate = build_candidate(
            hypothesis,
            field_catalogue,
            operator_index,
            settings_overrides=settings_overrides,
            field_count_rule=field_count_rule,
            require_verified_compatibility=require_verified_compatibility,
            max_operators=max_operators,
        )
        if (
            allowed_counts is not None
            and candidate.get("distinct_field_count") not in allowed_counts
        ):
            skipped_by_field_count += 1
            continue

        existing = find_by_fingerprint(conn, candidate["fingerprint"])
        created = existing is None

        experiment_id = add_experiment(
            conn,
            candidate["fingerprint"],
            candidate["expression"],
            candidate["hypothesis_title"]
            or candidate["hypothesis_id"]
            or "hypothesis",
            candidate["settings"]["region"],
            candidate["settings"],
            status=candidate["status"],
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
            source_catalogue_version=str(
                field_catalogue.get("generated_at") or "unknown"
            ),
            research_rationale=candidate["rationale"],
            notes=(
                f"Prepared from {candidate['hypothesis_id']} "
                f"template={candidate['template_name']}"
            ),
        )

        if created:
            created_count += 1
        if candidate["status"] == "validated":
            validated_count += 1
        else:
            rejected_count += 1

        record = get_experiment(conn, experiment_id)

        results.append({
            "experiment_id": experiment_id,
            "hypothesis_id": candidate["hypothesis_id"],
            "fingerprint": candidate["fingerprint"],
            "expression": candidate["expression"],
            "status": record["status"] if record else candidate["status"],
            "simulation_status": (
                record["simulation_status"]
                if record else "not_submitted"
            ),
            "created": created,
            "validation_status": candidate["validation_status"],
            "validation_result": candidate["validation_result"],
            "operator_count": candidate["operator_count"],
            "max_operators": candidate["max_operators"],
            "distinct_field_count": candidate["distinct_field_count"],
            "field_ids": candidate["fields"],
            "errors": candidate["validation_errors"],
            "rejection_reason": candidate["rejection_reason"],
        })

    return {
        "selected_hypotheses": len(hypotheses),
        "created_experiments": created_count,
        "validated_candidates": validated_count,
        "rejected_candidates": rejected_count,
        "skipped_by_field_count": skipped_by_field_count,
        "simulation_submitted": False,
        "results": results,
    }


def mark_ready_for_review(conn, experiment_id, reviewer):
    """Human-only transition from validated to ready_for_review."""
    if not isinstance(reviewer, str) or not reviewer.strip():
        raise ValueError("Human reviewer identity is required.")

    record = get_experiment(conn, experiment_id)

    if record is None:
        raise ValueError(f"Experiment {experiment_id} not found.")

    if record["status"] != "validated":
        raise ValueError(
            "Only validated candidates can be marked ready_for_review."
        )

    return update_experiment_status(
        conn,
        experiment_id,
        "ready_for_review",
        authorized_by=reviewer.strip(),
    )
