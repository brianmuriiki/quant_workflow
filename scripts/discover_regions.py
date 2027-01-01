"""Discover BRAIN regions/universes/delays via a read-only OPTIONS request.

Never submits simulations. Live discovery requires an existing valid saved
session; it never performs interactive Persona verification or prints
cookies/tokens.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from brain_research.authentication import (
    get_base_url,
    load_saved_session,
    validate_session,
)
from brain_research.config import load_config
from brain_research.regional_intelligence import (
    load_regional_intelligence,
)
from brain_research.synchronization.synchronizer import synchronize


def build_parser():
    parser = argparse.ArgumentParser(
        description=(
            "Inspect or refresh evidence-labelled region/universe/delay "
            "availability using read-only platform metadata."
        )
    )
    parser.add_argument(
        "--live",
        action="store_true",
        help="Query OPTIONS /simulations with the saved session.",
    )
    parser.add_argument("--config", type=Path, default=None)
    parser.add_argument("--json", action="store_true", dest="as_json")
    return parser


def _print_report(report, as_json):
    if as_json:
        print(json.dumps(report, indent=2, ensure_ascii=False))
        return
    print("Discovery source:", report.get("discovery_source"))
    print("Network calls:", report.get("network_calls"))
    print(
        "Requested regions:",
        ", ".join(report.get("requested_regions") or []),
    )
    summary = report.get("summary") or {}
    print("Summary:", json.dumps(summary, sort_keys=True))
    for region in report.get("requested_regions") or []:
        item = (report.get("regions") or {}).get(region, {})
        universes = item.get("universes") or {}
        universe_bits = []
        for name, details in sorted(universes.items()):
            delays = details.get("delays") or []
            universe_bits.append(
                f"{name}(D{','.join(str(d) for d in delays)})"
            )
        print(
            f"{region}: {item.get('status')} "
            f"[{item.get('evidence_level')}] "
            f"universes={', '.join(universe_bits) or '-'}"
        )


def main(argv=None):
    args = build_parser().parse_args(argv)
    config = load_config(args.config)
    if args.live:
        base_url = get_base_url()
        session = load_saved_session()
        if session is None:
            print(
                "Error: no saved session found. Run scripts/authenticate.py.",
                file=sys.stderr,
            )
            return 1
        if not validate_session(session, base_url):
            print(
                "Error: saved session is invalid/expired. Run "
                "scripts/authenticate.py interactively.",
                file=sys.stderr,
            )
            return 1
        try:
            synchronize(
                config=config,
                session=session,
                base_url=base_url,
                discover=True,
            )
        except Exception as exc:
            print(f"Discovery stopped: {type(exc).__name__}: {exc}", file=sys.stderr)
            return 1
        finally:
            close = getattr(session, "close", None)
            if callable(close):
                close()
    report = load_regional_intelligence()
    if report is None:
        print(
            "No regional intelligence snapshot found. Run with --live.",
            file=sys.stderr,
        )
        return 1
    _print_report(report, args.as_json)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
