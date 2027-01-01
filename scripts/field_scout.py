"""CLI for Field Scout metadata-driven field ranking."""

import argparse
import json
from pathlib import Path

from brain_research.config import get_profile, load_config
from brain_research.regional_intelligence import normalize_region
from brain_research.field_scout.scout import (
    save_scout_results,
    scout_fields,
)

ROOT = Path(__file__).resolve().parents[1]
FIELD_PATH = ROOT / "knowledge/fields/field_catalogue.json"
OUTPUT_PATH = ROOT / "knowledge/research_catalogue/field_scout_results.json"


def main():
    parser = argparse.ArgumentParser(
        description=(
            "Rank fields by transparent metadata, relevance, coverage "
            "and compatibility scores. Scores are NOT alpha predictions."
        )
    )
    parser.add_argument(
        "--region",
        default="CHN",
        help="Region code (normalized; e.g. Twn -> TWN).",
    )
    parser.add_argument("--universe", default=None)
    parser.add_argument("--delay", type=int, default=None)
    parser.add_argument("--field-catalogue", type=Path, default=FIELD_PATH)
    parser.add_argument("--query", help="Keyword query, e.g. 'analyst estimates'")
    parser.add_argument("--category")
    parser.add_argument("--subcategory")
    parser.add_argument("--dataset-id", dest="dataset_id")
    parser.add_argument("--field-type", dest="field_type")
    parser.add_argument("--underutilized", action="store_true")
    parser.add_argument("--min-coverage", type=float)
    parser.add_argument(
        "--verified",
        action="store_true",
        help="Only fields with explicit evidence for the target profile.",
    )
    parser.add_argument("--min-score", type=float)
    parser.add_argument(
        "--limit",
        type=int,
        default=100,
        help="Maximum results to keep (0 keeps all).",
    )
    parser.add_argument("--output", type=Path, default=OUTPUT_PATH)
    args = parser.parse_args()

    config = load_config()
    region = normalize_region(args.region)
    try:
        profile = dict(get_profile(region, config))
    except ValueError:
        if not args.universe:
            parser.error(
                f"No configured profile for {region}; pass --universe and --delay."
            )
        profile = {
            "region": region,
            "universe": args.universe,
            "delay": args.delay if args.delay is not None else 1,
        }
    if args.universe:
        profile["universe"] = args.universe
    if args.delay is not None:
        profile["delay"] = args.delay

    with args.field_catalogue.open(encoding="utf-8") as file:
        catalogue = json.load(file)

    limit = None if args.limit == 0 else args.limit

    report = scout_fields(
        catalogue,
        region=profile["region"],
        universe=profile["universe"],
        delay=profile["delay"],
        query=args.query,
        category=args.category,
        subcategory=args.subcategory,
        dataset_id=args.dataset_id,
        field_type=args.field_type,
        underutilized_only=args.underutilized,
        min_coverage=args.min_coverage,
        verified_only=args.verified,
        min_score=args.min_score,
        limit=limit,
    )

    destination = save_scout_results(report, args.output)

    print(
        f"Scanned {report['total_fields_scanned']} fields; "
        f"{report['field_count']} matched."
    )
    print(f"Saved: {destination}")
    print("\nTop results (metadata priority, not alpha performance):")

    for entry in report["fields"][:20]:
        print(
            f"{entry['total_score']:.3f} | {entry['field_id']} | "
            f"{entry['category']} / {entry['subcategory']} | "
            f"{entry['type']} | {entry['score_semantics']}"
        )


if __name__ == "__main__":
    main()
