"""Conservative simulation monitoring and result ingestion.

Polling uses ``GET /simulations/<id>`` honoring ``Retry-After``, then reads
alpha metrics via ``GET /alphas/<id>`` when the simulation reaches a terminal
success state. Metrics are never fabricated: unavailable values stay ``None``
and are recorded in ``missing_metrics``.
"""

from __future__ import annotations

import time
from datetime import datetime

from brain_research.ledger import (
    add_event,
    get_events,
    get_experiment,
    update_experiment_simulation_info,
    utc_now,
)
from brain_research.simulation.exceptions import (
    AlphaDetailsUnavailableError,
    AuthenticationExpiredError,
    MalformedResponseError,
    PollingNetworkError,
    RateLimitError,
    SimulationTimeoutError,
)
from brain_research.simulation.queue import (
    STALLED_ERROR_CODE,
    get_job,
    update_job,
)
from brain_research.simulation.results import (
    CORRELATION_KEYS,
    METRIC_KEYS,
    evaluate_performance,
    extract_alpha_metrics,
    get_result_for_job,
    simulation_error_message,
    store_simulation_result,
)

TERMINAL_SUCCESS_STATUSES = {"COMPLETE", "WARNING"}
TERMINAL_FAILURE_STATUSES = {
    "CANCELLED",
    "TIMEOUT",
    "ERROR",
    "FAIL",
}
PENDING_JOB_STATUSES = ("submitted", "running")


def _utc_now():
    return utc_now()


def _empty_metrics():
    metrics = {key: None for key in METRIC_KEYS}
    for key in CORRELATION_KEYS:
        metrics[key] = None
    return metrics


def _candidate_context(conn, job):
    """Return expression/settings context for the result record."""
    payload = job.get("request_payload")
    settings = {}
    expression = None
    if isinstance(payload, dict):
        expression = payload.get("regular")
        if isinstance(payload.get("settings"), dict):
            settings = payload["settings"]

    if not expression:
        record = get_experiment(conn, job.get("experiment_id"))
        if record is not None:
            expression = record.get("expression")
            if not settings and isinstance(record.get("settings"), dict):
                settings = record["settings"]

    return {
        "expression": expression,
        "region": settings.get("region"),
        "universe": settings.get("universe"),
        "delay": settings.get("delay"),
        "decay": settings.get("decay"),
        "neutralization": settings.get("neutralization"),
    }


def extract_alpha_id(simulation_body):
    """Extract the alpha id from a terminal simulation response body."""
    if not isinstance(simulation_body, dict):
        return None
    alpha = simulation_body.get("alpha")
    if isinstance(alpha, str) and alpha.strip():
        return alpha.strip()
    if isinstance(alpha, dict):
        value = alpha.get("id")
        if isinstance(value, str) and value.strip():
            return value.strip()
    return None


def _poll_metadata(sim_result, now, extra=None):
    meta = {
        "polled_at": now,
        "simulation_status": sim_result.get("status"),
        "progress": sim_result.get("progress"),
        "response_metadata": sim_result.get("response_metadata") or {},
    }
    if extra:
        meta.update(extra)
    return meta


def _close_job(conn, job, result, filters):
    """Propagate a stored result to the experiment, event log and job.

    Every step is safe to repeat and the job row is closed last, so an
    interrupted run leaves the job pending and the next poll finishes it.
    """
    failed = result["classification"] == "ERROR"
    details = {
        "job_id": job["id"],
        "simulation_id": job.get("simulation_id"),
        "simulation_status": result.get("simulation_status"),
        "classification": result["classification"],
    }
    if failed:
        event_type = "simulation_failed"
        details["error_message"] = result.get("error_message")
        update_experiment_simulation_info(
            conn, job["experiment_id"], simulation_status="error"
        )
    else:
        event_type = "simulation_completed"
        metrics = result.get("metrics") or {}
        evaluation = evaluate_performance(metrics, filters)
        details.update({
            "alpha_id": result.get("alpha_id"),
            "available_metrics": result.get("available_metrics") or [],
            "missing_metrics": result.get("missing_metrics") or [],
            "metrics": metrics,
            "passed_targets": evaluation["passed_targets"],
            "failed_targets": evaluation["failed_targets"],
            "unavailable_metrics": evaluation["unavailable_metrics"],
        })
        update_experiment_simulation_info(
            conn,
            job["experiment_id"],
            simulation_status=result["classification"].lower(),
            simulation_metrics=metrics,
            alpha_id=result.get("alpha_id"),
        )

    already_logged = any(
        event["event_type"] == event_type
        and event["details"].get("job_id") == job["id"]
        for event in get_events(conn, job["experiment_id"])
    )
    if not already_logged:
        add_event(conn, job["experiment_id"], event_type, details)

    status = "failed" if failed else "completed"
    update_job(
        conn,
        job["id"],
        status=status,
        completed_at=result.get("completion_at"),
        error_code=(
            str(result.get("simulation_status") or "error").lower()
            if failed else None
        ),
        error_message=result.get("error_message") if failed else None,
        last_poll_error=None,
    )
    return {"status": status, "result": get_result_for_job(conn, job["id"])}


