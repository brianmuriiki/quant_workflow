"""CLI for validating Fast Expressions against local catalogues."""

import argparse
import json
from pathlib import Path

from brain_research.expression_intelligence.operators import (
    DEFAULT_OPERATORS_PATH,
    load_operator_index,
)
from brain_research.expression_intelligence.validator import (
    validate_expression,
)

ROOT = Path(__file__).resolve().parents[1]
FIELD_PATH = ROOT / "knowledge/fields/field_catalogue.json"


def main():
    parser = argparse.ArgumentParser(
        description=(
            "Validate a Fast Expression against local field and operator "
            "catalogues. The expression is never modified."
        )
    )
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument("--expression")
    source.add_argument("--expression-file", type=Path)
    parser.add_argument("--field-catalogue", type=Path, default=FIELD_PATH)
    parser.add_argument(
        "--operators", type=Path, default=DEFAULT_OPERATORS_PATH
    )
    parser.add_argument("--output", type=Path)
    parser.add_argument(
        "--field-count-rule",
        default=None,
        help="Optional strict rule, e.g. '2_or_3' for Phase 2 generation.",
    )
    parser.add_argument(
        "--max-operators",
        type=int,
        default=8,
        help="Maximum allowed verified BRAIN operators in AST (default: 8).",
    )
    parser.add_argument("--json", action="store_true", dest="as_json")
    args = parser.parse_args()

    if args.expression_file:
        expression = args.expression_file.read_text(encoding="utf-8").strip()
    else:
        expression = args.expression

    with args.field_catalogue.open(encoding="utf-8") as file:
        field_catalogue = json.load(file)

    operator_index = load_operator_index(args.operators)

    result = validate_expression(
        expression,
        field_catalogue,
        operator_index,
        field_count_rule=args.field_count_rule,
        max_operators=args.max_operators,
    )

    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(
            json.dumps(result, indent=2, ensure_ascii=False) + "\n",
            encoding="utf-8",
        )

    if args.as_json:
        print(json.dumps(result, indent=2, ensure_ascii=False))
    else:
        print("Expression:", result["expression"])
        print("Valid:", result["valid"])
        print("Fingerprint:", result["fingerprint"])
        print("Operators:", ", ".join(result.get("operators", [])) or "-")
        print("Fields:", ", ".join(result.get("fields", [])) or "-")
        print("Distinct fields:", result.get("distinct_field_count"))
        print("Field count rule:", result.get("field_count_rule"))
        print("Field count compliant:", result.get("field_count_compliant"))
        print("Operator count:", result.get("operator_count"))
        print("Max operators:", result.get("max_operators"))
        print("Operator limit compliant:", result.get("operator_limit_compliant"))

        for error in result["errors"]:
            print(f"ERROR [{error['code']}]: {error['message']}")

        for warning in result["warnings"]:
            print(f"WARNING [{warning['code']}]: {warning['message']}")

    return 0 if result["valid"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
