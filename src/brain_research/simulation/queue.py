"""Simulation queue: validation, limits, persistence, pause/resume.

Queueing performs no network calls and does not require simulation mode to be
enabled. Every queued candidate is re-validated before a submission attempt.
"""

from __future__ import annotations

import json
import re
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
    update_experiment_simulation_info,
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

# Job released because it never reached a final state (see monitor.py).
STALLED_ERROR_CODE = "stalled"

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


def _fields_by_id(field_catalogue):
    return {
        str(field.get("id")): field
        for field in (field_catalogue or {}).get("fields", [])
        if isinstance(field, dict) and field.get("id")
    }


UNVERIFIED_EVIDENCE_LABELS = {
    "",
    "metadata_only",
    "category_metadata",
    "requested_unverified",
    "unverified",
    "inferred",
    "unknown",
}


def field_supports_config(field, settings, *, verified_only=False):
    """Return True only when compatibility evidence exists.

    ``verified_only`` rejects placeholder/metadata-only evidence labels so
    Phase 2 policies never treat unverified annotations as API evidence.
    """
    if not isinstance(field, dict) or not isinstance(settings, dict):
        return False

    for observation in field.get("compatibility", []):
        if not isinstance(observation, dict):
            continue
        if (
            observation.get("region") == settings.get("region")
            and observation.get("universe") == settings.get("universe")
            and observation.get("delay") == settings.get("delay")
        ):
            evidence = str(observation.get("evidence") or "").strip().lower()
            if not evidence:
                continue
            if verified_only and evidence in UNVERIFIED_EVIDENCE_LABELS:
                continue
            return True
    return False


def configuration_supports_settings(settings, regional_report=None):
    """Check that region/universe/delay has explicit verified evidence.

    Uses the saved regional intelligence report when present and otherwise
    derives the local evidence map from catalogues. Returns ``(bool, notes)``.
    """
    if not isinstance(settings, dict):
        return False, ["Simulation settings must be a mapping."]
    region = settings.get("region")
    universe = settings.get("universe")
    delay = settings.get("delay")
    if not region or not universe or delay is None:
        return False, ["region, universe and delay are required."]

    if regional_report is None:
        from brain_research import regional_intelligence

        regional_report = (
            regional_intelligence.load_regional_intelligence()
            or regional_intelligence.build_local_regional_intelligence()
        )

    region_entry = (regional_report.get("regions") or {}).get(region)
    if not region_entry:
        return False, [f"Region {region} has no recorded regional evidence."]
    if region_entry.get("status") != "verified":
        return False, [
            f"Region {region} is {region_entry.get('status')}, not verified."
        ]
    universe_entry = (region_entry.get("universes") or {}).get(universe)
    if not universe_entry:
        return False, [
            f"Universe {universe} has no verified evidence for {region}."
        ]
    delays = universe_entry.get("delays") or region_entry.get("delays") or []
    if delay not in delays:
        return False, [
            f"Delay {delay} has no verified evidence for "
            f"{region} {universe} (observed delays: {delays})."
        ]
    return True, []