def _finalize_failure(
    conn,
    job,
    simulation_status,
    simulation_body,
    error_message,
    policy,
    filters,
    now,
    response_metadata,
):
    metrics = _empty_metrics()
    available = []
    missing = list(metrics.keys())
    context = _candidate_context(conn, job)

    stored = store_simulation_result(
        conn,
        job_id=job["id"],
        experiment_id=job["experiment_id"],
        simulation_id=job.get("simulation_id"),
        alpha_id=None,
        simulation_status=simulation_status,
        classification="ERROR",
        expression=context["expression"],
        region=context["region"],
        universe=context["universe"],
        delay=context["delay"],
        decay=context["decay"],
        neutralization=context["neutralization"],
        metrics=metrics,
        available_metrics=available,
        missing_metrics=missing,
        self_correlation=None,
        production_correlation=None,
        error_message=error_message,
        submission_at=job.get("submitted_at"),
        completion_at=now,
        raw_simulation=simulation_body,
        raw_alpha=None,
        response_metadata=response_metadata or {},
    )
    return _close_job(conn, job, stored, filters)


def _finalize_success(
    conn,
    job,
    sim_result,
    alpha_result,
    policy,
    filters,
    now,
):
    body = sim_result.get("body") or {}
    alpha_id = extract_alpha_id(body)
    alpha_body = (alpha_result or {}).get("body") or {}
    extracted = extract_alpha_metrics(alpha_body)
    classification = evaluate_performance(
        extracted["metrics"], filters
    )["classification"]
    metrics = extracted["metrics"]

    response_metadata = {
        "simulation": sim_result.get("response_metadata") or {},
        "alpha": (alpha_result or {}).get("response_metadata") or {},
    }
    context = _candidate_context(conn, job)

    stored = store_simulation_result(
        conn,
        job_id=job["id"],
        experiment_id=job["experiment_id"],
        simulation_id=job.get("simulation_id"),
        alpha_id=alpha_id,
        simulation_status=sim_result.get("status"),
        classification=classification,
        expression=context["expression"],
        region=context["region"],
        universe=context["universe"],
        delay=context["delay"],
        decay=context["decay"],
        neutralization=context["neutralization"],
        metrics=metrics,
        available_metrics=extracted["available_metrics"],
        missing_metrics=extracted["missing_metrics"],
        self_correlation=metrics.get("self_correlation"),
        production_correlation=metrics.get("production_correlation"),
        error_message=None,
        submission_at=job.get("submitted_at"),
        completion_at=now,
        raw_simulation=body,
        raw_alpha=alpha_body,
        response_metadata=response_metadata,
    )
    return _close_job(conn, job, stored, filters)


def _record_poll_error(conn, job, exc, now):
    current = get_job(conn, job["id"]) or job
    metadata = dict(current.get("last_poll_metadata") or {})
    metadata["last_error"] = {
        "type": type(exc).__name__,
        "status_code": (getattr(exc, "metadata", None) or {}).get(
            "status_code"
        ),
        "at": now,
    }
    update_job(
        conn,
        job["id"],
        last_poll_error=f"{type(exc).__name__}: {exc}",
        last_poll_metadata_json=metadata,
        last_polled_at=now,
    )


def _platform_answered(job):
    """Return True when the last poll got a real answer about this job.

    Connection failures, 429, auth errors and 5xx say nothing about the job.
    """
    metadata = job.get("last_poll_metadata") or {}
    error = metadata.get("last_error")
    if error is not None:
        code = error.get("status_code")
    else:
        code = (metadata.get("response_metadata") or {}).get(
            "status_code", 200
        )
    return isinstance(code, int) and (
        code == 200 or (400 <= code < 500 and code not in (401, 403, 429))
    )


