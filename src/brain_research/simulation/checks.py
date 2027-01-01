"""Request BRAIN's submission checks for alphas that otherwise qualify.

Simulation results leave the correlation checks PENDING until they are asked
for. Requests are read-only, spaced out and bounded; nothing is ever submitted.
"""

from __future__ import annotations

import json
from dataclasses import replace
from datetime import datetime, timedelta

from brain_research.ledger import get_experiment, utc_now
from brain_research.simulation.exceptions import (
    AlphaDetailsUnavailableError,
    MalformedResponseError,
    PollingNetworkError,
)
from brain_research.simulation.qualification import (
    evaluate_result_qualification,
    unresolved_correlation_checks,
)
from brain_research.simulation.results import list_simulation_results

RETRY_SECONDS = 30
MAX_FAILURES = 3
MAX_COMPUTING_SECONDS = 3600


def get_submission_check(conn, alpha_id):
    row = conn.execute(
        "SELECT * FROM submission_checks WHERE alpha_id = ?", (alpha_id,)
    ).fetchone()
    return dict(row) if row is not None else None


def reset_submission_check(conn, alpha_id):
    """Forget a check so the next live run asks BRAIN again."""
    removed = conn.execute(
        "DELETE FROM submission_checks WHERE alpha_id = ?", (alpha_id,)
    ).rowcount
    conn.commit()
    if not removed:
        raise ValueError(f"No stored check for alpha {alpha_id!r}.")


def alphas_awaiting_checks(conn, policy):
    """Return alphas that qualify apart from unresolved correlation checks."""
    if not policy.require_correlation_checks:
        return []
    relaxed = replace(policy, require_correlation_checks=False)
    waiting = []
    for result in list_simulation_results(conn):
        alpha_id = result.get("alpha_id")
        if (
            not alpha_id
            or alpha_id in waiting
            or result["submission_checks"] is not None
        ):
            continue
        check = get_submission_check(conn, alpha_id)
        if check is not None and check["status"] == "failed":
            continue
        experiment = get_experiment(conn, result["experiment_id"])
        if evaluate_result_qualification(result, relaxed, experiment)[
            "qualifies"
        ]:
            waiting.append(alpha_id)
    return waiting


def _after(timestamp, seconds):
    moment = datetime.fromisoformat(timestamp) + timedelta(seconds=seconds)
    return moment.isoformat()


def request_submission_checks(conn, adapter, policy, now=None):
    """Ask BRAIN for the checks of at most one waiting alpha.

    Rate-limit and authentication errors propagate so the caller stops. Other
    failures are retried a few times, then recorded as ``failed``.
    """
    now = now or utc_now()
    due = []
    for alpha_id in alphas_awaiting_checks(conn, policy):
        check = get_submission_check(conn, alpha_id) or {}
        next_request = check.get("next_request_at") or ""
        if next_request <= now:
            due.append((next_request, alpha_id, check))
    if not due:
        return None

    _, alpha_id, check = min(due, key=lambda item: item[:2])
    first = check.get("first_requested_at") or now
    failures = check.get("failures") or 0
    status, checks, error, delay = "computing", None, None, RETRY_SECONDS
    try:
        checks = adapter.get_alpha_checks(alpha_id)["checks"]
        pending = unresolved_correlation_checks(checks)
        if pending:
            checks, error = None, "Still pending: " + ", ".join(pending)
        else:
            status = "completed"
    except AlphaDetailsUnavailableError as exc:
        error = str(exc)
        delay = max(exc.retry_after or 0, 1)
    except (PollingNetworkError, MalformedResponseError) as exc:
        error = f"{type(exc).__name__}: {exc}"
        failures += 1
    if status == "computing" and (
        failures >= MAX_FAILURES
        or now >= _after(first, MAX_COMPUTING_SECONDS)
    ):
        status = "failed"

    conn.execute(
        "INSERT OR REPLACE INTO submission_checks (alpha_id, status, "
        "checks_json, failures, last_error, first_requested_at, updated_at, "
        "next_request_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
        (
            alpha_id,
            status,
            json.dumps(checks) if checks is not None else None,
            failures,
            error,
            first,
            now,
            _after(now, delay) if status == "computing" else None,
        ),
    )
    conn.commit()
    return {"alpha_id": alpha_id, "status": status, "error": error}