def validate_candidate_for_simulation(
    record,
    policy,
    field_catalogue,
    operator_index,
    regional_report=None,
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
        max_ops = (
            int(getattr(policy, "max_operators", 8))
            if getattr(policy, "enforce_operator_limit", True)
            else None
        )
        validation = validate_expression(
            expression,
            field_catalogue or {},
            operator_index,
            field_count_rule=(
                "2_or_3" if policy.require_two_or_three_fields else None
            ),
            max_operators=max_ops,
        )
        if policy.require_validated_expression and not validation["valid"]:
            for item in validation["errors"]:
                errors.append({
                    "code": item.get("code", "expression_invalid"),
                    "message": item.get("message", "Invalid expression."),
                })
        elif not validation["valid"]:
            # Even when the policy relaxes recorded validation, unknown
            # fields/operators and complexity-rule violations never submit.
            for item in validation["errors"]:
                if item.get("code") in (
                    "unknown_field",
                    "unknown_operator",
                    "syntax_error",
                    "unsupported_operator",
                    "operator_limit_exceeded",
                    "insufficient_distinct_fields",
                    "too_many_distinct_fields",
                ):
                    errors.append({
                        "code": item.get("code"),
                        "message": item.get("message"),
                    })
        warnings.extend(validation.get("warnings", []))

    # 3. Field compatibility evidence and verified configuration.
    verified_only = bool(policy.require_verified_fields)
    if policy.require_compatible_fields or verified_only:
        catalogue_fields = _fields_by_id(field_catalogue)
        if isinstance(validation, dict) and validation.get("valid"):
            used_fields = list(validation.get("fields", []))
        else:
            used_fields = [
                str(field_id) for field_id in (record.get("field_ids") or [])
            ]
        for field_id in used_fields:
            field = catalogue_fields.get(str(field_id))
            if field is None:
                errors.append({
                    "code": "unknown_field",
                    "message": (
                        f"Field {field_id!r} is not in the local field "
                        "catalogue."
                    ),
                })
            elif not field_supports_config(
                field, settings, verified_only=verified_only
            ):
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

    if policy.require_compatible_configuration:
        supported, notes = configuration_supports_settings(
            settings, regional_report=regional_report
        )
        if not supported:
            errors.append({
                "code": "unverified_configuration",
                "message": (
                    "Simulation configuration is not verified: "
                    + "; ".join(notes)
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
            # The test period changes what BRAIN reports, not the candidate, so
            # it stays out of the fingerprint.
            if policy.test_period and isinstance(settings, dict):
                settings = {"testPeriod": policy.test_period, **settings}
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
    regional_report=None,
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
        record,
        policy,
        field_catalogue,
        operator_index,
        regional_report=regional_report,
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
            if (
                policy.prevent_duplicate_active_jobs
                and existing["status"] in ACTIVE_JOB_STATUSES
            ):
                raise DuplicateCandidateError(
                    "Candidate fingerprint already has an active "
                    f"simulation job (job {existing['id']}, "
                    f"status {existing['status']})."
                )
            raise DuplicateCandidateError(
                "Candidate fingerprint is already queued or submitted "
                f"(job {existing['id']}, status {existing['status']})."
            )
    elif policy.prevent_duplicate_active_jobs:
        active = conn.execute(
            "SELECT id, status FROM simulation_jobs "
            "WHERE candidate_fingerprint = ? AND status IN "
            "('submitting', 'submitted', 'running', 'ambiguous')",
            (fingerprint,),
        ).fetchone()
        if active is not None:
            raise DuplicateCandidateError(
                "Candidate fingerprint already has an active simulation "
                f"job (job {active['id']}, status {active['status']})."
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


def reconcile_job(
    conn, job_id, *, simulation_id=None, not_accepted=False, abandon=False
):
    """Apply a human decision to an ambiguous or stalled job (no network).

    Exactly one resolution is required:

    * ``simulation_id``: BRAIN accepted it; resume polling that simulation.
    * ``not_accepted``: BRAIN never received it; return it to the queue.
    * ``abandon``: give up on it; it is never resubmitted.

    A stalled job was accepted, so only polling its own simulation can resume.
    """
    if sum((simulation_id is not None, not_accepted, abandon)) != 1:
        raise ValueError(
            "Choose exactly one of simulation_id, not_accepted or abandon."
        )
    job = get_job(conn, job_id)
    if job is None:
        raise ValueError(f"Simulation job {job_id} not found.")

    stalled = (
        job["status"] == "failed" and job["error_code"] == STALLED_ERROR_CODE
    )
    if job["status"] != "ambiguous" and not stalled:
        raise ValueError(
            f"Job {job_id} is {job['status']!r}; only ambiguous or stalled "
            "jobs can be reconciled."
        )
    if stalled and simulation_id != job["simulation_id"]:
        raise ValueError(
            f"Job {job_id} stalled after BRAIN accepted it; it can only "
            f"resume as simulation {job['simulation_id']}."
        )

    cleared = {
        "completed_at": None,
        "error_code": None,
        "error_message": None,
        "last_poll_error": None,
        "last_polled_at": None,
        "last_poll_metadata_json": None,
    }
    if simulation_id is not None:
        if not re.fullmatch(r"[A-Za-z0-9_-]+", simulation_id):
            raise ValueError(f"Invalid simulation id: {simulation_id!r}.")
        other = conn.execute(
            "SELECT id FROM simulation_jobs WHERE simulation_id = ? "
            "AND id != ?",
            (simulation_id, job_id),
        ).fetchone()
        if other is not None:
            raise ValueError(
                f"Simulation {simulation_id} already belongs to job "
                f"{other['id']}."
            )
        resolution, experiment_status = "accepted", "submitted"
        updates = {
            **cleared,
            "status": "submitted",
            "simulation_id": simulation_id,
            "submitted_at": (
                job["submitted_at"]
                or job["request_metadata"].get("submission_attempted_at")
                or utc_now()
            ),
        }
    elif not_accepted:
        resolution, experiment_status = "not_accepted", "not_submitted"
        updates = {**cleared, "status": "queued", "submitted_at": None}
    else:
        resolution, experiment_status = "abandoned", "failed"
        updates = {
            "status": "failed",
            "completed_at": utc_now(),
            "error_code": "abandoned",
        }

    update_experiment_simulation_info(
        conn, job["experiment_id"], simulation_status=experiment_status
    )
    add_event(
        conn,
        job["experiment_id"],
        "simulation_reconciled",
        {
            "job_id": job_id,
            "resolution": resolution,
            "previous_status": job["status"],
            "previous_error_code": job["error_code"],
            "simulation_id": simulation_id,
        },
    )
    return update_job(conn, job_id, **updates)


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
        "max_submissions_per_batch": policy.max_submissions_per_batch,
        "max_concurrent_simulations": policy.max_concurrent_simulations,
    }


def check_submission_limits(
    conn,
    policy,
    *,
    run_submitted=0,
    batch_submitted=None,
    additional=1,
    now=None,
):
    """Raise SubmissionLimitError when a conservative limit is reached."""
    usage = submission_usage(conn, policy, now=now)

    if batch_submitted is not None:
        if batch_submitted + additional > policy.max_submissions_per_batch:
            raise SubmissionLimitError(
                f"Per-batch submission limit reached "
                f"({policy.max_submissions_per_batch})."
            )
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


def concurrency_evidence(conn, policy):
    """Return non-network evidence of the configured concurrency guard."""
    active_rows = conn.execute(
        "SELECT id, experiment_id, status, candidate_fingerprint "
        "FROM simulation_jobs WHERE status IN "
        "('submitting', 'submitted', 'running', 'ambiguous') ORDER BY id"
    ).fetchall()
    active = [dict(row) for row in active_rows]
    limit = policy.max_concurrent_simulations
    return {
        "configured_max_concurrent_simulations": limit,
        "active_job_count": len(active),
        "active_jobs": active,
        "limit_reached": len(active) >= limit,
        "remaining_capacity": max(0, limit - len(active)),
        "max_submissions_per_run": policy.max_submissions_per_run,
        "max_submissions_per_batch": policy.max_submissions_per_batch,
        "max_submissions_per_day": policy.max_submissions_per_day,
        "enforcement": (
            "check_submission_limits counts active jobs with statuses "
            "submitting/submitted/running/ambiguous and rejects requests "
            "that would exceed max_concurrent_simulations"
        ),
    }
