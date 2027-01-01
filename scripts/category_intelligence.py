
import argparse

from brain_research.dataset_intelligence.categories import (
    build_and_save,
    search_categories,
)
from brain_research.regional_intelligence import normalize_region


def main():
    parser = argparse.ArgumentParser(
        description="BRAIN category intelligence"
    )

    parser.add_argument("--build", action="store_true")
    parser.add_argument("--search")
    parser.add_argument(
        "--region",
        help="Region code (normalized; e.g. Twn -> TWN).",
    )
    parser.add_argument(
        "--level",
        choices=["category", "subcategory"],
    )

    args = parser.parse_args()

    catalogue = build_and_save()

    if args.search or args.region or args.level:
        results = search_categories(
            catalogue,
            keyword=args.search,
            region=normalize_region(args.region) if args.region else None,
            level=args.level,
        )

        print("\nSEARCH RESULTS:", len(results))

        for item in results:
            print(
                f"{item['id']} | {item['name']} | "
                f"{item['level']} | "
                f"Datasets: {item['dataset_count']} | "
                f"Fields: {item['field_count']} | "
                f"Regions: {', '.join(item['regions'])}"
            )


if __name__ == "__main__":
    main()
