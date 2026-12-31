"""CLI for generating metadata-grounded research hypotheses."""

import argparse
import json
from pathlib import Path

from brain_research.config import get_profile, load_config
from brain_research.expression_intelligence.operators import (
    DEFAULT_OPERATORS_PATH,
    load_operator_index,
)
from brain_research.hypothesis_engine.engine import (
    DEFAULT_HYPOTHESES_PATH,
    generate_hypotheses,
    save_hypotheses,
)

ROOT = Path(__file__).resolve().parents[1]
FIELD_PATH = ROOT / "knowledge/fields/field_catalogue.json"


def main():
    parser = argparse.ArgumentParser(
        description=(
            "Generate research hypotheses from ingested field metadata and "
            "catalogued operators. Hypotheses are not validated alphas."
        )
    )
    parser.add_argument("--region", default="CHN", choices=["CHN", "ASI"])
    parser.add_argument("--field-catalogue", type=Path, default=FIELD_PATH)
    parser.add_argument(
        "--operators", type=Path, default=DEFAULT_OPERATORS_PATH
    )
    parser.add_argument("--max-fields", type=int, default=2)
    parser.add_argument("--d", type=int, default=20)
    parser.add_argument("--window", type=int, default=252)
    parser.add_argument(
        "--output", type=Path, default=DEFAULT_HYPOTHESES_PATH
    )
    args = parser.parse_args()

    profile = get_profile(args.region, load_config())

    with args.field_catalogue.open(encoding="utf-8") as file:
        field_catalogue = json.load(file)

    operator_index = load_operator_index(args.operators)

    report = generate_hypotheses(
        field_catalogue,
        operator_index,
        region=profile["region"],
        universe=profile["universe"],
        delay=profile["delay"],
        max_fields_per_hypothesis=args.max_fields,
        expression_params={"d": args.d, "window": args.window},
    )

    destination = save_hypotheses(report, args.output)

    print(f"Hypotheses generated: {report['hypothesis_count']}")
    print(f"Saved: {destination}")

    for status in report["family_status"]:
        print(
            f"[{status['family_code']}] {status['label']}: "
            f"{status['status']}"
            + (
                f" ({status['reason']})"
                if status.get("reason")
                else ""
            )
        )

    for hypothesis in report["hypotheses"]:
        print(
            f"\n{hypothesis['hypothesis_id']} | "
            f"{hypothesis['research_family']} | "
            f"priority={hypothesis['research_priority']['label']} "
            f"({hypothesis['research_priority']['score']})"
        )
        print("  fields:", ", ".join(hypothesis["required_fields"]))
        print("  operators:", ", ".join(hypothesis["required_operators"]))
        print("  candidate:", hypothesis["candidate_expression"])


if __name__ == "__main__":
    main()
