"""Persistent autonomous research orchestrator.

The orchestrator is deliberately composed from the existing queue, runner,
monitor, qualification, feedback, and generation modules. It persists all
state so it can be stopped, resumed after a crash, and inspected without
replaying submissions or fabricating results.

Safety invariants:
- No submission while an ambiguous/unreconciled submission exists.
- No blind retry of simulation POSTs.
- Every candidate must pass strict 2/3-field and verified-field checks.
- Only actual completed BRAIN results with Sharpe > target and Fitness >
  target count toward the qualification target.
- Authentication, rate-limit, and unexpected errors stop or back off and
  remain resumable; credentials and cookies are never logged.
"""

from __future__ import annotations

import json
import os
import signal
import time
from datetime import datetime, timezone
from pathlib import Path

from brain_research.autonomous.feedback import (
    compute_research_feedback,
    save_feedback,
)
from brain_research.autonomous.generator import generate_candidates
from brain_research.config import ROOT
from brain_research.expression_intelligence.operators import (
    load_operator_index,
)
from brain_research.ledger import (
    connect,
    get_experiment,
    list_experiments,
    update_experiment_simulation_info,
    utc_now,
)
from brain_research.regional_intelligence import (
    load_regional_intelligence,
)
from brain_research.simulation.exceptions import (
    AmbiguousSubmissionError,
    AuthenticationExpiredError,
    QueueRejectionError,
    RateLimitError,
    SimulationError,
    SubmissionLimitError,
    LiveConfirmationRequired,
)
from brain_research.simulation.monitor import monitor_jobs
from brain_research.simulation.policy import (
    policy_from_config,
    research_filters_from_config,
)
from brain_research.simulation.qualification import qualification_progress
from brain_research.simulation.queue import (
    get_job,
    is_queue_paused,
    list_jobs,
    queue_pause_reason,
    submission_usage,
    update_job,
)
from brain_research.simulation.runner import (
    build_live_adapter,
    run_simulations,
)
from brain_research.synchronization.multi_region import (
    build_sync_plan,
    synchronize_configurations,
)


def _resolve(path_value):
    path = Path(path_value)
    if not path.is_absolute():
        path = ROOT / path
    return path


def _load_json(path, default):
    path = Path(path)
    if not path.exists():
        return default
    try:
        with path.open(encoding="utf-8") as file:
            return json.load(file)
    except (OSError, ValueError):
        return default