def release_stalled_jobs(conn, max_runtime_seconds, now=None):
    """Free slots held by jobs still unfinished after ``max_runtime_seconds``.

    A job is released only if BRAIN answered a poll made after its deadline,
    so downtime or an outage never discards a simulation that has finished.
    No result is recorded and nothing is resubmitted. ``reconcile_job`` can
    resume polling a released job.
    """
    timestamp = now or _utc_now()
    released = []
    if not max_runtime_seconds or max_runtime_seconds <= 0:
        return released

    for job in pending_jobs(conn):
        if not job.get("submitted_at") or not job.get("last_polled_at"):
            continue
        runtime = (
            datetime.fromisoformat(job["last_polled_at"])
            - datetime.fromisoformat(job["submitted_at"])
        ).total_seconds()
        if (
            runtime <= max_runtime_seconds
            or not _platform_answered(job)
            or get_result_for_job(conn, job["id"]) is not None
        ):
            continue

        message = (
            f"No final state {int(runtime)}s after submission "
            f"(limit {int(max_runtime_seconds)}s); slot released without a "
            "result."
        )
        update_experiment_simulation_info(
            conn, job["experiment_id"], simulation_status="failed"
        )
        add_event(
            conn,
            job["experiment_id"],
            "simulation_stalled",
            {
                "job_id": job["id"],
                "simulation_id": job.get("simulation_id"),
                "runtime_seconds": int(runtime),
                "last_poll_error": job.get("last_poll_error"),
            },
        )
        update_job(
            conn,
            job["id"],
            status="failed",
            completed_at=timestamp,
            error_code=STALLED_ERROR_CODE,
            error_message=message,
        )
        released.append(job["id"])
    return released


