"""Regional intelligence report and optional read-only discovery CLI.

By default this reads local catalogues/caches and makes zero network calls.
Use ``--discover`` only with a valid authenticated saved session to query
read-only ``OPTIONS /simulations`` and record evidence-labelled results.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from brain_research import regional_intelligence as ri
from brain_research.config import load_config, requested_regions_from_config


def build_parser():
    parser = argparse.ArgumentParser(
        description="Build or discover evidence-labelled regional intelligence."
    )
    parser.add_argument("--config", type=Path, default=None)
    parser.add_argument(
        "--discover",
        action="store_true",
        help="Query read-only OPTIONS /simulations using a saved session.",
    )
    parser.add_argument("--json", action="store_true", dest="as_json")
    parser.add_argument(
        "--write",
        action="store_true",
        help="Persist knowledge/platform/regional_intelligence.json.",
    )
    parser.add_argument(
        "--options-cache",
        type=Path,
        default=ROOT / "knowledge/platform/simulation_options.json",
    )
    return parser


def main(argv=None):
    args = build_parser().parse_args(argv)
    config = load_config(args.config)
    requested = requested_regions_from_config(config) or list(
        ri.REQUESTED_REGIONS
    )

    if args.discover:
        from brain_research.authentication import (
            authenticate,
            get_base_url,
        )

        session = authenticate()
        try:
            report = ri.discover_regional_intelligence(
                session,
                get_base_url(),
                requested_regions=requested,
                options_cache_path=args.options_cache,
            )
        finally:
            close = getattr(session, "close", None)
            if callable(close):
                close()
    else:
        cached_options = None
        if args.options_cache.exists():
            try:
                raw_options = json.loads(
                    args.options_cache.read_text(encoding="utf-8")
                )
                if isinstance(raw_options, dict) and isinstance(
                    raw_options.get("parsed"), dict
                ):
                    cached_options = raw_options["parsed"]
            except (OSError, ValueError):
                cached_options = None
        if cached_options is not None:
            inputs = ri.load_local_inputs()
            report = ri.build_regional_intelligence(
                requested,
                dataset_catalogue=inputs.get("dataset_catalogue"),
                field_catalogue=inputs.get("field_catalogue"),
                data_categories=inputs.get("data_categories"),
                compatibility=inputs.get("compatibility"),
                simulation_options=cached_options,
            )
            report["discovery_source"] = "cached_authenticated_options_schema"
            report["network_calls"] = 0
        else:
            report = ri.build_local_regional_intelligence(requested)

    if args.write or args.discover:
        ri.save_regional_intelligence(report)

    if args.as_json:
        print(json.dumps(report, indent=2, ensure_ascii=False))
        return 0

    print("Requested regions:", len(report["requested_regions"]))
    print("Normalization:", "Twn -> TWN" if "TWN" in requested else "n/a")
    print("Summary:", json.dumps(report["summary"], sort_keys=True))
    print("Verified regions:", ", ".join(report["verified_regions"]) or "none")
    print()
    print("| Region | Status | Evidence level | Universes | Sources |")
    print("|---|---|---|---|---|")
    for region in report["requested_regions"]:
        item = report["regions"].get(region, {})
        universes = ", ".join(sorted((item.get("universes") or {}).keys()))
        sources = ", ".join(item.get("sources") or [])
        print(
            f"| {region} | {item.get('status')} | "
            f"{item.get('evidence_level')} | {universes or '-'} | "
            f"{sources or '-'} |"
        )
    print()
    print("Network calls:", report.get("network_calls", 0))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
