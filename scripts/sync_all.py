"""Full read-only platform synchronization command.

Synchronizes metadata resources, regional OPTIONS evidence, and bounded
dataset/field pages. Never submits simulations. Local mode refreshes evidence
snapshots without network calls.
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
from brain_research.synchronization.multi_region import synchronize_platform
from brain_research.synchronization.synchronizer import synchronize


def build_parser():
    parser = argparse.ArgumentParser(
        description="Run bounded full read-only platform synchronization."
    )
    parser.add_argument("--live", action="store_true")
    parser.add_argument("--config", type=Path, default=None)
    parser.add_argument("--max-configurations", type=int, default=None)
    parser.add_argument("--max-datasets-per-configuration", type=int, default=None)
    parser.add_argument("--dataset-pages", type=int, default=1)
    parser.add_argument("--field-pages", type=int, default=1)
    parser.add_argument("--limit", type=int, default=25)
    parser.add_argument("--refresh", action="store_true")
    parser.add_argument("--json", action="store_true", dest="as_json")
    return parser


def main(argv=None):
    args = build_parser().parse_args(argv)
    config = load_config(args.config)
    if not args.live:
        changes = synchronize(config=config)
        payload = {"mode": "local_snapshot", "changes": changes}
        print(json.dumps(payload, indent=2, ensure_ascii=False) if args.as_json else payload)
        return 0
    base_url = get_base_url()
    session = load_saved_session()
    if session is None:
        print("Error: no saved session. Run scripts/authenticate.py.", file=sys.stderr)
        return 1
    if not validate_session(session, base_url):
        print("Error: saved session invalid/expired.", file=sys.stderr)
        return 1
    try:
        result = synchronize_platform(
            session,
            base_url,
            config=config,
            limit=args.limit,
            max_dataset_pages=args.dataset_pages,
            max_field_pages=args.field_pages,
            max_datasets_per_configuration=args.max_datasets_per_configuration,
            max_configurations=args.max_configurations,
            refresh=args.refresh,
        )
        payload = {
            "network_requests": result.get("network_requests"),
            "plan_targets": len(result.get("plan") or []),
            "metadata_stats": result.get("metadata_stats"),
            "dataset_field_sync": {
                "stopped_reason": (
                    result.get("dataset_field_sync") or {}
                ).get("stopped_reason"),
                "targets": [
                    {
                        "region": item.get("region"),
                        "universe": item.get("universe"),
                        "delay": item.get("delay"),
                        "status": item.get("status"),
                    }
                    for item in (
                        result.get("dataset_field_sync") or {}
                    ).get("targets", [])
                ],
            },
        }
        if args.as_json:
            print(json.dumps(payload, indent=2, ensure_ascii=False))
        else:
            print("Network requests:", payload["network_requests"])
            print("Plan targets considered:", payload["plan_targets"])
            for item in payload["dataset_field_sync"]["targets"]:
                print(
                    f"{item['region']} {item['universe']} "
                    f"D{item['delay']}: {item['status']}"
                )
            if payload["dataset_field_sync"]["stopped_reason"]:
                print("Stopped:", payload["dataset_field_sync"]["stopped_reason"])
        return 0
    except Exception as exc:
        print(f"Sync stopped: {type(exc).__name__}: {exc}", file=sys.stderr)
        return 1
    finally:
        close = getattr(session, "close", None)
        if callable(close):
            close()


if __name__ == "__main__":
    raise SystemExit(main())