def poll_once(conn, job_or_id, adapter, policy, filters, now=None):
    """Poll one pending simulation job once and ingest terminal results.

    Completed/failed jobs return their existing immutable result without any
    adapter call, preventing duplicate result ingestion.
    """
    timestamp = now or _utc_now()
    job_id = job_or_id["id"] if isinstance(job_or_id, dict) else job_or_id
    job = get_job(conn, job_id)
    if job is None:
        raise ValueError(f"Simulation job {job_id} not found.")

    status = job["status"]
    if status in ("completed", "failed"):
        return {
            "status": status,
            "result": get_result_for_job(conn, job["id"]),
            "terminal": True,
            "already_terminal": True,
            "network_calls": False,
        }
    if status == "ambiguous":
        return {
            "status": "ambiguous",
            "terminal": False,
            "requires_review": True,
            "message": (
                "Submission state is ambiguous. Verify acceptance on the "
                "platform; automatic polling/resubmission is disabled."
            ),
            "network_calls": False,
        }
    if status == "queued":
        return {
            "status": "queued",
            "terminal": False,
            "network_calls": False,
        }
    if status not in PENDING_JOB_STATUSES:
        return {
            "status": status,
            "terminal": False,
            "network_calls": False,
        }

    existing = get_result_for_job(conn, job["id"])
    if existing is not None:
        # A previous run stopped between storing the result and closing the
        # job. Finish that now, otherwise the job holds its slot forever.
        outcome = _close_job(conn, job, existing, filters)
        outcome["terminal"] = True
        outcome["network_calls"] = False
        return outcome

    location = job.get("location_url") or job.get("simulation_id")
    if not location:
        raise MalformedResponseError(
            "Job has neither location_url nor simulation_id for polling."
        )

    try:
        sim_result = adapter.get_simulation(location)
    except RateLimitError as exc:
        _record_poll_error(conn, job, exc, timestamp)
        raise
    except AuthenticationExpiredError as exc:
        _record_poll_error(conn, job, exc, timestamp)
        raise
    except (PollingNetworkError, MalformedResponseError) as exc:
        _record_poll_error(conn, job, exc, timestamp)
        raise

    poll_count = int(job.get("poll_count") or 0) + 1
    sim_status = str(sim_result.get("status") or "").upper()

    if sim_result.get("terminal"):
        if sim_status in TERMINAL_SUCCESS_STATUSES:
            body = sim_result.get("body") or {}
            alpha_id = extract_alpha_id(body)
            if not alpha_id:
                error = simulation_error_message(
                    "COMPLETE", {"message": "Missing alpha id in terminal response."}
                )
                update_job(
                    conn,
                    job["id"],
                    poll_count=poll_count,
                    last_polled_at=timestamp,
                    last_poll_metadata_json=_poll_metadata(sim_result, timestamp),
                )
                return _finalize_failure(
                    conn,
                    job,
                    sim_status,
                    body,
                    error or "Terminal simulation response had no alpha id.",
                    policy,
                    filters,
                    timestamp,
                    sim_result.get("response_metadata"),
                )

            try:
                alpha_result = adapter.get_alpha(alpha_id)
            except AlphaDetailsUnavailableError as exc:
                update_job(
                    conn,
                    job["id"],
                    status="running",
                    poll_count=poll_count,
                    last_polled_at=timestamp,
                    last_poll_metadata_json=_poll_metadata(
                        sim_result, timestamp,
                        {"alpha_id": alpha_id,
                         "alpha_unavailable": str(exc)},
                    ),
                    last_poll_error=f"AlphaDetailsUnavailableError: {exc}",
                )
                return {
                    "status": "pending",
                    "terminal": False,
                    "retry_after": getattr(exc, "retry_after", None),
                    "alpha_id": alpha_id,
                    "network_calls": True,
                }
            except RateLimitError as exc:
                update_job(
                    conn,
                    job["id"],
                    poll_count=poll_count,
                    last_polled_at=timestamp,
                    last_poll_metadata_json=_poll_metadata(sim_result, timestamp),
                )
                _record_poll_error(conn, job, exc, timestamp)
                raise
            except AuthenticationExpiredError as exc:
                update_job(
                    conn,
                    job["id"],
                    poll_count=poll_count,
                    last_polled_at=timestamp,
                    last_poll_metadata_json=_poll_metadata(sim_result, timestamp),
                )
                _record_poll_error(conn, job, exc, timestamp)
                raise
            except (PollingNetworkError, MalformedResponseError) as exc:
                update_job(
                    conn,
                    job["id"],
                    poll_count=poll_count,
                    last_polled_at=timestamp,
                    last_poll_metadata_json=_poll_metadata(sim_result, timestamp),
                )
                _record_poll_error(conn, job, exc, timestamp)
                raise

            update_job(
                conn,
                job["id"],
                poll_count=poll_count,
                last_polled_at=timestamp,
                last_poll_metadata_json=_poll_metadata(
                    sim_result, timestamp, {"alpha_id": alpha_id}
                ),
            )
            job = get_job(conn, job["id"])
            outcome = _finalize_success(
                conn,
                job,
                sim_result,
                alpha_result,
                policy,
                filters,
                timestamp,
            )
            outcome["network_calls"] = True
            outcome["terminal"] = True
            return outcome

        if sim_status in TERMINAL_FAILURE_STATUSES:
            error_message = simulation_error_message(
                sim_status, sim_result.get("body")
            )
            update_job(
                conn,
                job["id"],
                poll_count=poll_count,
                last_polled_at=timestamp,
                last_poll_metadata_json=_poll_metadata(sim_result, timestamp),
            )
            outcome = _finalize_failure(
                conn,
                job,
                sim_status,
                sim_result.get("body") or {},
                error_message or f"Simulation ended with status {sim_status}.",
                policy,
                filters,
                timestamp,
                sim_result.get("response_metadata"),
            )
            outcome["network_calls"] = True
            outcome["terminal"] = True
            return outcome

        # Unknown terminal status: treat as failure but keep evidence.
        message = (
            f"Unrecognised terminal simulation status {sim_status!r}."
        )
        update_job(
            conn,
            job["id"],
            poll_count=poll_count,
            last_polled_at=timestamp,
            last_poll_metadata_json=_poll_metadata(sim_result, timestamp),
        )
        outcome = _finalize_failure(
            conn,
            job,
            sim_status or "UNKNOWN",
            sim_result.get("body") or {},
            message,
            policy,
            filters,
            timestamp,
            sim_result.get("response_metadata"),
        )
        outcome["network_calls"] = True
        outcome["terminal"] = True
        return outcome

    # Still running / waiting.
    update_job(
        conn,
        job["id"],
        status="running",
        poll_count=poll_count,
        last_polled_at=timestamp,
        last_poll_error=None,
        last_poll_metadata_json=_poll_metadata(sim_result, timestamp),
    )
    return {
        "status": "pending",
        "terminal": False,
        "retry_after": sim_result.get("retry_after"),
        "simulation_status": sim_result.get("status"),
        "progress": sim_result.get("progress"),
        "network_calls": True,
    }


def _resolve_delay(outcome, policy):
    retry_after = outcome.get("retry_after")
    if retry_after is not None:
        try:
            value = float(retry_after)
        except (TypeError, ValueError):
            value = policy.polling_interval_seconds
        return max(0.0, value)
    return max(0.0, float(policy.polling_interval_seconds))


