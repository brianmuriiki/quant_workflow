"""Poll submitted simulations conservatively and ingest final results.

Requires simulation_policy.enabled=true and dry_run=false. Honors Retry-After,
stops on 429/auth errors, and never submits or resubmits simulations.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from brain_research.config import load_config
from brain_research.ledger import connect
from brain_research.simulation.exceptions import SimulationError
from brain_research.simulation.monitor import monitor_jobs
from brain_research.simulation.policy import (
    policy_from_config,
    research_filters_from_config,
)
from brain_research.simulation.runner import build_live_adapter

DB_PATH = ROOT / "experiments/brain_research.db"


def build_parser():
    parser = argparse.ArgumentParser(
        description=(
            "Monitor submitted simulation jobs and ingest final results. "
            "Never submits or resubmits simulations."
        )
    )
    parser.add_argument("--db", type=Path, default=DB_PATH)
    parser.add_argument("--config", type=Path, default=None)
    parser.add_argument(
        "--once",
        action="store_true",
        help="Poll each pending job once instead of waiting for terminal state.",
    )
    parser.add_argument("--job-id", type=int, action="append", default=None)
    parser.add_argument("--max-jobs", type=int, default=None)
    parser.add_argument(
        "--max-wait-seconds",
        type=float,
        default=None,
        help="Optional override capped by policy? None uses policy value.",
    )
    parser.add_argument("--json", action="store_true", dest="as_json")
    return parser


def main(argv=None):
    args = build_parser().parse_args(argv)
    config = load_config(args.config)
    try:
        policy = policy_from_config(config)
        policy.require_live_submission_allowed()
        filters = research_filters_from_config(config)
        conn = connect(args.db)
        adapter = build_live_adapter(policy)
        wait_limit = policy.max_wait_seconds
        if args.max_wait_seconds is not None:
            wait_limit = min(wait_limit, max(0.0, args.max_wait_seconds))
        result = monitor_jobs(
            conn,
            adapter,
            policy,
            filters,
            job_ids=args.job_id,
            once=args.once,
            max_wait_seconds=wait_limit,
            max_jobs=args.max_jobs,
        )
    except SimulationError as exc:
        print(f"Error: {type(exc).__name__}: {exc}", file=sys.stderr)
        return 1

    if args.as_json:
        print(json.dumps(result, indent=2, ensure_ascii=False))
    else:
        print(f"Jobs checked: {result['jobs_checked']}")
        print(f"Network calls: {result['network_calls']}")
        if result.get("stopped_by"):
            print(f"Stopped by: {result['stopped_by']}")
        for outcome in result["outcomes"]:
            result_info = outcome.get("result") or {}
            print(
                f"job={outcome['job_id']} | experiment={outcome['experiment_id']} | "
                f"status={outcome.get('status')} | terminal={outcome.get('terminal')}"
            )
            if result_info:
                print(
                    f"    classification={result_info.get('classification')} | "
                    f"alpha_id={result_info.get('alpha_id') or '-'} | "
                    f"available_metrics={result_info.get('available_metrics')}"
                )
            if outcome.get("error"):
                print(f"    error: {outcome['error']}")
            if outcome.get("requires_review"):
                print("    requires human review")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
