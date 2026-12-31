"""Simulation queue: validation, limits, persistence, pause/resume.

Queueing performs no network calls and does not require simulation mode to be
enabled. Every queued candidate is re-validated before a submission attempt.
"""

from __future__ import annotations

import json
from datetime import datetime, timezone

from brain_research.brain_api import (
    build_simulation_payload,
    validate_simulation_payload,
)
from brain_research.expression_intelligence.validator import (
    validate_expression,
)
from brain_research.fingerprint import simulation_fingerprint
from brain_research.ledger import (
    add_event,
    get_experiment,
    get_state,
    set_state,
    utc_now,
)
from brain_research.simulation.exceptions import (
    DuplicateCandidateError,
    QueueRejectionError,
    SimulationPolicyError,
    SubmissionLimitError,
)

VALIDATED_EXPERIMENT_STATUSES = {
    "validated",
    "ready_for_review",
    "simulation_authorized",
    "VALIDATED",
}

SUBMITTED_SIMULATION_STATUSES = {
    "submitted",
    "running",
    "completed",
    "failed",
    "ambiguous",
}

ACTIVE_JOB_STATUSES = ("submitting", "submitted", "running", "ambiguous")

QUEUE_PAUSED_KEY = "simulation_queue_paused"
QUEUE_PAUSE_REASON_KEY = "simulation_queue_pause_reason"

_JOB_JSON_FIELDS = (
    ("request_payload_json", "request_payload", None),
    ("request_metadata_json", "request_metadata", {}),
    ("response_metadata_json", "response_metadata", {}),
    ("last_poll_metadata_json", "last_poll_metadata", {}),
)


def _job_row_to_dict(row):
    if row is None:
        return None
    item = dict(row)
    for source, target, fallback in _JOB_JSON_FIELDS:
        if source in item:
            raw = item.get(source)
            try:
                item[target] = json.loads(raw) if raw else fallback
            except (TypeError, ValueError):
                item[target] = fallback
    return item


def field_supports_config(field, settings):
    """Return True only when verified compatibility evidence exists."""
    if not isinstance(field, dict) or not isinstance(settings, dict):
        return False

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


def _fields_by_id(field_catalogue):
    return {
        str(field.get("id")): field
        for field in (field_catalogue or {}).get("fields", [])
        if isinstance(field, dict) and field.get("id")
    }


def validate_candidate_for_simulation(
    record,
    policy,
    field_catalogue,
    operator_index,
):
    """Validate an experiment record before queueing or submission.

    Returns a structured report; never modifies the experiment record.
    """
    errors = []
    warnings = []
    validation = None
    payload = None
    candidate_fingerprint = None

    if record is None:
        return {
            "valid": False,
            "errors": [{
                "code": "experiment_not_found",
                "message": "Experiment record was not found.",
            }],
            "warnings": [],
            "payload": None,
            "candidate_fingerprint": None,
            "validation": None,
        }

    expression = record.get("expression")
    settings = record.get("settings")
    if not isinstance(settings, dict):
        try:
            settings = json.loads(record.get("settings_json") or "{}")
        except (TypeError, ValueError):
            settings = {}

    # 1. Experiment lifecycle / recorded validation.
    status = str(record.get("status") or "")
    if status not in VALIDATED_EXPERIMENT_STATUSES:
        errors.append({
            "code": "candidate_not_validated",
            "message": (
                f"Experiment {record.get('id')} status is {status!r}; "
                "a validated candidate is required."
            ),
        })

    if record.get("validation_status") != "valid":
        errors.append({
            "code": "candidate_validation_status",
            "message": (
                f"Experiment {record.get('id')} validation_status is "
                f"{record.get('validation_status')!r}; expected 'valid'."
            ),
        })

    already_submitted = record.get("simulation_status") in (
        SUBMITTED_SIMULATION_STATUSES
    ) or bool(record.get("alpha_id"))
    if already_submitted:
        errors.append({
            "code": "already_submitted",
            "message": (
                f"Experiment {record.get('id')} has already been submitted "
                "(simulation_status or alpha_id present)."
            ),
        })

    if not isinstance(expression, str) or not expression.strip():
        errors.append({
            "code": "invalid_expression",
            "message": "Experiment expression is empty or missing.",
        })

    # 2. Structural/expression validation against local catalogues.
    if isinstance(expression, str) and expression.strip():
        validation = validate_expression(
            expression, field_catalogue or {}, operator_index
        )
        if policy.require_validated_expression and not validation["valid"]:
            for item in validation["errors"]:
                errors.append({
                    "code": item.get("code", "expression_invalid"),
                    "message": item.get("message", "Invalid expression."),
                })
        elif not validation["valid"]:
            # Even when the policy relaxes recorded validation, unknown
            # fields/operators are never submitted blindly.
            for item in validation["errors"]:
                if item.get("code") in (
                    "unknown_field",
                    "unknown_operator",
                    "syntax_error",
                    "unsupported_operator",
                ):
                    errors.append({
                        "code": item.get("code"),
                        "message": item.get("message"),
                    })
        warnings.extend(validation.get("warnings", []))

    # 3. Field compatibility evidence.
    if isinstance(validation, dict) and validation.get("valid"):
        if policy.require_compatible_fields:
            catalogue_fields = _fields_by_id(field_catalogue)
            used_fields = list(validation.get("fields", []))
            for field_id in used_fields:
                field = catalogue_fields.get(field_id)
                if field is None:
                    errors.append({
                        "code": "unknown_field",
                        "message": (
                            f"Field {field_id!r} is not in the local field "
                            "catalogue."
                        ),
                    })
                elif not field_supports_config(field, settings):
                    errors.append({
                        "code": "incompatible_field",
                        "message": (
                            f"Field {field_id!r} has no verified "
                            "compatibility for "
                            f"{settings.get('region')} "
                            f"{settings.get('universe')} "
                            f"D{settings.get('delay')}."
                        ),
                    })
    else:
        catalogue_fields = _fields_by_id(field_catalogue)
        for field_id in (record.get("field_ids") or []):
            field = catalogue_fields.get(str(field_id))
            if field is None:
                errors.append({
                    "code": "unknown_field",
                    "message": (
                        f"Field {field_id!r} is not in the local field "
                        "catalogue."
                    ),
                })
            elif policy.require_compatible_fields and not field_supports_config(
                field, settings
            ):
                errors.append({
                    "code": "incompatible_field",
                    "message": (
                        f"Field {field_id!r} has no verified compatibility "
                        f"for {settings.get('region')} "
                        f"{settings.get('universe')} "
                        f"D{settings.get('delay')}."
                    ),
                })

    # 4. Fingerprint integrity and payload construction.
    if isinstance(expression, str) and expression.strip():
        candidate_fingerprint = simulation_fingerprint(expression, settings)
        stored_fingerprint = record.get("fingerprint")
        if stored_fingerprint and stored_fingerprint != candidate_fingerprint:
            errors.append({
                "code": "fingerprint_mismatch",
                "message": (
                    "Experiment fingerprint does not match its expression "
                    "and settings."
                ),
            })

        try:
            payload = build_simulation_payload(expression, settings)
            validate_simulation_payload(payload)
        except (SimulationPolicyError, ValueError) as exc:
            errors.append({
                "code": "invalid_simulation_payload",
                "message": str(exc),
            })
            payload = None

    return {
        "valid": len(errors) == 0,
        "errors": errors,
        "warnings": warnings,
        "payload": payload,
        "candidate_fingerprint": candidate_fingerprint,
        "validation": validation,
    }


