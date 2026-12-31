
"""BRAIN platform synchronization CLI."""

import argparse

from brain_research.synchronization.synchronizer import (
    synchronize,
)

from brain_research.synchronization.validator import (
    validate_profiles,
)

from brain_research.synchronization.cache import load_json


def main():
    parser = argparse.ArgumentParser(
        description="BRAIN Platform Synchronization"
    )

    actions = parser.add_mutually_exclusive_group(
        required=True
    )

    actions.add_argument(
        "--sync",
        action="store_true",
    )

    actions.add_argument(
        "--discover",
        action="store_true",
    )

    actions.add_argument(
        "--validate",
        action="store_true",
    )

    actions.add_argument(
        "--diff",
        action="store_true",
    )

    args = parser.parse_args()

    print("\n=== BRAIN PLATFORM SYNCHRONIZER ===\n")

    if args.sync:
        synchronize()

    elif args.discover:
        data = load_json("compatibility")

        if data is None:
            print("No local observations found.")
            return

        for region, details in data["regions"].items():
            print(f"\n{region}")

            for universe, info in details["universes"].items():
                print(
                    universe,
                    "datasets:",
                    info["dataset_count"],
                )

    elif args.validate:
        validate_profiles()

    elif args.diff:
        print(
            "Historical snapshots are being maintained "
            "in sync_history.json."
        )
        print(
            "Detailed snapshot comparison will be added "
            "in the next iteration."
        )


if __name__ == "__main__":
    main()
