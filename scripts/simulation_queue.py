"""Inspect and prepare the local simulation queue (never submits).

Examples:
    PYTHONPATH=src .venv/bin/python scripts/simulation_queue.py inspect
    PYTHONPATH=src .venv/bin/python scripts/simulation_queue.py add --experiment-id 8
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from brain_research.config import load_config
from brain_research.expression_intelligence.operators import (
    DEFAULT_OPERATORS_PATH,
    load_operator_index,
)
from brain_research.ledger import (
    add_tag,
    connect,
    get_experiment,
    get_tags,
    list_experiments_by_tag,
)
from brain_research.simulation.checks import reset_submission_check
from brain_research.simulation.exceptions import SimulationError
from brain_research.simulation.policy import policy_from_config, policy_status
from brain_research.simulation.queue import (
    enqueue_experiment,
    is_queue_paused,
    list_jobs,
    pause_queue,
    queue_pause_reason,
    reconcile_job,
    resume_queue,
)
from brain_research.simulation.results import list_simulation_results

DB_PATH = ROOT / "experiments/brain_research.db"
FIELD_PATH = ROOT / "knowledge/fields/field_catalogue.json"


def _load_catalogues(args):
    with Path(args.field_catalogue).open(encoding="utf-8") as file:
        field_catalogue = json.load(file)
    operator_index = load_operator_index(args.operators)
    return field_catalogue, operator_index


def _print_inspect(conn, policy, as_json):
    jobs = list_jobs(conn)
    results = list_simulation_results(conn)
    payload = {
        "policy": policy_status(policy),
        "queue_paused": is_queue_paused(conn),
        "queue_pause_reason": queue_pause_reason(conn),
        "jobs": jobs,
        "results": results,
    }
    if as_json:
        print(json.dumps(payload, indent=2, ensure_ascii=False))
        return 0

    print(
        "Simulation policy: enabled={enabled} dry_run={dry_run} "
        "allow_automatic_submission={allow_automatic_submission}".format(
            **policy.to_dict()
        )
    )
    print(
        "Queue paused:",
        payload["queue_paused"],
        f"({payload['queue_pause_reason']})"
        if payload["queue_pause_reason"]
        else "",
    )
    print(f"Queue jobs: {len(jobs)}")
    for job in jobs:
        print(
            f"{job['id']} | experiment={job['experiment_id']} | "
            f"{job['status']} | fingerprint={job['candidate_fingerprint'][:12]} | "
            f"simulation_id={job.get('simulation_id') or '-'} | "
            f"error={job.get('error_code') or '-'}"
        )
        if job.get("error_message"):
            print(f"    error_message: {job['error_message']}")
    print(f"Simulation results: {len(results)}")
    for result in results:
        print(
            f"{result['id']} | job={result['job_id']} | "
            f"experiment={result['experiment_id']} | "
            f"{result['classification']} | alpha_id={result.get('alpha_id') or '-'} | "
            f"available_metrics={len(result.get('available_metrics') or [])}"
        )
    return 0


def build_parser():
    parser = argparse.ArgumentParser(
        description="Local simulation queue preparation and inspection."
    )
    parser.add_argument("--db", type=Path, default=DB_PATH)
    parser.add_argument("--config", type=Path, default=None)
    parser.add_argument("--field-catalogue", type=Path, default=FIELD_PATH)
    parser.add_argument("--operators", type=Path, default=DEFAULT_OPERATORS_PATH)
    parser.add_argument("--json", action="store_true", dest="as_json")

    subparsers = parser.add_subparsers(dest="command", required=True)

    inspect_parser = subparsers.add_parser(
        "inspect", help="Show queue jobs, results, and policy state."
    )
    inspect_parser.add_argument("--status", default=None)

    add_parser = subparsers.add_parser(
        "add", help="Validate and enqueue one experiment (no network)."
    )
    add_parser.add_argument("--experiment-id", type=int, required=True)

    subparsers.add_parser(
        "pause", help="Pause future live submissions."
    ).add_argument("--reason", default=None)

    subparsers.add_parser("resume", help="Resume the local queue.")

    reconcile_parser = subparsers.add_parser(
        "reconcile",
        help=(
            "Resolve an ambiguous or stalled job after checking it on the "
            "BRAIN website (no network)."
        ),
    )
    reconcile_parser.add_argument("--job-id", type=int, required=True)
    resolution = reconcile_parser.add_mutually_exclusive_group(required=True)
    resolution.add_argument(
        "--accepted",
        metavar="SIMULATION_ID",
        help="BRAIN has this simulation; resume polling it.",
    )
    resolution.add_argument(
        "--not-accepted",
        action="store_true",
        help=(
            "BRAIN never received it; requeue it. The next live run WILL "
            "submit it."
        ),
    )
    resolution.add_argument(
        "--abandon",
        action="store_true",
        help="Give up on the job; it is never resubmitted.",
    )

    recheck_parser = subparsers.add_parser(
        "recheck",
        help=(
            "Ask BRAIN for an alpha's submission checks again on the next "
            "live run (no network now)."
        ),
    )
    recheck_parser.add_argument("--alpha-id", required=True)

    tag_parser = subparsers.add_parser(
        "tag", help="Add a canonical local tag to an experiment."
    )
    tag_parser.add_argument("--experiment-id", type=int, required=True)
    tag_parser.add_argument("--tag", required=True)

    list_tag_parser = subparsers.add_parser(
        "list-tag", help="List experiments bearing a tag."
    )
    list_tag_parser.add_argument("--tag", required=True)
    return parser


def main(argv=None):
    args = build_parser().parse_args(argv)
    config = load_config(args.config)
    policy = policy_from_config(config)
    conn = connect(args.db)

    try:
        if args.command == "inspect":
            jobs = list_jobs(conn)
            if args.status:
                jobs = [job for job in jobs if job["status"] == args.status]
            if args.as_json and args.status:
                payload = {
                    "policy": policy_status(policy),
                    "queue_paused": is_queue_paused(conn),
                    "jobs": jobs,
                }
                print(json.dumps(payload, indent=2, ensure_ascii=False))
                return 0
            return _print_inspect(conn, policy, args.as_json)

        if args.command == "add":
            field_catalogue, operator_index = _load_catalogues(args)
            job = enqueue_experiment(
                conn,
                args.experiment_id,
                policy,
                field_catalogue,
                operator_index,
            )
            if args.as_json:
                print(json.dumps(job, indent=2, ensure_ascii=False))
            else:
                print(
                    f"Queued job {job['id']} for experiment "
                    f"{job['experiment_id']} "
                    f"(fingerprint {job['candidate_fingerprint'][:12]}, "
                    "submitted=False)"
                )
                print(
                    "No network call was made. Use run_simulations.py "
                    "--dry-run to preview the payload."
                )
            return 0

        if args.command == "pause":
            pause_queue(conn, args.reason)
            print("Simulation queue paused.")
            return 0

        if args.command == "resume":
            resume_queue(conn)
            print("Simulation queue resumed.")
            return 0

        if args.command == "reconcile":
            job = reconcile_job(
                conn,
                args.job_id,
                simulation_id=args.accepted,
                not_accepted=args.not_accepted,
                abandon=args.abandon,
            )
            if args.as_json:
                print(json.dumps(job, indent=2, ensure_ascii=False))
            else:
                print(f"Job {job['id']} is now {job['status']}.")
            return 0

        if args.command == "recheck":
            reset_submission_check(conn, args.alpha_id)
            print(f"Checks for {args.alpha_id} will be requested again.")
            return 0

        if args.command == "tag":
            normalized = add_tag(conn, args.experiment_id, args.tag)
            record = get_experiment(conn, args.experiment_id)
            if args.as_json:
                print(json.dumps({
                    "experiment_id": args.experiment_id,
                    "tag": normalized,
                    "tags": get_tags(conn, args.experiment_id),
                    "fingerprint": record["fingerprint"],
                    "expression_fingerprint": record["expression_fingerprint"],
                }, indent=2))
            else:
                print(
                    f"Experiment {args.experiment_id} tagged {normalized}; "
                    f"tags={get_tags(conn, args.experiment_id)}"
                )
            return 0

        if args.command == "list-tag":
            records = list_experiments_by_tag(conn, args.tag)
            if args.as_json:
                print(json.dumps([
                    {
                        "id": record["id"],
                        "status": record["status"],
                        "hypothesis_id": record["hypothesis_id"],
                        "fingerprint": record["fingerprint"],
                    }
                    for record in records
                ], indent=2))
            else:
                print(f"Experiments tagged {args.tag.upper()}: {len(records)}")
                for record in records:
                    print(
                        f"{record['id']} | {record['status']} | "
                        f"{record['hypothesis_id']} | {record['fingerprint'][:12]}"
                    )
            return 0

    except (SimulationError, ValueError) as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
