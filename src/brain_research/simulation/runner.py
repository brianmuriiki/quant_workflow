"""Guarded simulation submission runner.

Preparation, authorization, submission, monitoring and result ingestion are
separate steps. The runner never retries a POST: ambiguous failures leave the
job in an ``ambiguous`` state that requires human investigation. Live
submission requires the policy to be explicitly enabled and an explicit
``confirm_live=True`` call.
"""

from __future__ import annotations

import json

from brain_research.ledger import (
    add_event,
    get_experiment,
    update_experiment_simulation_info,
    utc_now,
)
from brain_research.simulation.exceptions import (
    ApiAdapterError,
    AmbiguousSubmissionError,
    AuthenticationExpiredError,
    LiveConfirmationRequired,
    QueueRejectionError,
    RateLimitError,
    SimulationError,
    SimulationPolicyError,
    SubmissionLimitError,
    SubmissionRejectedError,
)
from brain_research.simulation.queue import (
    check_submission_limits,
    get_job,
    is_queue_paused,
    list_jobs,
    queue_pause_reason,
    submission_usage,
    update_job,
    validate_candidate_for_simulation,
)


def build_live_adapter(policy=None, session=None, base_url=None):
    """Create a live adapter using an existing validated saved session.

    Never prints or returns cookies. If the saved session is missing or
    invalid, the user must run ``scripts/authenticate.py`` explicitly.
    """
    from brain_research.authentication import (
        get_base_url,
        load_saved_session,
        validate_session,
    )
    from brain_research.brain_api import BrainApiConfig, BrainSimulationAdapter

    if policy is not None:
        policy.require_live_submission_allowed()

    resolved_base = (base_url or get_base_url()).rstrip("/")

    if session is None:
        session = load_saved_session()
        if session is None:
            raise AuthenticationExpiredError(
                "No saved BRAIN session found. Run scripts/authenticate.py "
                "explicitly before live simulation."
            )
        if not validate_session(session, resolved_base):
            raise AuthenticationExpiredError(
                "Saved BRAIN session is not valid or has expired. "
                "Re-authenticate with scripts/authenticate.py."
            )

    return BrainSimulationAdapter(
        config=BrainApiConfig(base_url=resolved_base, dry_run=False),
        session=session,
    )


def _job_summary(job):
    return {
        "job_id": job["id"],
        "experiment_id": job["experiment_id"],
        "candidate_fingerprint": job["candidate_fingerprint"],
        "status": job["status"],
        "simulation_id": job.get("simulation_id"),
        "location_url": job.get("location_url"),
        "submitted_at": job.get("submitted_at"),
        "error_code": job.get("error_code"),
        "error_message": job.get("error_message"),
    }


def _preview(
    conn,
    policy,
    field_catalogue,
    operator_index,
    cap,
    regional_report=None,
):
    jobs = list_jobs(conn, status="queued")
    paused = is_queue_paused(conn)
    usage = submission_usage(conn, policy)
    plans = []

    batch_cap = min(
        cap, policy.max_submissions_per_run, policy.max_submissions_per_batch
    )
    for index, job in enumerate(jobs[:cap]):
        record = get_experiment(conn, job["experiment_id"])
        report = validate_candidate_for_simulation(
            record,
            policy,
            field_catalogue,
            operator_index,
            regional_report=regional_report,
        )
        reasons = []
        if paused:
            reasons.append("Simulation queue is paused.")
        if index >= batch_cap:
            reasons.append("Per-batch submission limit reached.")
        if usage["active_jobs"] + index >= policy.max_concurrent_simulations:
            reasons.append("Concurrent simulation limit reached.")
        if (
            usage["submissions_today"] + index
            >= policy.max_submissions_per_day
        ):
            reasons.append("Daily submission limit reached.")
        if not report["valid"]:
            reasons.append("Candidate validation failed.")
        if (
            job.get("candidate_fingerprint")
            != report.get("candidate_fingerprint")
        ):
            reasons.append("Queued fingerprint does not match candidate.")

        plans.append({
            "job_id": job["id"],
            "experiment_id": job["experiment_id"],
            "candidate_fingerprint": job["candidate_fingerprint"],
            "status": job["status"],
            "valid": report["valid"],
            "errors": report["errors"],
            "warnings": report["warnings"],
            "payload": report["payload"],
            "would_submit": not reasons,
            "blocking_reasons": reasons,
        })

    return {
        "mode": "dry_run",
        "network_calls": False,
        "submitted_count": 0,
        "submitted": [],
        "plans": plans,
        "queue_paused": paused,
        "queue_pause_reason": queue_pause_reason(conn),
        "limits": usage,
        "policy": {
            "enabled": policy.enabled,
            "dry_run": policy.dry_run,
            "allow_automatic_submission": policy.allow_automatic_submission,
        },
    }