def monitor_job(
    conn,
    job_id,
    adapter,
    policy,
    filters=None,
    *,
    sleep_fn=time.sleep,
    monotonic_fn=time.monotonic,
    max_wait_seconds=None,
    max_polls=None,
    once=False,
):
    """Poll one job until terminal, timeout, or one pass (``once=True``).

    Rate-limit, authentication and network errors propagate after being
    recorded on the job; the job is never marked failed due to transport
    errors and is never resubmitted.
    """
    wait_limit = (
        float(max_wait_seconds)
        if max_wait_seconds is not None
        else float(policy.max_wait_seconds)
    )

    start = monotonic_fn()
    polls = 0
    last_outcome = None

    while True:
        outcome = poll_once(conn, job_id, adapter, policy, filters)
        last_outcome = outcome
        polls += 1

        if outcome.get("terminal") or outcome.get("status") in (
            "completed",
            "failed",
            "ambiguous",
            "queued",
        ):
            outcome["polls_this_call"] = polls
            return outcome

        if once:
            outcome["polls_this_call"] = polls
            return outcome

        if max_polls is not None and polls >= max_polls:
            outcome = dict(outcome)
            outcome["polls_this_call"] = polls
            outcome["stopped_reason"] = "max_polls"
            return outcome

        elapsed = monotonic_fn() - start
        delay = _resolve_delay(outcome, policy)
        if elapsed + delay > wait_limit:
            raise SimulationTimeoutError(
                f"Simulation polling exceeded max_wait_seconds={wait_limit} "
                f"for job {job_id}."
            )

        sleep_fn(delay)

        if monotonic_fn() - start > wait_limit:
            raise SimulationTimeoutError(
                f"Simulation polling exceeded max_wait_seconds={wait_limit} "
                f"for job {job_id}."
            )


def pending_jobs(conn):
    """Return pending jobs, least recently polled first.

    A pass stops at the first polling error, so a fixed order would let one
    broken job keep every later job from ever being polled.
    """
    rows = conn.execute(
        "SELECT id FROM simulation_jobs WHERE status IN "
        "('submitted', 'running') "
        "ORDER BY COALESCE(last_polled_at, ''), id"
    ).fetchall()
    return [get_job(conn, row["id"]) for row in rows]


def monitor_jobs(
    conn,
    adapter,
    policy,
    filters=None,
    *,
    job_ids=None,
    once=False,
    sleep_fn=time.sleep,
    monotonic_fn=time.monotonic,
    max_wait_seconds=None,
    max_polls=None,
    max_jobs=None,
):
    """Monitor pending jobs sequentially.

    Auth expiry and rate limits stop the entire pass and propagate. A polling
    network error is recorded per job and stops the remaining pass so the
    user can inspect connectivity; jobs stay resumable.
    """
    if job_ids:
        jobs = [get_job(conn, job_id) for job_id in job_ids]
        jobs = [job for job in jobs if job is not None]
    else:
        jobs = pending_jobs(conn)

    if max_jobs is not None:
        jobs = jobs[:max_jobs]

    outcomes = []
    stopped_by = None

    for job in jobs:
        try:
            outcome = monitor_job(
                conn,
                job["id"],
                adapter,
                policy,
                filters,
                sleep_fn=sleep_fn,
                monotonic_fn=monotonic_fn,
                max_wait_seconds=max_wait_seconds,
                max_polls=max_polls,
                once=once,
            )
            outcomes.append({
                "job_id": job["id"],
                "experiment_id": job["experiment_id"],
                "status": outcome.get("status"),
                "terminal": bool(outcome.get("terminal")),
                "network_calls": outcome.get("network_calls", True),
                "result": outcome.get("result"),
                "retry_after": outcome.get("retry_after"),
                "polls_this_call": outcome.get("polls_this_call"),
                "stopped_reason": outcome.get("stopped_reason"),
                "requires_review": outcome.get("requires_review", False),
            })
        except (RateLimitError, AuthenticationExpiredError):
            raise
        except PollingNetworkError as exc:
            stopped_by = "network_error"
            outcomes.append({
                "job_id": job["id"],
                "experiment_id": job["experiment_id"],
                "status": "network_error",
                "terminal": False,
                "error": f"{type(exc).__name__}: {exc}",
                "network_calls": True,
            })
            break

    return {
        "jobs_checked": len(jobs),
        "outcomes": outcomes,
        "stopped_by": stopped_by,
        "network_calls": any(item.get("network_calls") for item in outcomes),
    }
