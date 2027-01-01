"""CLI for local alpha research preparation and ledger inspection.

This command never submits simulations or alphas.
"""

import argparse
import json
from pathlib import Path

from brain_research.alpha_research.engine import prepare_candidates
from brain_research.config import alpha_generation_config, load_config
from brain_research.expression_intelligence.operators import (
    DEFAULT_OPERATORS_PATH,
    load_operator_index,
)
from brain_research.hypothesis_engine.engine import (
    DEFAULT_HYPOTHESES_PATH,
)
from brain_research.ledger import connect, list_experiments

ROOT = Path(__file__).resolve().parents[1]
FIELD_PATH = ROOT / "knowledge/fields/field_catalogue.json"
DB_PATH = ROOT / "experiments/brain_research.db"


def main():
    parser = argparse.ArgumentParser(
        description=(
            "Prepare validated Fast Expression research candidates in the "
            "local experiment ledger. Simulation submission is disabled."
        )
    )
    parser.add_argument(
        "--hypotheses", type=Path, default=DEFAULT_HYPOTHESES_PATH
    )
    parser.add_argument("--field-catalogue", type=Path, default=FIELD_PATH)
    parser.add_argument(
        "--operators", type=Path, default=DEFAULT_OPERATORS_PATH
    )
    parser.add_argument("--db", type=Path, default=DB_PATH)
    parser.add_argument("--hypothesis-id")
    parser.add_argument("--family")
    parser.add_argument(
        "--field-counts",
        nargs="+",
        type=int,
        default=None,
        help="Restrict to exact distinct field counts (2 and/or 3).",
    )
    parser.add_argument("--limit", type=int)
    parser.add_argument("--list", action="store_true")
    parser.add_argument("--json", action="store_true", dest="as_json")
    args = parser.parse_args()
    if args.field_counts is not None:
        invalid = [
            value for value in args.field_counts if value not in (2, 3)
        ]
        if invalid:
            parser.error(
                "--field-counts accepts only 2 and 3 (exactly 2 or 3 "
                "distinct fields)."
            )

    config = load_config()
    generation = alpha_generation_config(config)
    field_count_rule = (
        "2_or_3"
        if generation.get("require_two_or_three_fields", True)
        else None
    )
    require_verified_compatibility = bool(
        generation.get("require_verified_compatibility", True)
    )
    max_operators = int(generation.get("max_operators", 8))
    enabled = bool(
        (config.get("simulation_policy") or {}).get("enabled")
    )

    if enabled:
        print(
            "Simulation policy reports enabled=true. This preparation "
            "tool still never submits simulations."
        )

    conn = connect(args.db)

    if args.list:
        records = list_experiments(conn, limit=args.limit)
        print(f"Experiments: {len(records)}")
        for record in records:
            print(
                f"{record['id']} | {record['status']} | "
                f"{record['hypothesis_id']} | "
                f"{record['simulation_status']} | "
                f"{record['fingerprint'][:12]} | "
                f"{record['expression']}"
            )
        return 0

    with Path(args.hypotheses).open(encoding="utf-8") as file:
        hypotheses_report = json.load(file)

    with Path(args.field_catalogue).open(encoding="utf-8") as file:
        field_catalogue = json.load(file)

    operator_index = load_operator_index(args.operators)

    summary = prepare_candidates(
        conn,
        hypotheses_report,
        field_catalogue,
        operator_index,
        hypothesis_id=args.hypothesis_id,
        family_key=args.family,
        limit=args.limit,
        field_count_rule=field_count_rule,
        require_verified_compatibility=require_verified_compatibility,
        allowed_field_counts=args.field_counts,
        max_operators=max_operators,
    )

    if args.as_json:
        print(json.dumps(summary, indent=2, ensure_ascii=False))
    else:
        print(f"Selected hypotheses: {summary['selected_hypotheses']}")
        print(f"Created experiments: {summary['created_experiments']}")
        print(f"Validated candidates: {summary['validated_candidates']}")
        print(f"Rejected candidates: {summary['rejected_candidates']}")
        if summary.get("skipped_by_field_count"):
            print(
                "Skipped by field-count filter: "
                f"{summary['skipped_by_field_count']}"
            )
        print("Simulation submitted: False (disabled)")

        for result in summary["results"]:
            print(
                f"{result['experiment_id']} | {result['status']} | "
                f"{result['hypothesis_id']} | "
                f"{'new' if result['created'] else 'existing'} | "
                f"{result['expression']}"
            )
            if result["rejection_reason"]:
                print("  rejected:", result["rejection_reason"])

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
