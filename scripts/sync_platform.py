
"""BRAIN platform synchronization CLI."""

import argparse

from brain_research.config import load_config
from brain_research.synchronization.synchronizer import (
    synchronize,
)

from brain_research.synchronization.validator import (
    validate_profiles,
)

from brain_research.synchronization.cache import load_json
from brain_research.synchronization.multi_region import (
    build_sync_plan,
    synchronize_platform,
)
from brain_research.regional_intelligence import load_regional_intelligence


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

    actions.add_argument(
        "--regional",
        action="store_true",
        help="Show evidence-labelled regional intelligence status.",
    )

    actions.add_argument(
        "--plan",
        action="store_true",
        help="Show evidenced synchronization targets (no network).",
    )

    actions.add_argument(
        "--discover-live",
        action="store_true",
        help=(
            "Query read-only OPTIONS /simulations with an authenticated "
            "session and record evidence-labelled region/universe status."
        ),
    )
    actions.add_argument(
        "--full-sync",
        action="store_true",
        help=(
            "Run full read-only metadata, OPTIONS, dataset and field "
            "synchronization with an authenticated session."
        ),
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
        history = load_json("sync_history") or []
        print("Sync history entries:", len(history))
        if history:
            latest = history[-1]
            print("Latest mode:", latest.get("mode"))
            print("Network requests:", latest.get("network_requests"))
            print("Region statuses:", latest.get("region_statuses"))
            print("Changes:")
            for name, change in (latest.get("changes") or {}).items():
                print(
                    f"  {name}: {change.get('status')} "
                    f"({change.get('fingerprint', '')[:12]})"
                )

    elif args.regional:
        report = load_regional_intelligence()
        if report is None:
            print(
                "No regional intelligence snapshot found. "
                "Run sync_platform.py --sync first."
            )
            return
        print("Summary:", report.get("summary"))
        for region in report.get("requested_regions", []):
            item = (report.get("regions") or {}).get(region, {})
            print(
                f"{region}: {item.get('status')} "
                f"({item.get('evidence_level')}) "
                f"universes={sorted((item.get('universes') or {}).keys())}"
            )

    elif args.plan:
        plan = build_sync_plan()
        print("Evidenced sync targets:", len(plan))
        for target in plan:
            print(
                f"{target['region']} {target['universe']} "
                f"D{target['delay']} "
                f"[{target['evidence_status']}]"
            )

    elif args.discover_live:
        from brain_research.authentication import (
            authenticate,
            get_base_url,
        )

        session = authenticate()
        try:
            synchronize(session=session, base_url=get_base_url(),
                        discover=True)
        finally:
            close = getattr(session, "close", None)
            if callable(close):
                close()

    elif args.full_sync:
        from brain_research.authentication import (
            authenticate,
            get_base_url,
        )

        session = authenticate()
        try:
            synchronize_platform(
                session,
                get_base_url(),
                config=load_config(),
            )
        finally:
            close = getattr(session, "close", None)
            if callable(close):
                close()


if __name__ == "__main__":
    main()
