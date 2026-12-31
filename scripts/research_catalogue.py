
"""Command-line interface for the unified research catalogue."""

import argparse
import json
import sys
from pathlib import Path

from brain_research.research_catalogue.catalogue import (
    build_catalogue,
    search_catalogue,
    validate_catalogue,
    inspect_quality,
    save_catalogue,
    load_catalogue,
    dataset_field_navigation,
    compatibility_evidence_report,
)

ROOT = Path(__file__).resolve().parents[1]

DATASET_PATH = ROOT / "knowledge/fields/dataset_catalogue.json"
FIELD_PATH = ROOT / "knowledge/fields/field_catalogue.json"
UNIFIED_PATH = ROOT / "knowledge/research_catalogue/unified_catalogue.json"
CATEGORY_PATH = ROOT / "knowledge/fields/category_catalogue.json"
PLATFORM_PATH = ROOT / "knowledge/platform/compatibility.json"
PRIORITY_PATH = ROOT / "knowledge/research_catalogue/dataset_priority.json"


def read_json(path):
    path = Path(path)

    if not path.exists():
        raise FileNotFoundError(f"Catalogue file not found: {path}")

    with path.open("r", encoding="utf-8") as file:
        return json.load(file)


def optional_json(path):
    path = Path(path)
    if not path.exists():
        return None
    return read_json(path)


def command_build(args):
    datasets = read_json(args.datasets)
    fields = read_json(args.fields)

    catalogue = build_catalogue(
        datasets,
        fields,
        category_catalogue=optional_json(args.categories),
        platform_compatibility=optional_json(args.platform),
        dataset_priority=optional_json(args.priority),
    )

    errors = validate_catalogue(catalogue)

    if errors:
        print("Catalogue validation failed:")
        for error in errors:
            print(f"- {error}")
        return 1

    destination = save_catalogue(catalogue, args.output)

    print("Unified catalogue built successfully.")
    print(f"Datasets: {len(datasets.get('datasets', []))}")
    print(f"Fields: {len(fields.get('fields', []))}")
    print(f"Relationships: {catalogue['relationships']['relationship_count']}")
    print(f"Saved to: {destination}")

    return 0


def command_validate(args):
    catalogue = load_catalogue(args.catalogue)
    errors = validate_catalogue(catalogue)

    if errors:
        print("Validation failed:")
        for error in errors:
            print(f"- {error}")
        return 1

    print("Unified catalogue is valid.")
    return 0


def command_inspect(args):
    catalogue = load_catalogue(args.catalogue)
    quality = inspect_quality(catalogue)

    print(json.dumps(quality, indent=2, ensure_ascii=False))
    return 0


def command_search(args):
    catalogue = load_catalogue(args.catalogue)

    results = search_catalogue(
        catalogue,
        query=args.query,
        category=args.category,
        dataset_id=args.dataset_id,
        region=args.region,
        universe=args.universe,
        delay=args.delay,
        subcategory=args.subcategory,
        field_type=args.field_type,
        min_coverage=args.min_coverage,
    )

    print(json.dumps(results, indent=2, ensure_ascii=False))
    return 0


def command_navigate(args):
    catalogue = load_catalogue(args.catalogue)
    result = dataset_field_navigation(catalogue, args.dataset_id)
    print(json.dumps(result, indent=2, ensure_ascii=False))
    return 0


def command_evidence(args):
    catalogue = load_catalogue(args.catalogue)
    result = compatibility_evidence_report(catalogue)
    print(json.dumps(result, indent=2, ensure_ascii=False))
    return 0


def create_parser():
    parser = argparse.ArgumentParser(
        description="BRAIN Unified Research Catalogue CLI"
    )

    subparsers = parser.add_subparsers(
        dest="command",
        required=True,
    )

    build = subparsers.add_parser(
        "build",
        help="Build a unified catalogue from local catalogues.",
    )
    build.add_argument("--datasets", type=Path, default=DATASET_PATH)
    build.add_argument("--fields", type=Path, default=FIELD_PATH)
    build.add_argument("--categories", type=Path, default=CATEGORY_PATH)
    build.add_argument("--platform", type=Path, default=PLATFORM_PATH)
    build.add_argument("--priority", type=Path, default=PRIORITY_PATH)
    build.add_argument("--output", type=Path, default=UNIFIED_PATH)
    build.set_defaults(function=command_build)

    validate = subparsers.add_parser(
        "validate",
        help="Validate the unified catalogue.",
    )
    validate.add_argument("--catalogue", type=Path, default=UNIFIED_PATH)
    validate.set_defaults(function=command_validate)

    inspect = subparsers.add_parser(
        "inspect",
        help="Inspect catalogue data quality.",
    )
    inspect.add_argument("--catalogue", type=Path, default=UNIFIED_PATH)
    inspect.set_defaults(function=command_inspect)

    search = subparsers.add_parser(
        "search",
        help="Search the unified catalogue.",
    )
    search.add_argument("--catalogue", type=Path, default=UNIFIED_PATH)
    search.add_argument("--query")
    search.add_argument("--category")
    search.add_argument("--subcategory")
    search.add_argument("--dataset-id")
    search.add_argument("--region")
    search.add_argument("--universe")
    search.add_argument("--delay", type=int)
    search.add_argument("--field-type", dest="field_type")
    search.add_argument("--min-coverage", type=float, dest="min_coverage")
    search.set_defaults(function=command_search)

    navigate = subparsers.add_parser(
        "navigate",
        help="Show one dataset with linked fields and evidence.",
    )
    navigate.add_argument("--catalogue", type=Path, default=UNIFIED_PATH)
    navigate.add_argument("--dataset-id", required=True)
    navigate.set_defaults(function=command_navigate)

    evidence = subparsers.add_parser(
        "evidence",
        help="Summarize dataset and field compatibility evidence.",
    )
    evidence.add_argument("--catalogue", type=Path, default=UNIFIED_PATH)
    evidence.set_defaults(function=command_evidence)

    return parser


def main():
    parser = create_parser()
    args = parser.parse_args()

    try:
        return args.function(args)
    except (FileNotFoundError, json.JSONDecodeError, ValueError) as error:
        print(f"Error: {error}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