def get_job(conn, job_id):
    row = conn.execute(
        "SELECT * FROM simulation_jobs WHERE id = ?", (job_id,)
    ).fetchone()
    return _job_row_to_dict(row)


def get_job_by_fingerprint(conn, candidate_fingerprint):
    row = conn.execute(
        "SELECT * FROM simulation_jobs WHERE candidate_fingerprint = ?",
        (candidate_fingerprint,),
    ).fetchone()
    return _job_row_to_dict(row)


def list_jobs(conn, status=None):
    if status:
        rows = conn.execute(
            "SELECT * FROM simulation_jobs WHERE status = ? ORDER BY id",
            (status,),
        ).fetchall()
    else:
        rows = conn.execute(
            "SELECT * FROM simulation_jobs ORDER BY id"
        ).fetchall()
    return [_job_row_to_dict(row) for row in rows]


def update_job(conn, job_id, **fields):
    """Update allowed job columns atomically and return the job row."""
    allowed = {
        "simulation_id",
        "location_url",
        "status",
        "request_payload_json",
        "request_metadata_json",
        "response_metadata_json",
        "last_poll_metadata_json",
        "poll_count",
        "last_poll_error",
        "submitted_at",
        "last_polled_at",
        "completed_at",
        "error_code",
        "error_message",
    }
    unknown = set(fields) - allowed
    if unknown:
        raise ValueError(
            "Unsupported simulation job field(s): "
            + ", ".join(sorted(unknown))
        )

    updates = []
    arguments = []
    for key, value in fields.items():
        if isinstance(value, (dict, list)):
            value = json.dumps(value, sort_keys=True)
        updates.append(f"{key} = ?")
        arguments.append(value)

    updates.append("updated_at = ?")
    arguments.append(utc_now())
    arguments.append(job_id)

    conn.execute(
        f"UPDATE simulation_jobs SET {', '.join(updates)} WHERE id = ?",
        arguments,
    )
    conn.commit()
    return get_job(conn, job_id)


