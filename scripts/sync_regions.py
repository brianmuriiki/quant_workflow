"""Synchronize verified region configuration metadata (read-only).

Modes:
- default/--local: refresh local evidence snapshots (no network).
- --live: query OPTIONS /simulations (read-only), then synchronize datasets
  and fields only for evidenced configurations and bounded pages. Supports
  filtering by --region/--universe/--delay and configurable caps. Stops on
  the first auth/429/network error and preserves completed pages.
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
    normalize_region,
)
from brain_research.synchronization.cache import load_json, save_json
from brain_research.synchronization.multi_region import (
    build_sync_plan,
    synchronize_configurations,
)
from brain_research.synchronization.synchronizer import synchronize


def build_parser():
    parser = argparse.ArgumentParser(
        description=(
            "Synchronize region/universe/delay evidence and bounded "
            "dataset/field metadata for verified configurations."
        )
    )
    parser.add_argument("--live", action="store_true")
    parser.add_argument("--config", type=Path, default=None)
    parser.add_argument(
        "--region",
        action="append",
        default=None,
        help="Filter to one region code (repeatable).",
    )
    parser.add_argument("--universe", action="append", default=None)
    parser.add_argument("--delay", type=int, action="append", default=None)
    parser.add_argument("--max-configurations", type=int, default=None)
    parser.add_argument("--max-datasets-per-configuration", type=int, default=None)
    parser.add_argument("--limit", type=int, default=25)
    parser.add_argument("--dataset-pages", type=int, default=1)
    parser.add_argument("--field-pages", type=int, default=1)
    parser.add_argument("--refresh", action="store_true")
    parser.add_argument("--json", action="store_true", dest="as_json")
    return parser


def _filter_plan(plan, args):
    regions = (
        {normalize_region(item) for item in args.region}
        if args.region else None
    )
    universes = set(args.universe) if args.universe else None
    delays = set(args.delay) if args.delay else None
    filtered = []
    for item in plan:
        if regions and item.get("region") not in regions:
            continue
        if universes and item.get("universe") not in universes:
            continue
        if delays and int(item.get("delay", 1)) not in delays:
            continue
        filtered.append(item)
    return filtered


def main(argv=None):
    args = build_parser().parse_args(argv)
    config = load_config(args.config)
    if not args.live:
        changes = synchronize(config=config)
        report = load_regional_intelligence() or {}
        plan = _filter_plan(build_sync_plan(report), args)
        payload = {
            "mode": "local_snapshot",
            "changes": changes,
            "regional_status": report.get("summary"),
            "plan_count": len(plan),
            "plan": plan,
        }
        if args.as_json:
            print(json.dumps(payload, indent=2, ensure_ascii=False))
        else:
            print("Changes:", json.dumps(changes, sort_keys=True))
            print("Filtered sync targets:", len(plan))
            for item in plan:
                print(
                    f"{item['region']} {item['universe']} D{item['delay']} "
                    f"[{item['evidence_status']}]"
                )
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
        changes = synchronize(
            config=config,
            session=session,
            base_url=base_url,
            discover=True,
        )
        report = load_regional_intelligence() or {}
        plan = _filter_plan(build_sync_plan(report), args)
        if args.max_configurations is not None:
            plan = plan[: max(0, int(args.max_configurations))]
        temp_status = ROOT / "knowledge" / "platform" / "_regional_sync_status.tmp.json"
        data_report = synchronize_configurations(
            session,
            base_url,
            plan,
            limit=args.limit,
            max_dataset_pages=args.dataset_pages,
            max_field_pages=args.field_pages,
            max_datasets_per_configuration=args.max_datasets_per_configuration,
            refresh=args.refresh,
            status_path=temp_status,
        )
        try:
            temp_status.unlink()
        except OSError:
            pass
        status = load_json("sync_status") or {}
        status["dataset_field_sync"] = data_report
        status["last_dataset_field_sync"] = data_report.get("generated_at")
        status["dataset_field_target_count"] = len(plan)
        status["network_requests"] = int(
            status.get("network_requests") or 0
        ) + int(data_report.get("network_requests_upper_bound") or 0)
        save_json("sync_status", status)
        payload = {
            "mode": "authenticated_regional_sync",
            "changes": changes,
            "plan_count": len(plan),
            "dataset_field_sync": data_report,
            "regional_summary": report.get("summary"),
        }
        if args.as_json:
            print(json.dumps(payload, indent=2, ensure_ascii=False))
        else:
            print("Targets attempted:", len(plan))
            for target in data_report.get("targets", []):
                print(
                    f"{target.get('region')} {target.get('universe')} "
                    f"D{target.get('delay')}: {target.get('status')}"
                )
            if data_report.get("stopped_reason"):
                print("Stopped:", data_report["stopped_reason"])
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
