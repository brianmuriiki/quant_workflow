"""Read-only status/progress reporting for autonomous research."""

from __future__ import annotations

import json
import os
from datetime import datetime, timezone
from pathlib import Path

from brain_research.config import ROOT
from brain_research.ledger import list_experiments, utc_now
from brain_research.regional_intelligence import load_regional_intelligence
from brain_research.simulation.policy import policy_status
from brain_research.simulation.qualification import qualification_progress
from brain_research.simulation.queue import (
    is_queue_paused,
    list_jobs,
    queue_pause_reason,
    submission_usage,
)
from brain_research.simulation.results import list_simulation_results


def _resolve(path_value):
    path = Path(path_value)
    if not path.is_absolute():
        path = ROOT / path
    return path


def _load_json(path):
    try:
        with Path(path).open(encoding="utf-8") as file:
            return json.load(file)
    except (OSError, ValueError):
        return {}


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


def _lock_status(lock_path):
    path = Path(lock_path)
    if not path.exists():
        return {"held": False}
    data = _load_json(path)
    pid = data.get("pid")
    return {
        "held": bool(pid and _pid_alive(pid)),
        "pid": pid,
        "acquired_at": data.get("acquired_at"),
        "path": str(path),
    }


def _age_seconds(timestamp):
    if not timestamp:
        return None
    try:
        moment = datetime.fromisoformat(str(timestamp))
        if moment.tzinfo is None:
            moment = moment.replace(tzinfo=timezone.utc)
        return max(0.0, (datetime.now(timezone.utc) - moment).total_seconds())
    except (TypeError, ValueError):
        return None


def build_status_report(conn, config, policy):
    autonomous = config.get("autonomous") or {}
    status_path = _resolve(
        autonomous.get("status_path", "knowledge/autonomous/status.json")
    )
    lock_path = _resolve(
        autonomous.get("lock_path", "knowledge/autonomous/run.lock")
    )
    run_status = _load_json(status_path)
    progress = qualification_progress(conn, policy)
    jobs = list_jobs(conn)
    job_counts = {}
    for job in jobs:
        job_counts[job["status"]] = job_counts.get(job["status"], 0) + 1
    results = list_simulation_results(conn)
    experiments = list_experiments(conn)
    regional = load_regional_intelligence() or {}
    lock = _lock_status(lock_path)
    heartbeat_age = _age_seconds(run_status.get("last_heartbeat"))
    state = run_status.get("state") or ("idle" if not jobs else "inactive")
    health = {
        "state": state,
        "lock": lock,
        "last_heartbeat": run_status.get("last_heartbeat"),
        "heartbeat_age_seconds": heartbeat_age,
        "heartbeat_stale": bool(
            lock.get("held")
            and heartbeat_age is not None
            and heartbeat_age > max(
                120.0,
                5.0
                * float(autonomous.get("poll_interval_seconds", 10) or 10),
            )
        ),
        "last_error": run_status.get("last_error"),
        "consecutive_errors": run_status.get("consecutive_errors", 0),
        "stop_reason": run_status.get("stop_reason"),
    }
    return {
        "generated_at": utc_now(),
        "run_state": state,
        "health": health,
        "qualifying": {
            "qualifying_alphas_found": progress[
                "qualifying_alphas_found"
            ],
            "target": progress["target"],
            "remaining": progress["remaining"],
            "target_reached": progress["target_reached"],
            "target_sharpe": progress["target_sharpe"],
            "target_fitness": progress["target_fitness"],
            "allowed_distinct_field_counts": progress[
                "allowed_distinct_field_counts"
            ],
            "alphas": progress["alphas"],
            "definition": (
                "completed successful simulation with actual Sharpe > "
                "target and Fitness > target, exactly 2 or 3 distinct "
                "verified fields, unique fingerprint"
                + (
                    ", completed correlation checks"
                    if policy.require_correlation_checks else ""
                )
                + (
                    f", test-period Sharpe > {policy.min_test_sharpe}"
                    if policy.test_period else ""
                )
            ),
        },
        "counts": {
            "experiments": len(experiments),
            "simulation_jobs": len(jobs),
            "simulation_results": len(results),
            "jobs_by_status": job_counts,
        },
        "queue": {
            "paused": is_queue_paused(conn),
            "pause_reason": queue_pause_reason(conn),
            "jobs_by_status": job_counts,
        },
        "usage": submission_usage(conn, policy),
        "policy": policy_status(policy),
        "regions": {
            "summary": regional.get("summary"),
            "verified_regions": regional.get("verified_regions") or [],
            "statuses": {
                region: item.get("status")
                for region, item in (
                    regional.get("regions") or {}
                ).items()
                if isinstance(item, dict)
            },
        },
        "run_status": run_status,
        "status_path": str(status_path),
    }
