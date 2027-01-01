
"""Command-line interface for read-only BRAIN field ingestion."""

import argparse
from pathlib import Path

from dotenv import load_dotenv

from brain_research.authentication import authenticate, get_base_url
from brain_research.config import get_profile, load_config
from brain_research.regional_intelligence import normalize_region

from brain_research.ingestion.fields import (
    ingest_fields,
    FieldIngestionError,
)


ROOT = Path(__file__).resolve().parents[1]


def main():
    parser = argparse.ArgumentParser(
        description="Read-only BRAIN field ingestion"
    )

    parser.add_argument(
        "--region",
        default="CHN",
        help="Region code (normalized; e.g. Twn -> TWN).",
    )
    parser.add_argument("--universe", default=None)
    parser.add_argument("--delay", type=int, default=None)

    parser.add_argument(
        "--dataset",
        required=True,
        help="BRAIN dataset ID, e.g. analyst10",
    )

    parser.add_argument(
        "--limit",
        type=int,
        default=25,
    )

    parser.add_argument(
        "--max-pages",
        type=int,
        default=1,
    )

    parser.add_argument(
        "--refresh",
        action="store_true",
        help="Refresh raw response caches",
    )

    args = parser.parse_args()

    if args.limit < 1 or args.max_pages < 1:
        parser.error("--limit and --max-pages must be positive.")

    load_dotenv(ROOT / ".env")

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

    print("\n=== BRAIN FIELD INGESTION ===")
    print("Dataset:", args.dataset)
    print("Region:", profile["region"])
    print("Universe:", profile["universe"])
    print("Delay:", profile["delay"])
    print("Maximum pages:", args.max_pages)
    print("Simulation submission: DISABLED\n")

    session = None

    try:
        session = authenticate()

        catalogue = ingest_fields(
            session=session,
            base_url=get_base_url(),
            region=profile["region"],
            universe=profile["universe"],
            delay=profile["delay"],
            dataset_id=args.dataset,
            limit=args.limit,
            max_pages=args.max_pages,
            refresh=args.refresh,
        )

        print("\nField ingestion successful.")
        print("Catalogue field count:", catalogue["field_count"])

    except FieldIngestionError as exc:
        print("\nField ingestion stopped:", exc)
        raise SystemExit(1)

    finally:
        if session:
            session.close()


if __name__ == "__main__":
    main()