def _mark_ambiguous(conn, job, exc, now):
    metadata = getattr(exc, "metadata", None) or {}
    response_meta = metadata.get("response_metadata") if isinstance(
        metadata, dict
    ) else None
    if response_meta is None and isinstance(metadata, dict):
        response_meta = metadata
    update_job(
        conn,
        job["id"],
        status="ambiguous",
        submitted_at=now,
        error_code="ambiguous_submission",
        error_message=str(exc),
        response_metadata_json=response_meta or {},
    )
    update_experiment_simulation_info(
        conn, job["experiment_id"], simulation_status="ambiguous"
    )
    add_event(
        conn,
        job["experiment_id"],
        "simulation_submission_ambiguous",
        {
            "job_id": job["id"],
            "error": str(exc),
            "submission_state": "SUBMISSION_UNKNOWN",
            "note": (
                "POST result is ambiguous (SUBMISSION_UNKNOWN). Do not "
                "automatically resubmit; verify acceptance with the "
                "platform first."
            ),
        },
    )
    updated = get_job(conn, job["id"])
    return updated


def _submit_one(conn, job, policy, adapter, payload, now):
    experiment_id = job["experiment_id"]
    existing_meta = job.get("request_metadata") or {}
    request_meta = dict(existing_meta) if isinstance(existing_meta, dict) else {}
    request_meta.update({
        "submission_attempted_at": now,
        "method": "POST",
        "path": "/simulations",
    })

    update_job(
        conn,
        job["id"],
        status="submitting",
        request_payload_json=payload,
        request_metadata_json=request_meta,
        error_code=None,
        error_message=None,
        last_poll_error=None,
    )
    add_event(
        conn,
        experiment_id,
        "simulation_submission_attempted",
        {"job_id": job["id"], "candidate_fingerprint": job["candidate_fingerprint"]},
    )

    try:
        result = adapter.create_simulation(payload)
    except AmbiguousSubmissionError as exc:
        updated = _mark_ambiguous(conn, job, exc, now)
        raise AmbiguousSubmissionError(
            str(exc),
            metadata={**getattr(exc, "metadata", {}), "job_id": job["id"]},
        ) from exc
    except RateLimitError as exc:
        update_job(
            conn,
            job["id"],
            status="queued",
            error_code="rate_limited",
            error_message=str(exc),
            response_metadata_json=getattr(exc, "metadata", {}) or {},
        )
        add_event(
            conn,
            experiment_id,
            "simulation_submission_stopped",
            {"job_id": job["id"], "reason": "rate_limited"},
        )
        raise
    except AuthenticationExpiredError as exc:
        update_job(
            conn,
            job["id"],
            status="queued",
            error_code="authentication_expired",
            error_message=str(exc),
            response_metadata_json=getattr(exc, "metadata", {}) or {},
        )
        add_event(
            conn,
            experiment_id,
            "simulation_submission_stopped",
            {"job_id": job["id"], "reason": "authentication_expired"},
        )
        raise
    except SubmissionRejectedError as exc:
        update_job(
            conn,
            job["id"],
            status="failed",
            completed_at=now,
            error_code="submission_rejected",
            error_message=str(exc),
            response_metadata_json=getattr(exc, "metadata", {}) or {},
        )
        update_experiment_simulation_info(
            conn, experiment_id, simulation_status="rejected_by_api"
        )
        add_event(
            conn,
            experiment_id,
            "simulation_submission_rejected",
            {
                "job_id": job["id"],
                "error": str(exc),
                "status_code": getattr(exc, "status_code", None),
                "validation_errors": getattr(exc, "validation_errors", None),
            },
        )
        raise
    except Exception as exc:
        # Any unexpected adapter failure may have happened after the request
        # reached the server. Never risk duplicate submissions.
        ambiguous = AmbiguousSubmissionError(
            f"Unexpected submission failure ({type(exc).__name__}); "
            "submission state is ambiguous.",
            metadata={"error_type": type(exc).__name__},
        )
        _mark_ambiguous(conn, job, ambiguous, now)
        raise ambiguous from exc

    if not isinstance(result, dict) or not result.get("accepted"):
        ambiguous = AmbiguousSubmissionError(
            "Adapter returned an unexpected submission result; "
            "submission state is ambiguous.",
            metadata={"result": result if isinstance(result, dict) else None},
        )
        _mark_ambiguous(conn, job, ambiguous, now)
        raise ambiguous

    response_metadata = result.get("response_metadata") or {}
    request_meta.update({
        "accepted_at": result.get("status_code"),
        "simulation_id": result.get("simulation_id"),
    })
    update_job(
        conn,
        job["id"],
        status="submitted",
        simulation_id=result.get("simulation_id"),
        location_url=result.get("location_url"),
        submitted_at=now,
        response_metadata_json=response_metadata,
        request_metadata_json=request_meta,
        error_code=None,
        error_message=None,
    )
    update_experiment_simulation_info(
        conn,
        experiment_id,
        simulation_status="submitted",
    )
    add_event(
        conn,
        experiment_id,
        "simulation_submitted",
        {
            "job_id": job["id"],
            "simulation_id": result.get("simulation_id"),
            "candidate_fingerprint": job["candidate_fingerprint"],
            "status_code": result.get("status_code"),
            "submitted_at": now,
        },
    )
    return get_job(conn, job["id"])


