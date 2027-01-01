"""Start, resume, stop, or inspect the autonomous research engine.

The engine submits and monitors BRAIN simulations automatically according to
the configured policy, learns from actual results, and stops at the configured
qualifying alpha target. Alpha submission and live trading remain disabled.
"""

from __future__ import annotations

import argparse
import copy
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from brain_research.autonomous.orchestrator import (
    request_stop,
    run_autonomous,
)
from brain_research.autonomous.status import build_status_report
from brain_research.config import load_config
from brain_research.expression_intelligence.operators import (
    DEFAULT_OPERATORS_PATH,
    load_operator_index,
)
from brain_research.ledger import connect
from brain_research.regional_intelligence import load_regional_intelligence
from brain_research.simulation.policy import policy_from_config
from brain_research.simulation.runner import build_live_adapter

DB_PATH = ROOT / "experiments/brain_research.db"
FIELD_PATH = ROOT / "knowledge/fields/field_catalogue.json"


def build_parser():
    parser = argparse.ArgumentParser(
        description="Autonomous BRAIN simulation research orchestration."
    )
    parser.add_argument("--config", type=Path, default=None)
    parser.add_argument("--db", type=Path, default=DB_PATH)
    parser.add_argument("--field-catalogue", type=Path, default=FIELD_PATH)
    parser.add_argument("--operators", type=Path, default=DEFAULT_OPERATORS_PATH)
    sub = parser.add_subparsers(dest="command", required=True)

    for name in ("run", "resume"):
        command = sub.add_parser(
            name,
            help=(
                "Run continuously; resume uses persisted state and never "
                "repeats active submissions."
            ),
        )
        command.add_argument("--max-iterations", type=int, default=None)
        command.add_argument("--max-seconds", type=float, default=None)
        command.add_argument("--once", action="store_true")
        command.add_argument("--dry-run", action="store_true")
        command.add_argument("--no-sync", action="store_true")
        command.add_argument("--json", action="store_true", dest="as_json")

    stop = sub.add_parser("stop", help="Request graceful stop of a run.")
    stop.add_argument(
        "--reason", default="Graceful stop requested by user."
    )
    stop.add_argument("--json", action="store_true", dest="as_json")

    status = sub.add_parser(
        "status", help="Show persisted status and progress."
    )
    status.add_argument("--json", action="store_true", dest="as_json")
    return parser


def main(argv=None):
    args = build_parser().parse_args(argv)
    config = load_config(args.config)
    policy = policy_from_config(config)
    autonomous = config.get("autonomous") or {}
    status_path = ROOT / autonomous.get(
        "status_path", "knowledge/autonomous/status.json"
    )
    if not status_path.is_absolute():
        status_path = ROOT / status_path

    if args.command == "stop":
        status = request_stop(status_path, reason=args.reason)
        if args.as_json:
            print(json.dumps(status, indent=2, ensure_ascii=False))
        else:
            print("Graceful stop requested:", args.reason)
            print("Status path:", status_path)
        return 0

    conn = connect(args.db)
    if args.command == "status":
        report = build_status_report(conn, config, policy)
        if args.as_json:
            print(json.dumps(report, indent=2, ensure_ascii=False))
        else:
            q = report["qualifying"]
            print(
                f"State: {report['run_state']} | "
                f"Qualifying: {q['qualifying_alphas_found']}/{q['target']} "
                f"(remaining {q['remaining']})"
            )
            print(
                "Counts:",
                json.dumps(report["counts"], sort_keys=True),
            )
            print(
                "Health:",
                json.dumps(
                    {
                        "lock_held": report["health"]["lock"].get("held"),
                        "heartbeat_age_seconds": report["health"][
                            "heartbeat_age_seconds"
                        ],
                        "stale": report["health"]["heartbeat_stale"],
                    },
                    sort_keys=True,
                ),
            )
        return 0

    # run/resume
    dry_run = bool(args.dry_run or policy.dry_run)
    adapter = None
    if not dry_run:
        try:
            adapter = build_live_adapter(policy)
        except Exception as exc:
            print(
                f"Cannot start live autonomous run: {type(exc).__name__}: {exc}",
                file=sys.stderr,
            )
            return 1
    run_config = copy.deepcopy(config)
    if args.no_sync:
        run_config.setdefault("autonomous", {})["sync_enabled"] = False
    field_catalogue = json.loads(Path(args.field_catalogue).read_text())
    operator_index = load_operator_index(args.operators)
    regional = load_regional_intelligence() or {}
    result = run_autonomous(
        conn,
        run_config,
        policy,
        field_catalogue=field_catalogue,
        operator_index=operator_index,
        regional_report=regional,
        adapter=adapter,
        dry_run=dry_run,
        max_iterations=args.max_iterations,
        max_seconds=args.max_seconds,
        once=args.once,
        status_path=status_path,
    )
    if args.as_json:
        print(json.dumps(result, indent=2, ensure_ascii=False))
    else:
        print("State:", result.get("state"))
        print("Stop reason:", result.get("stop_reason"))
        print(
            "Qualifying alphas: "
            f"{result.get('qualifying_alphas_found')}/"
            f"{result.get('qualifying_target')} "
            f"(remaining {result.get('qualifying_remaining')})"
        )
        print("Status path:", result.get("status_path"))
        for alpha in result.get("qualifying_alphas") or []:
            print(
                "  alpha:",
                alpha.get("simulation_id"),
                alpha.get("alpha_id"),
                "sharpe=",
                alpha.get("sharpe"),
                "fitness=",
                alpha.get("fitness"),
            )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