def _atomic_json(path, data):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_text(
        json.dumps(data, indent=2, ensure_ascii=False, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    temporary.replace(path)
    return path


def append_event(events_path, event_type, details=None):
    path = Path(events_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    record = {
        "timestamp": utc_now(),
        "event_type": event_type,
        "details": details or {},
    }
    with path.open("a", encoding="utf-8") as file:
        file.write(json.dumps(record, ensure_ascii=False, sort_keys=True) + "\n")
    return record


def _pid_alive(pid):
    try:
        pid = int(pid)
    except (TypeError, ValueError):
        return False
    if pid <= 0:
        return False
    try:
        os.kill(pid, 0)
    except OSError:
        return False
    return True


def acquire_lock(lock_path):
    path = Path(lock_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.exists():
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            data = {}
        pid = data.get("pid")
        if pid and _pid_alive(pid) and int(pid) != os.getpid():
            raise RuntimeError(
                f"Autonomous run lock is already held by PID {pid}: {path}"
            )
    payload = {"pid": os.getpid(), "acquired_at": utc_now()}
    path.write_text(
        json.dumps(payload, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    return path


def release_lock(lock_path):
    path = Path(lock_path)
    if not path.exists():
        return
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        if int(data.get("pid", -1)) != os.getpid():
            return
    except (OSError, ValueError):
        pass
    try:
        path.unlink()
    except OSError:
        pass


def request_stop(status_path, lock_path=None, reason="Stop requested by user."):
    """Persist a graceful stop request consumed by the running loop."""
    status_path = Path(status_path)
    status = _load_json(status_path, {})
    status["state"] = "stop_requested"
    status["stop_reason"] = reason
    status["stop_requested_at"] = utc_now()
    status["updated_at"] = utc_now()
    _atomic_json(status_path, status)
    flag_path = status_path.with_name("stop.flag")
    flag_path.write_text(
        json.dumps({"requested_at": utc_now(), "reason": reason}) + "\n",
        encoding="utf-8",
    )
    return status


def clear_stop_request(status_path):
    flag_path = Path(status_path).with_name("stop.flag")
    if flag_path.exists():
        try:
            flag_path.unlink()
        except OSError:
            pass


def _stop_requested(status_path):
    flag = Path(status_path).with_name("stop.flag")
    if flag.exists():
        return True, "stop flag present"
    status = _load_json(status_path, {})
    if status.get("state") == "stop_requested":
        return True, status.get("stop_reason") or "stop requested"
    return False, None


def _ambiguous_jobs(conn):
    rows = conn.execute(
        "SELECT id, experiment_id, simulation_id, error_code, error_message "
        "FROM simulation_jobs WHERE status = 'ambiguous' ORDER BY id"
    ).fetchall()
    return [dict(row) for row in rows]


def _queue_snapshot(conn):
    jobs = list_jobs(conn)
    counts = {}
    for job in jobs:
        counts[job["status"]] = counts.get(job["status"], 0) + 1
    return {
        "total": len(jobs),
        "by_status": counts,
        "queued": counts.get("queued", 0),
        "active": sum(
            counts.get(status, 0)
            for status in ("submitting", "submitted", "running", "ambiguous")
        ),
        "ambiguous": counts.get("ambiguous", 0),
    }


def _requeue_orphaned_submitting(conn):
    """Recover jobs left in submitting after a hard process crash.

    A POST may have reached the server, so these are not retried; they are
    marked ambiguous for explicit reconciliation.
    """
    rows = conn.execute(
        "SELECT id, experiment_id FROM simulation_jobs "
        "WHERE status = 'submitting' ORDER BY id"
    ).fetchall()
    recovered = []
    for row in rows:
        update_job(
            conn,
            row["id"],
            status="ambiguous",
            error_code="interrupted_during_submission",
            error_message=(
                "Process stopped while submission status was unknown; "
                "marked ambiguous and never auto-resubmitted."
            ),
        )
        update_experiment_simulation_info(
            conn, row["experiment_id"], simulation_status="ambiguous"
        )
        recovered.append(row["id"])
    return recovered


def _recover_adapter(policy, adapter=None):
    """Attempt non-interactive session reuse recovery."""
    try:
        from brain_research.authentication import (
            get_base_url,
            load_saved_session,
            validate_session,
        )
        from brain_research.brain_api import (
            BrainApiConfig,
            BrainSimulationAdapter,
        )

        session = load_saved_session()
        if session is None:
            return None
        base_url = get_base_url()
        if not validate_session(session, base_url):
            return None
        return BrainSimulationAdapter(
            config=BrainApiConfig(base_url=base_url, dry_run=False),
            session=session,
        )
    except Exception:
        return None


def _base_status(config, policy, paths, previous=None):
    status = dict(previous or {})
    status.setdefault("schema_version", 1)
    status.setdefault("run_id", f"run-{datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ')}")
    status.setdefault("started_at", utc_now())
    status.setdefault("iterations_completed", 0)
    status.setdefault("total_submissions", 0)
    status.setdefault("total_generated", 0)
    status.setdefault("consecutive_errors", 0)
    status.setdefault("consecutive_rate_limits", 0)
    status.setdefault("error_history", [])
    status["target"] = {
        "max_qualifying_alphas": int(policy.max_qualifying_alphas),
        "target_sharpe": float(policy.target_sharpe),
        "target_fitness": float(policy.target_fitness),
        "allowed_distinct_field_counts": list(
            getattr(policy, "allowed_distinct_field_counts", (2, 3))
        ),
    }
    status["paths"] = {key: str(value) for key, value in paths.items()}
    status["policy"] = {
        "enabled": bool(policy.enabled),
        "dry_run": bool(policy.dry_run),
        "allow_automatic_submission": bool(
            policy.allow_automatic_submission
        ),
        "require_human_approval": bool(
            getattr(policy, "require_human_approval", False)
        ),
        "max_concurrent_simulations": int(
            policy.max_concurrent_simulations
        ),
        "max_submissions_per_day": int(policy.max_submissions_per_day),
        "automatic_monitoring": bool(
            getattr(policy, "automatic_monitoring", True)
        ),
        "automatic_result_collection": bool(
            getattr(policy, "automatic_result_collection", True)
        ),
        "automatic_research_feedback": bool(
            getattr(policy, "automatic_research_feedback", True)
        ),
    }
    return status


def _update_status_from_db(status, conn, policy):
    progress = qualification_progress(conn, policy)
    status["qualifying_alphas_found"] = progress["qualifying_alphas_found"]
    status["qualifying_target"] = progress["target"]
    status["qualifying_remaining"] = progress["remaining"]
    status["target_reached"] = progress["target_reached"]
    status["qualifying_alphas"] = progress["alphas"]
    status["queue"] = _queue_snapshot(conn)
    status["submission_usage"] = submission_usage(conn, policy)
    status["active_jobs"] = [
        {
            "job_id": row["id"],
            "experiment_id": row["experiment_id"],
            "status": row["status"],
            "simulation_id": row.get("simulation_id"),
            "poll_count": row.get("poll_count"),
            "last_polled_at": row.get("last_polled_at"),
            "last_poll_error": row.get("last_poll_error"),
        }
        for row in list_jobs(conn)
        if row["status"] in ("submitting", "submitted", "running", "ambiguous")
    ]
    return progress


def run_autonomous(
    conn,
    config,
    policy=None,
    *,
    field_catalogue=None,
    operator_index=None,
    regional_report=None,
    adapter=None,
    dry_run=False,
    max_iterations=None,
    max_seconds=None,
    once=False,
    sleep_fn=time.sleep,
    monotonic_fn=time.monotonic,
    status_path=None,
    feedback_path=None,
    events_path=None,
    lock_path=None,
    sync_fn=None,
):
    """Run the persistent autonomous research loop.

    Returns a summary dictionary. The loop only exits on graceful stop,
    target reached, explicit iteration/time bound, or a safety stop
    (ambiguous submission, auth failure, rate limit, repeated errors).
    """
    policy = policy or policy_from_config(config)
    autonomous = config.get("autonomous") or {}
    paths = {
        "status_path": Path(
            status_path
            or _resolve(autonomous.get("status_path", "knowledge/autonomous/status.json"))
        ),
        "feedback_path": Path(
            feedback_path
            or _resolve(autonomous.get("feedback_path", "knowledge/autonomous/feedback.json"))
        ),
        "events_path": Path(
            events_path
            or _resolve(autonomous.get("events_path", "knowledge/autonomous/events.jsonl"))
        ),
        "lock_path": Path(
            lock_path
            or _resolve(autonomous.get("lock_path", "knowledge/autonomous/run.lock"))
        ),
    }
    for path in paths.values():
        path.parent.mkdir(parents=True, exist_ok=True)

    if field_catalogue is None:
        field_catalogue = _load_json(
            ROOT / "knowledge/fields/field_catalogue.json", {}
        )
    if operator_index is None:
        operator_index = load_operator_index()
    if regional_report is None:
        regional_report = load_regional_intelligence() or {}

    max_iterations = (
        int(max_iterations)
        if max_iterations is not None
        else int(autonomous.get("max_iterations", 0) or 0)
    )
    poll_interval = float(autonomous.get("poll_interval_seconds", 10))
    idle_sleep = float(autonomous.get("idle_sleep_seconds", 20))
    max_errors = int(autonomous.get("max_consecutive_errors", 5))
    max_rate_limits = int(autonomous.get("max_consecutive_rate_limits", 3))
    buffer_size = int(autonomous.get("queued_candidate_buffer", 8))
    per_cycle = int(autonomous.get("candidates_per_cycle", 4))
    max_per_iteration = int(
        autonomous.get("max_submissions_per_iteration", 4)
    )
    fair_scheduling = bool(autonomous.get("fair_scheduling", True))
    sync_enabled = bool(autonomous.get("sync_enabled", False))
    sync_interval = float(autonomous.get("sync_interval_seconds", 300))
    filters = research_filters_from_config(config)

    previous_status = _load_json(paths["status_path"], {})
    clear_stop_request(paths["status_path"])
    status = _base_status(config, policy, paths, previous_status)
    status["state"] = "running"
    status["stop_reason"] = None
    status["run_mode"] = "dry_run" if dry_run else "live"
    status["resumed_at"] = utc_now()
    status["last_heartbeat"] = utc_now()
    _atomic_json(paths["status_path"], status)
    append_event(paths["events_path"], "run_started", {
        "run_id": status.get("run_id"),
        "dry_run": dry_run,
        "resumed": bool(previous_status),
    })

    try:
        acquire_lock(paths["lock_path"])
    except RuntimeError as exc:
        status["state"] = "lock_held"
        status["stop_reason"] = str(exc)
        status["updated_at"] = utc_now()
        _atomic_json(paths["status_path"], status)
        return {"status": status, "lock_error": str(exc)}

    stop_signal = {"requested": False, "reason": None}

    def _handle_signal(signum, frame):
        stop_signal["requested"] = True
        stop_signal["reason"] = f"signal {signum}"

    previous_handlers = {}
    try:
        for sig in (signal.SIGINT, signal.SIGTERM):
            try:
                previous_handlers[sig] = signal.signal(sig, _handle_signal)
            except (ValueError, OSError):
                pass

        recovered = _requeue_orphaned_submitting(conn)
        if recovered:
            append_event(paths["events_path"], "orphaned_submitting_recovered", {
                "job_ids": recovered,
                "action": "marked_ambiguous_no_resubmit",
            })

        # Retry adapter recovery at most once per auth failure, not per POST.
        auth_recoveries = 0
        iteration_started = monotonic_fn()
        status["iterations_completed"] = int(
            previous_status.get("iterations_completed", 0) or 0
        )
        local_iterations = 0
        feedback = _load_json(paths["feedback_path"], {})
        last_sync_at = None

        while True:
            if max_iterations and local_iterations >= max_iterations:
                status["state"] = "stopped"
                status["stop_reason"] = "max_iterations_reached"
                break
            if max_seconds is not None and (
                monotonic_fn() - iteration_started >= max_seconds
            ):
                status["state"] = "stopped"
                status["stop_reason"] = "max_seconds_reached"
                break
            if stop_signal["requested"]:
                status["state"] = "stopped"
                status["stop_reason"] = stop_signal["reason"] or "signal"
                break
            requested, reason = _stop_requested(paths["status_path"])
            if requested:
                clear_stop_request(paths["status_path"])
                status["state"] = "stopped"
                status["stop_reason"] = reason
                break

            progress = _update_status_from_db(status, conn, policy)
            if progress["target_reached"]:
                status["state"] = "target_reached"
                status["stop_reason"] = (
                    f"Qualifying target reached: "
                    f"{progress['qualifying_alphas_found']}/"
                    f"{progress['target']}"
                )
                break

            local_iterations += 1
            cycle_index = int(status.get("iterations_completed", 0))
            status["cycle_index"] = cycle_index
            status["last_heartbeat"] = utc_now()
            status["last_iteration_started_at"] = utc_now()
            status["state"] = "running"
            _atomic_json(paths["status_path"], status)

            try:
                # 1. Monitor existing active simulations once per cycle.
                monitored = {"jobs_checked": 0, "outcomes": [], "stopped_by": None}
                if (
                    getattr(policy, "automatic_monitoring", True)
                    and not dry_run
                    and adapter is not None
                ):
                    monitored = monitor_jobs(
                        conn,
                        adapter,
                        policy,
                        filters,
                        once=True,
                        max_jobs=policy.max_concurrent_simulations,
                    )
                    status["last_monitor"] = {
                        "at": utc_now(),
                        "jobs_checked": monitored.get("jobs_checked", 0),
                        "stopped_by": monitored.get("stopped_by"),
                        "outcomes": [
                            {
                                "job_id": item.get("job_id"),
                                "experiment_id": item.get("experiment_id"),
                                "status": item.get("status"),
                                "terminal": item.get("terminal"),
                                "classification": (
                                    (item.get("result") or {}).get(
                                        "classification"
                                    )
                                ),
                                "alpha_id": (
                                    (item.get("result") or {}).get("alpha_id")
                                ),
                            }
                            for item in monitored.get("outcomes", [])
                        ],
                    }
                    if monitored.get("outcomes"):
                        append_event(
                            paths["events_path"],
                            "monitor_cycle",
                            status["last_monitor"],
                        )

                progress = _update_status_from_db(status, conn, policy)
                if progress["target_reached"]:
                    status["state"] = "target_reached"
                    status["stop_reason"] = (
                        f"Qualifying target reached: "
                        f"{progress['qualifying_alphas_found']}/"
                        f"{progress['target']}"
                    )
                    break

                # 2. Never submit while any ambiguous submission is unresolved.
                ambiguous = _ambiguous_jobs(conn)
                if ambiguous:
                    status["state"] = "blocked_ambiguous"
                    status["stop_reason"] = (
                        f"{len(ambiguous)} ambiguous submission(s) require "
                        "explicit reconciliation; no further submissions."
                    )
                    status["ambiguous_jobs"] = ambiguous
                    _update_status_from_db(status, conn, policy)
                    append_event(
                        paths["events_path"],
                        "submission_blocked_ambiguous",
                        {"ambiguous_jobs": ambiguous},
                    )
                    break

                # 3. Optional bounded read-only synchronization for verified
                # configurations that do not yet have local fields.
                if sync_enabled and not dry_run and adapter is not None:
                    now_mono = monotonic_fn()
                    if (
                        last_sync_at is None
                        or now_mono - last_sync_at >= sync_interval
                    ):
                        last_sync_at = now_mono
                        try:
                            if sync_fn is not None:
                                sync_result = sync_fn()
                            else:
                                session = getattr(adapter, "session", None)
                                if session is None:
                                    sync_result = {"skipped": "no_session"}
                                else:
                                    plan = build_sync_plan(regional_report)
                                    sync_result = synchronize_configurations(
                                        session,
                                        getattr(adapter.config, "base_url", None)
                                        or "https://api.worldquantbrain.com",
                                        plan[:1],
                                        limit=25,
                                        max_dataset_pages=int(
                                            autonomous.get(
                                                "sync_max_dataset_pages_per_configuration",
                                                1,
                                            )
                                        ),
                                        max_field_pages=int(
                                            autonomous.get(
                                                "sync_max_field_pages_per_dataset",
                                                1,
                                            )
                                        ),
                                        max_datasets_per_configuration=int(
                                            autonomous.get(
                                                "sync_max_datasets_per_configuration",
                                                1,
                                            )
                                        ),
                                    )
                            status["last_sync"] = {
                                "at": utc_now(),
                                "summary": (
                                    sync_result
                                    if isinstance(sync_result, (dict, list))
                                    else str(sync_result)
                                ),
                            }
                            append_event(
                                paths["events_path"],
                                "sync_cycle",
                                status["last_sync"],
                            )
                        except (RateLimitError, AuthenticationExpiredError):
                            raise
                        except Exception as exc:
                            status["last_sync"] = {
                                "at": utc_now(),
                                "error": f"{type(exc).__name__}: {exc}",
                            }
                            append_event(
                                paths["events_path"],
                                "sync_error",
                                status["last_sync"],
                            )

                # 4. Feedback from actual stored results only.
                if getattr(policy, "automatic_research_feedback", True):
                    feedback = compute_research_feedback(conn, policy)
                    save_feedback(feedback, paths["feedback_path"])
                    status["feedback"] = {
                        "generated_at": feedback.get("generated_at"),
                        "total_results": feedback.get("total_results"),
                        "qualifying_results": feedback.get(
                            "qualifying_results"
                        ),
                        "by_region": {
                            key: {
                                "attempts": value.get("attempts"),
                                "qualifying": value.get("qualifying"),
                                "avg_sharpe": value.get("avg_sharpe"),
                                "avg_fitness": value.get("avg_fitness"),
                            }
                            for key, value in (
                                feedback.get("by_region") or {}
                            ).items()
                        },
                    }

                # 5. Refill the local queue from verified fields.
                queued_before = _queue_snapshot(conn)["queued"]
                generated = {"candidates_created": 0, "candidates_enqueued": 0}
                if queued_before < buffer_size:
                    needed = max(
                        0, min(buffer_size - queued_before, per_cycle)
                    )
                    if needed:
                        generated = generate_candidates(
                            conn,
                            config,
                            field_catalogue=field_catalogue,
                            operator_index=operator_index,
                            regional_report=regional_report,
                            policy=policy,
                            feedback=feedback,
                            cycle_index=cycle_index,
                            limit=needed,
                        )
                        status["last_generation"] = {
                            key: generated.get(key)
                            for key in (
                                "generated_at",
                                "cycle_index",
                                "candidates_created",
                                "candidates_enqueued",
                                "candidate_experiments",
                                "queued_jobs",
                                "skipped",
                                "family_counts",
                            )
                        }
                        status["total_generated"] = int(
                            status.get("total_generated", 0)
                        ) + int(generated.get("candidates_created", 0))
                        append_event(
                            paths["events_path"],
                            "generation_cycle",
                            status["last_generation"],
                        )

                # 6. Submit within global concurrency and policy limits.
                submit_result = {
                    "mode": "dry_run" if dry_run else "live",
                    "submitted_count": 0,
                    "submitted": [],
                    "stopped_reason": None,
                }
                snapshot = _queue_snapshot(conn)
                usage = submission_usage(conn, policy)
                capacity = max(
                    0,
                    policy.max_concurrent_simulations - snapshot["active"],
                )
                if dry_run:
                    if snapshot["queued"] > 0:
                        submit_result = run_simulations(
                            conn,
                            policy,
                            field_catalogue=field_catalogue,
                            operator_index=operator_index,
                            dry_run=True,
                            max_submissions=min(
                                max_per_iteration, max(1, snapshot["queued"])
                            ),
                            regional_report=regional_report,
                            fair_scheduling=fair_scheduling,
                        )
                elif (
                    adapter is not None
                    and not is_queue_paused(conn)
                    and capacity > 0
                    and snapshot["queued"] > 0
                    and not getattr(policy, "dry_run", True)
                ):
                    try:
                        submit_result = run_simulations(
                            conn,
                            policy,
                            field_catalogue=field_catalogue,
                            operator_index=operator_index,
                            adapter=adapter,
                            dry_run=False,
                            max_submissions=min(
                                max_per_iteration, capacity
                            ),
                            confirm_live=True,
                            regional_report=regional_report,
                            fair_scheduling=fair_scheduling,
                        )
                    except LiveConfirmationRequired:
                        raise
                    except QueueRejectionError as exc:
                        # Quarantine invalid queued candidates so the loop
                        # does not repeatedly retry the same bad job.
                        queued = list_jobs(conn, status="queued")
                        if queued:
                            bad = queued[0]
                            update_job(
                                conn,
                                bad["id"],
                                status="failed",
                                completed_at=utc_now(),
                                error_code="candidate_validation_failed",
                                error_message=str(exc),
                            )
                            update_experiment_simulation_info(
                                conn,
                                bad["experiment_id"],
                                simulation_status="quarantined",
                            )
                            status["quarantined_jobs"] = list(
                                dict.fromkeys(
                                    (status.get("quarantined_jobs") or [])
                                    + [bad["id"]]
                                )
                            )
                        append_event(
                            paths["events_path"],
                            "candidate_quarantined",
                            {"error": str(exc)},
                        )
                        submit_result["stopped_reason"] = (
                            f"Quarantined invalid candidate: {exc}"
                        )
                if submit_result.get("submitted_count") or dry_run:
                    status["last_submission"] = {
                        key: submit_result.get(key)
                        for key in (
                            "mode",
                            "submitted_count",
                            "submitted",
                            "stopped_reason",
                            "network_calls",
                        )
                    }
                if submit_result.get("submitted_count"):
                    status["total_submissions"] = int(
                        status.get("total_submissions", 0)
                    ) + int(submit_result.get("submitted_count", 0))
                    append_event(
                        paths["events_path"],
                        "submission_cycle",
                        status["last_submission"],
                    )

                # 7. Refresh status and checkpoint.
                status["consecutive_errors"] = 0
                status["consecutive_rate_limits"] = 0
                status["iterations_completed"] = cycle_index + 1
                status["last_iteration_completed_at"] = utc_now()
                status["last_heartbeat"] = utc_now()
                status["updated_at"] = utc_now()
                _update_status_from_db(status, conn, policy)
                _atomic_json(paths["status_path"], status)
                append_event(paths["events_path"], "iteration_completed", {
                    "cycle_index": cycle_index,
                    "qualifying_alphas_found": status.get(
                        "qualifying_alphas_found"
                    ),
                    "queued": (status.get("queue") or {}).get("queued"),
                    "active": len(status.get("active_jobs") or []),
                    "submitted_this_cycle": submit_result.get(
                        "submitted_count", 0
                    ),
                    "generated_this_cycle": generated.get(
                        "candidates_created", 0
                    ),
                })

                if once:
                    status["state"] = "stopped"
                    status["stop_reason"] = "once_completed"
                    break
                if max_iterations and local_iterations >= max_iterations:
                    status["state"] = "stopped"
                    status["stop_reason"] = "max_iterations_reached"
                    break
                if max_seconds is not None and (
                    monotonic_fn() - iteration_started >= max_seconds
                ):
                    status["state"] = "stopped"
                    status["stop_reason"] = "max_seconds_reached"
                    break

                active_now = len(status.get("active_jobs") or [])
                queued_now = (status.get("queue") or {}).get("queued", 0)
                if active_now > 0:
                    delay = poll_interval
                elif queued_now > 0:
                    delay = min(poll_interval, 2.0)
                else:
                    delay = idle_sleep
                if delay > 0 and not (
                    max_iterations and local_iterations >= max_iterations
                ):
                    sleep_fn(delay)

            except AmbiguousSubmissionError as exc:
                status["state"] = "blocked_ambiguous"
                status["stop_reason"] = (
                    "Ambiguous simulation submission (SUBMISSION_UNKNOWN); "
                    "no automatic resubmission."
                )
                status["last_error"] = {
                    "type": type(exc).__name__,
                    "message": str(exc),
                    "at": utc_now(),
                }
                _update_status_from_db(status, conn, policy)
                append_event(
                    paths["events_path"],
                    "ambiguous_submission_stop",
                    status["last_error"],
                )
                break

            except AuthenticationExpiredError as exc:
                auth_recoveries += 1
                recovered_adapter = (
                    _recover_adapter(policy, adapter)
                    if auth_recoveries <= 1
                    else None
                )
                if recovered_adapter is not None:
                    adapter = recovered_adapter
                    status["auth_recovery"] = {
                        "at": utc_now(),
                        "attempt": auth_recoveries,
                        "status": "recovered_with_saved_session",
                    }
                    append_event(
                        paths["events_path"],
                        "auth_recovered",
                        status["auth_recovery"],
                    )
                    status["consecutive_errors"] = (
                        int(status.get("consecutive_errors", 0)) + 1
                    )
                    continue
                status["state"] = "auth_expired"
                status["stop_reason"] = (
                    "BRAIN authentication expired; re-authenticate "
                    "interactively before resuming."
                )
                status["last_error"] = {
                    "type": type(exc).__name__,
                    "message": str(exc),
                    "at": utc_now(),
                }
                status["auth_recovery"] = {
                    "at": utc_now(),
                    "attempt": auth_recoveries,
                    "status": "failed",
                }
                append_event(
                    paths["events_path"],
                    "auth_stop",
                    status["last_error"],
                )
                break

            except RateLimitError as exc:
                status["consecutive_rate_limits"] = int(
                    status.get("consecutive_rate_limits", 0)
                ) + 1
                status["state"] = "rate_limited"
                status["stop_reason"] = (
                    "BRAIN rate limit (HTTP 429); stopped safely and "
                    "resumable after cooldown."
                )
                status["last_error"] = {
                    "type": type(exc).__name__,
                    "message": str(exc),
                    "retry_after": getattr(exc, "retry_after", None),
                    "at": utc_now(),
                }
                append_event(
                    paths["events_path"],
                    "rate_limit_stop",
                    status["last_error"],
                )
                break

            except SubmissionLimitError as exc:
                status["state"] = "limit_reached"
                status["stop_reason"] = str(exc)
                status["last_error"] = {
                    "type": type(exc).__name__,
                    "message": str(exc),
                    "at": utc_now(),
                }
                append_event(
                    paths["events_path"],
                    "submission_limit_stop",
                    status["last_error"],
                )
                break

            except SimulationError as exc:
                status["consecutive_errors"] = int(
                    status.get("consecutive_errors", 0)
                ) + 1
                errors = list(status.get("error_history") or [])
                errors.append({
                    "type": type(exc).__name__,
                    "message": str(exc),
                    "at": utc_now(),
                    "cycle_index": cycle_index,
                })
                status["error_history"] = errors[-20:]
                status["last_error"] = errors[-1]
                append_event(
                    paths["events_path"],
                    "simulation_error",
                    errors[-1],
                )
                if status["consecutive_errors"] >= max_errors:
                    status["state"] = "error"
                    status["stop_reason"] = (
                        f"Reached max consecutive errors ({max_errors})."
                    )
                    break
                _atomic_json(paths["status_path"], status)
                sleep_fn(min(idle_sleep, 5.0))

            except Exception as exc:
                status["consecutive_errors"] = int(
                    status.get("consecutive_errors", 0)
                ) + 1
                errors = list(status.get("error_history") or [])
                errors.append({
                    "type": type(exc).__name__,
                    "message": str(exc),
                    "at": utc_now(),
                    "cycle_index": cycle_index,
                })
                status["error_history"] = errors[-20:]
                status["last_error"] = errors[-1]
                append_event(
                    paths["events_path"],
                    "unexpected_error",
                    errors[-1],
                )
                if status["consecutive_errors"] >= max_errors:
                    status["state"] = "error"
                    status["stop_reason"] = (
                        f"Reached max consecutive errors ({max_errors})."
                    )
                    break
                _atomic_json(paths["status_path"], status)
                sleep_fn(min(idle_sleep, 5.0))

        # Final status snapshot.
        status["updated_at"] = utc_now()
        status["last_heartbeat"] = utc_now()
        if status.get("state") not in (
            "target_reached",
            "blocked_ambiguous",
            "auth_expired",
            "rate_limited",
            "limit_reached",
            "error",
            "lock_held",
        ):
            status["state"] = status.get("state") or "stopped"
        _update_status_from_db(status, conn, policy)
        if getattr(policy, "automatic_research_feedback", True):
            try:
                feedback = compute_research_feedback(conn, policy)
                save_feedback(feedback, paths["feedback_path"])
                status["feedback"] = {
                    "generated_at": feedback.get("generated_at"),
                    "total_results": feedback.get("total_results"),
                    "qualifying_results": feedback.get("qualifying_results"),
                    "by_region": {
                        key: {
                            "attempts": value.get("attempts"),
                            "qualifying": value.get("qualifying"),
                            "avg_sharpe": value.get("avg_sharpe"),
                            "avg_fitness": value.get("avg_fitness"),
                        }
                        for key, value in (
                            feedback.get("by_region") or {}
                        ).items()
                    },
                }
            except Exception:
                pass
        _atomic_json(paths["status_path"], status)
        append_event(paths["events_path"], "run_finished", {
            "state": status.get("state"),
            "stop_reason": status.get("stop_reason"),
            "qualifying_alphas_found": status.get(
                "qualifying_alphas_found"
            ),
            "qualifying_target": status.get("qualifying_target"),
        })
        return {
            "status": status,
            "status_path": str(paths["status_path"]),
            "feedback_path": str(paths["feedback_path"]),
            "events_path": str(paths["events_path"]),
            "qualifying_alphas_found": status.get(
                "qualifying_alphas_found", 0
            ),
            "qualifying_target": status.get("qualifying_target"),
            "qualifying_remaining": status.get("qualifying_remaining"),
            "target_reached": status.get("target_reached", False),
            "qualifying_alphas": status.get("qualifying_alphas", []),
            "state": status.get("state"),
            "stop_reason": status.get("stop_reason"),
        }
    finally:
        for sig, handler in previous_handlers.items():
            try:
                signal.signal(sig, handler)
            except (ValueError, OSError):
                pass
        release_lock(paths["lock_path"])