def _fair_order_jobs(conn, jobs):
    """Interleave queued jobs round-robin across regions."""
    buckets = {}
    for job in jobs:
        record = get_experiment(conn, job["experiment_id"]) or {}
        region = record.get("region") or "UNKNOWN"
        buckets.setdefault(region, []).append(job)
    ordered = []
    regions = sorted(buckets)
    while regions:
        next_regions = []
        for region in regions:
            bucket = buckets[region]
            if bucket:
                ordered.append(bucket.pop(0))
            if bucket:
                next_regions.append(region)
        regions = next_regions
    return ordered


def run_simulations(
    conn,
    policy,
    *,
    field_catalogue,
    operator_index,
    adapter=None,
    dry_run=False,
    max_submissions=None,
    confirm_live=False,
    regional_report=None,
    now=None,
    fair_scheduling=False,
):
    """Preview (dry-run) or submit queued candidates conservatively.

    * ``dry_run=True`` (or policy dry-run in preview mode) never touches the
      network and never mutates the queue.
    * Live submission requires ``policy.enabled=true``, ``dry_run=false``,
      ``allow_automatic_submission=true`` and ``confirm_live=True``.
    * A POST is attempted at most once per job. Any ambiguous failure stops
      the run and requires explicit follow-up.
    """
    if max_submissions is not None:
        if isinstance(max_submissions, bool) or not isinstance(
            max_submissions, int
        ):
            raise SimulationPolicyError("max_submissions must be an integer.")
        if max_submissions < 0:
            raise SimulationPolicyError(
                "max_submissions must be non-negative."
            )

    effective_cap = min(
        policy.max_submissions_per_run,
        policy.max_submissions_per_batch,
    )
    if max_submissions is not None:
        effective_cap = min(effective_cap, max_submissions)
    cap_reason = (
        "Per-batch submission limit reached."
        if policy.max_submissions_per_batch <= policy.max_submissions_per_run
        else "Per-run submission limit reached."
    )

    if dry_run:
        return _preview(
            conn,
            policy,
            field_catalogue,
            operator_index,
            effective_cap,
            regional_report=regional_report,
        )

    policy.require_live_submission_allowed()

    if not confirm_live:
        raise LiveConfirmationRequired(
            "Live simulation submission requires explicit confirmation "
            "(pass --confirm-live after reviewing the dry-run payload)."
        )

    if adapter is None:
        adapter = build_live_adapter(policy)

    timestamp = now or utc_now()
    usage = submission_usage(conn, policy, now=timestamp)

    if is_queue_paused(conn):
        return {
            "mode": "live",
            "network_calls": False,
            "submitted_count": 0,
            "submitted": [],
            "queue_paused": True,
            "queue_pause_reason": queue_pause_reason(conn),
            "stopped_reason": "Simulation queue is paused.",
            "limits": usage,
        }

    ambiguous_jobs = list_jobs(conn, status="ambiguous")
    if ambiguous_jobs:
        return {
            "mode": "live",
            "network_calls": False,
            "submitted_count": 0,
            "submitted": [],
            "stopped_reason": (
                "Unreconciled ambiguous simulation submission(s) exist; "
                "resolve them before any new submission."
            ),
            "ambiguous_job_ids": [job["id"] for job in ambiguous_jobs],
            "queue_paused": False,
            "limits": usage,
        }

    submitted = []
    submitted_count = 0
    stopped_reason = None

    jobs = list_jobs(conn, status="queued")
    if fair_scheduling:
        jobs = _fair_order_jobs(conn, jobs)
    for job in jobs:
        if submitted_count >= effective_cap:
            stopped_reason = cap_reason
            break
        if is_queue_paused(conn):
            stopped_reason = "Simulation queue is paused."
            break

        # Re-fetch in case state changed during the run.
        current = get_job(conn, job["id"])
        if current is None or current["status"] != "queued":
            continue

        record = get_experiment(conn, current["experiment_id"])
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
            update_job(
                conn,
                current["id"],
                status="failed",
                completed_at=timestamp,
                error_code="candidate_validation_failed",
                error_message=messages,
            )
            update_experiment_simulation_info(
                conn,
                current["experiment_id"],
                simulation_status="quarantined",
            )
            raise QueueRejectionError(
                f"Queued job {current['id']} candidate is no longer valid: "
                f"{messages}"
            )
        if (
            current.get("candidate_fingerprint")
            != report["candidate_fingerprint"]
        ):
            update_job(
                conn,
                current["id"],
                status="failed",
                completed_at=timestamp,
                error_code="fingerprint_mismatch",
                error_message=(
                    "Queued fingerprint does not match experiment candidate."
                ),
            )
            raise QueueRejectionError(
                f"Queued job {current['id']} fingerprint does not match "
                "the experiment candidate."
            )

        try:
            check_submission_limits(
                conn,
                policy,
                run_submitted=submitted_count,
                batch_submitted=submitted_count,
                additional=1,
                now=timestamp,
            )
        except SubmissionLimitError as exc:
            if submitted_count == 0:
                raise
            stopped_reason = str(exc)
            break

        updated = _submit_one(
            conn,
            current,
            policy,
            adapter,
            report["payload"],
            timestamp,
        )
        submitted.append(_job_summary(updated))
        submitted_count += 1

    if stopped_reason is None and submitted_count >= effective_cap:
        stopped_reason = cap_reason

    return {
        "mode": "live",
        "network_calls": submitted_count > 0 or getattr(
            adapter, "request_log", None
        ) not in (None, []),
        "submitted_count": submitted_count,
        "submitted": submitted,
        "stopped_reason": stopped_reason,
        "queue_paused": False,
        "limits": submission_usage(conn, policy, now=timestamp),
    }
