"""Guard-controlled simulation submission CLI.

Default configuration is disabled and dry-run. Preview safely with:
    PYTHONPATH=src .venv/bin/python scripts/run_simulations.py --dry-run

Live submission requires all of:
- simulation_policy.enabled: true
- simulation_policy.dry_run: false
- simulation_policy.allow_automatic_submission: true
- allow_alpha_submission: false, allow_live_trading: false
- a valid saved authenticated session
- explicit --confirm-live after reviewing the dry-run payload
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
from brain_research.ledger import connect
from brain_research.simulation.exceptions import SimulationError
from brain_research.simulation.policy import policy_from_config
from brain_research.simulation.runner import run_simulations

DB_PATH = ROOT / "experiments/brain_research.db"
FIELD_PATH = ROOT / "knowledge/fields/field_catalogue.json"


def build_parser():
    parser = argparse.ArgumentParser(
        description="Preview or submit queued BRAIN simulations conservatively."
    )
    parser.add_argument("--db", type=Path, default=DB_PATH)
    parser.add_argument("--config", type=Path, default=None)
    parser.add_argument("--field-catalogue", type=Path, default=FIELD_PATH)
    parser.add_argument("--operators", type=Path, default=DEFAULT_OPERATORS_PATH)
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Validate and show proposed payloads; never calls the network.",
    )
    parser.add_argument(
        "--max-submissions",
        type=int,
        default=None,
        help="Optional lower cap; cannot exceed the policy per-run limit.",
    )
    parser.add_argument(
        "--confirm-live",
        action="store_true",
        help="Explicit confirmation for live submission after reviewing payloads.",
    )
    parser.add_argument("--json", action="store_true", dest="as_json")
    return parser


def _print_summary(result):
    print(f"Mode: {result['mode']}")
    print(f"Network calls: {result['network_calls']}")
    if result["mode"] == "dry_run":
        print(f"Queue paused: {result.get('queue_paused')}")
        plans = result.get("plans") or []
        print(f"Planned candidates: {len(plans)}")
        for plan in plans:
            print(
                f"job={plan['job_id']} | experiment={plan['experiment_id']} | "
                f"would_submit={plan['would_submit']} | "
                f"valid={plan['valid']}"
            )
            if plan.get("blocking_reasons"):
                print("  blocked:", "; ".join(plan["blocking_reasons"]))
            if plan.get("errors"):
                for error in plan["errors"]:
                    print("  error:", error.get("message"))
            if plan.get("payload"):
                print(
                    "  payload:",
                    json.dumps(plan["payload"], sort_keys=True,
                               ensure_ascii=False),
                )
        limits = result.get("limits") or {}
        print(
            "Limits:",
            json.dumps(limits, sort_keys=True),
        )
        return

    print(f"Submitted: {result.get('submitted_count', 0)}")
    for item in result.get("submitted") or []:
        print(
            f"job={item['job_id']} | experiment={item['experiment_id']} | "
            f"simulation_id={item.get('simulation_id')} | "
            f"status={item.get('status')}"
        )
    if result.get("stopped_reason"):
        print("Stopped:", result["stopped_reason"])
    print("Limits:", json.dumps(result.get("limits") or {}, sort_keys=True))


def main(argv=None):
    args = build_parser().parse_args(argv)
    config = load_config(args.config)
    try:
        policy = policy_from_config(config)
        with Path(args.field_catalogue).open(encoding="utf-8") as file:
            field_catalogue = json.load(file)
        operator_index = load_operator_index(args.operators)
        conn = connect(args.db)

        if args.dry_run:
            result = run_simulations(
                conn,
                policy,
                field_catalogue=field_catalogue,
                operator_index=operator_index,
                dry_run=True,
                max_submissions=args.max_submissions,
            )
        else:
            result = run_simulations(
                conn,
                policy,
                field_catalogue=field_catalogue,
                operator_index=operator_index,
                dry_run=False,
                max_submissions=args.max_submissions,
                confirm_live=args.confirm_live,
            )
    except SimulationError as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1

    if args.as_json:
        print(json.dumps(result, indent=2, ensure_ascii=False))
    else:
        _print_summary(result)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