def enqueue_experiment(
    conn,
    experiment_id,
    policy,
    field_catalogue,
    operator_index,
):
    """Validate a ledger experiment and add it to the local queue.

    No network calls are made. Policy enabled/dry-run flags do not block
    preparation. Duplicate candidate fingerprints are rejected.
    """
    record = get_experiment(conn, experiment_id)
    if record is None:
        raise QueueRejectionError(
            f"Experiment {experiment_id} not found."
        )

    report = validate_candidate_for_simulation(
        record, policy, field_catalogue, operator_index
    )
    if not report["valid"]:
        messages = "; ".join(
            item.get("message", str(item))
            for item in report["errors"]
        )
        raise QueueRejectionError(
            f"Experiment {experiment_id} cannot be queued: {messages}"
        )

    fingerprint = report["candidate_fingerprint"]

    if policy.require_unique_fingerprint:
        existing = get_job_by_fingerprint(conn, fingerprint)
        if existing is not None:
            raise DuplicateCandidateError(
                "Candidate fingerprint is already queued or submitted "
                f"(job {existing['id']}, status {existing['status']})."
            )

    existing_for_experiment = conn.execute(
        "SELECT id, status FROM simulation_jobs WHERE experiment_id = ? "
        "ORDER BY id LIMIT 1",
        (experiment_id,),
    ).fetchone()
    if existing_for_experiment is not None:
        raise DuplicateCandidateError(
            f"Experiment {experiment_id} already has simulation job "
            f"{existing_for_experiment['id']} "
            f"({existing_for_experiment['status']})."
        )

    now = utc_now()
    request_metadata = {
        "prepared_by": "simulation_queue",
        "policy_enabled_at_queue": policy.enabled,
        "policy_dry_run_at_queue": policy.dry_run,
        "submitted": False,
    }
    try:
        cursor = conn.execute(
            "INSERT INTO simulation_jobs ("
            "experiment_id, candidate_fingerprint, status, "
            "request_payload_json, request_metadata_json, "
            "poll_count, created_at, updated_at"
            ") VALUES (?, ?, 'queued', ?, ?, 0, ?, ?)",
            (
                experiment_id,
                fingerprint,
                json.dumps(report["payload"], sort_keys=True),
                json.dumps(request_metadata, sort_keys=True),
                now,
                now,
            ),
        )
        conn.commit()
    except Exception as exc:
        conn.rollback()
        raise DuplicateCandidateError(
            "Candidate fingerprint is already queued or submitted."
        ) from exc

    job_id = cursor.lastrowid
    add_event(
        conn,
        experiment_id,
        "simulation_queued",
        {
            "job_id": job_id,
            "candidate_fingerprint": fingerprint,
            "status": "queued",
            "submitted": False,
        },
    )
    return get_job(conn, job_id)


def submission_usage(conn, policy, now=None):
    """Return counts used by submission limit checks."""
    timestamp = now or utc_now()
    day = timestamp[:10]
    daily = conn.execute(
        "SELECT COUNT(*) AS count FROM simulation_jobs "
        "WHERE submitted_at IS NOT NULL AND substr(submitted_at, 1, 10) = ?",
        (day,),
    ).fetchone()["count"]
    active = conn.execute(
        "SELECT COUNT(*) AS count FROM simulation_jobs "
        "WHERE status IN ('submitting', 'submitted', 'running', 'ambiguous')"
    ).fetchone()["count"]
    return {
        "date_utc": day,
        "submissions_today": daily,
        "active_jobs": active,
        "max_submissions_per_day": policy.max_submissions_per_day,
        "max_submissions_per_run": policy.max_submissions_per_run,
        "max_concurrent_simulations": policy.max_concurrent_simulations,
    }


def check_submission_limits(
    conn,
    policy,
    *,
    run_submitted=0,
    additional=1,
    now=None,
):
    """Raise SubmissionLimitError when a conservative limit is reached."""
    usage = submission_usage(conn, policy, now=now)

    if run_submitted + additional > policy.max_submissions_per_run:
        raise SubmissionLimitError(
            f"Per-run submission limit reached "
            f"({policy.max_submissions_per_run})."
        )
    if (
        usage["submissions_today"] + additional
        > policy.max_submissions_per_day
    ):
        raise SubmissionLimitError(
            f"Daily submission limit reached "
            f"({policy.max_submissions_per_day})."
        )
    if (
        usage["active_jobs"] + additional
        > policy.max_concurrent_simulations
    ):
        raise SubmissionLimitError(
            f"Concurrent simulation limit reached "
            f"({policy.max_concurrent_simulations})."
        )
    return usage


def pause_queue(conn, reason=None):
    set_state(conn, QUEUE_PAUSED_KEY, "true")
    if reason:
        set_state(conn, QUEUE_PAUSE_REASON_KEY, reason)
    return True


def resume_queue(conn):
    set_state(conn, QUEUE_PAUSED_KEY, "false")
    set_state(conn, QUEUE_PAUSE_REASON_KEY, "")
    return False


def is_queue_paused(conn):
    value = get_state(conn, QUEUE_PAUSED_KEY, "false")
    return str(value).strip().lower() in {"1", "true", "yes", "on"}


def queue_pause_reason(conn):
    return get_state(conn, QUEUE_PAUSE_REASON_KEY, "") or None


def job_payload(job):
    if not isinstance(job, dict):
        return None
    if isinstance(job.get("request_payload"), dict):
        return job["request_payload"]
    raw = job.get("request_payload_json")
    try:
        return json.loads(raw) if raw else None
    except (TypeError, ValueError):
        return None
