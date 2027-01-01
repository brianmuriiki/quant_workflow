"""CLI for transparent dataset research priority scoring."""

import argparse
import json
from pathlib import Path

from brain_research.config import get_profile, load_config
from brain_research.regional_intelligence import normalize_region
from brain_research.dataset_intelligence.priority import (
    build_priority_report,
    save_priority_report,
)

ROOT = Path(__file__).resolve().parents[1]
DATASET_PATH = ROOT / "knowledge/fields/dataset_catalogue.json"
FIELD_PATH = ROOT / "knowledge/fields/field_catalogue.json"
OUTPUT_PATH = ROOT / "knowledge/research_catalogue/dataset_priority.json"


def read_json(path):
    with Path(path).open("r", encoding="utf-8") as file:
        return json.load(file)


def main():
    parser = argparse.ArgumentParser(
        description=(
            "Build a research-priority report for catalogued datasets. "
            "Scores are metadata-based, not alpha performance."
        )
    )
    parser.add_argument(
        "--region",
        default="CHN",
        help="Region code (normalized; e.g. Twn -> TWN).",
    )
    parser.add_argument("--universe", default=None)
    parser.add_argument("--delay", type=int, default=None)
    parser.add_argument("--datasets", type=Path, default=DATASET_PATH)
    parser.add_argument("--fields", type=Path, default=FIELD_PATH)
    parser.add_argument("--output", type=Path, default=OUTPUT_PATH)
    parser.add_argument("--top", type=int, default=15)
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
    report = build_priority_report(
        read_json(args.datasets),
        read_json(args.fields),
        profile["region"],
        profile["universe"],
        profile["delay"],
    )
    destination = save_priority_report(report, args.output)

    print(f"Datasets scored: {report['dataset_count']}")
    print(f"Saved: {destination}")
    print("\nTop datasets (research priority, not alpha performance):")
    for entry in report["datasets"][: args.top]:
        print(
            f"{entry['priority_rank']:>3}. {entry['dataset_id']:<24} "
            f"score={entry['total_priority_score']:.3f} "
            f"bucket={entry['category_bucket']} "
            f"fields={entry['declared_field_count']} "
            f"ingested={entry['ingestion_status']}"
        )


if __name__ == "__main__":
    main()
