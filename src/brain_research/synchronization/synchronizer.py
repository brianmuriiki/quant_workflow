"""Local and evidenced BRAIN platform synchronization.

Local synchronization never performs network discovery by default. When an
authenticated session is explicitly supplied with ``discover=True``, only the
read-only ``OPTIONS /simulations`` metadata endpoint is queried. Observed
regions are always evidence-labelled; absence of evidence never becomes proof
that a region is unsupported.
"""

from __future__ import annotations

import time
from datetime import datetime, timezone
from pathlib import Path

from brain_research import regional_intelligence as regional
from brain_research.config import load_config, requested_regions_from_config

from .cache import (
    fingerprint,
    load_json,
    save_json,
)
from .compatibility import build_compatibility


ROOT = Path(__file__).resolve().parents[3]
FIELD_CATALOGUE_PATH = ROOT / "knowledge" / "fields" / "field_catalogue.json"
DATASET_CATALOGUE_PATH = ROOT / "knowledge" / "fields" / "dataset_catalogue.json"
OPERATOR_CATALOGUE_PATH = ROOT / "knowledge" / "metadata" / "operators.json"
CATEGORY_CATALOGUE_PATH = ROOT / "knowledge" / "fields" / "category_catalogue.json"


def utc_now():
    return datetime.now(timezone.utc).isoformat()


def _count_records(path, key=None):
    path = Path(path)
    if not path.exists():
        return 0
    try:
        with path.open(encoding="utf-8") as file:
            data = __import__("json").load(file)
    except (OSError, ValueError):
        return 0
    if isinstance(data, list):
        return len(data)
    if isinstance(data, dict):
        if key and isinstance(data.get(key), list):
            return len(data[key])
        if key and isinstance(data.get(key), int):
            return data[key]
        if isinstance(data.get("fields"), list):
            return len(data["fields"])
        if isinstance(data.get("datasets"), list):
            return len(data["datasets"])
        if isinstance(data.get("category_count"), int):
            return data["category_count"]
    return 0


def _build_compatibility_snapshot(report):
    existing = load_json("compatibility") or build_compatibility()
    compatibility = dict(existing)
    compatibility["regions"] = dict(existing.get("regions") or {})
    compatibility["tested_zero_results"] = dict(
        existing.get("tested_zero_results") or {}
    )
    compatibility["verified_regions"] = list(
        report.get("verified_regions", [])
    )
    compatibility["requested_regions"] = list(
        report.get("requested_regions", [])
    )
    compatibility["region_statuses"] = dict(
        report.get("requested_region_statuses", {})
    )
    compatibility["regional_intelligence_synced_at"] = report.get(
        "generated_at"
    )

    for region, item in (report.get("regions") or {}).items():
        if item.get("status") != "verified":
            continue
        if region in compatibility["regions"]:
            continue
        universes = {}
        for universe, details in (item.get("universes") or {}).items():
            universes[universe] = {
                "dataset_count": details.get("dataset_count") or 0,
                "field_count": details.get("field_count") or 0,
                "delays": list(details.get("delays") or []),
                "status": details.get("status", "verified"),
                "evidence": list(details.get("evidence") or []),
            }
        compatibility["regions"][region] = {
            "region": region,
            "delay": (item.get("delays") or [None])[0],
            "instrument_type": "EQUITY",
            "universes": universes,
            "evidence_level": item.get("evidence_level"),
        }
    return compatibility


def synchronize(
    config=None,
    *,
    session=None,
    base_url=None,
    discover=False,
    options_cache_path=None,
    max_discovery_retries=2,
    backoff_seconds=(1, 2),
    sleep_fn=time.sleep,
):
    config = config or load_config()
    requested_regions = requested_regions_from_config(config)
    if not requested_regions:
        requested_regions = list(regional.REQUESTED_REGIONS)

    inputs = regional.load_local_inputs()
    simulation_options = None
    observed_errors = {}
    network_requests = 0
    discovery_source = "local_catalogue_observations"
    discovery_error = None
    schema = None

    if discover:
        if session is None or not base_url:
            # Never fabricate live verification without a session.
            discovery_source = "local_catalogue_observations_no_session"
        else:
            try:
                schema, parsed = regional.fetch_simulation_options(
                    session,
                    base_url,
                    max_retries=max_discovery_retries,
                    backoff_seconds=backoff_seconds,
                    sleep_fn=sleep_fn,
                )
                simulation_options = parsed
                network_requests = len(parsed.get("request_log") or [])
                discovery_source = "authenticated OPTIONS /simulations"
                if options_cache_path is not None:
                    regional._atomic_save(options_cache_path, {
                        "retrieved_at": utc_now(),
                        "endpoint": "/simulations",
                        "method": "OPTIONS",
                        "schema": schema,
                        "parsed": parsed,
                    })
                else:
                    save_json("simulation_options", {
                        "retrieved_at": utc_now(),
                        "endpoint": "/simulations",
                        "method": "OPTIONS",
                        "parsed": parsed,
                    })
            except regional.RegionalIntelligenceError as exc:
                message = str(exc)
                status = (
                    "temporarily_unavailable"
                    if any(
                        token in message.lower()
                        for token in (
                            "429", "temporarily", "network", "http 5",
                            "401", "403", "authentication", "invalid json",
                        )
                    )
                    else "unchecked"
                )
                discovery_source = "discovery_failed"
                discovery_error = message
                observed_errors = {
                    region: {"status": status, "message": message}
                    for region in requested_regions
                }
    else:
        cached_options = load_json("simulation_options")
        if isinstance(cached_options, dict) and isinstance(
            cached_options.get("parsed"), dict
        ):
            simulation_options = cached_options["parsed"]
            discovery_source = "cached_authenticated_options_schema"

    report = regional.build_regional_intelligence(
        requested_regions,
        dataset_catalogue=inputs.get("dataset_catalogue"),
        field_catalogue=inputs.get("field_catalogue"),
        data_categories=inputs.get("data_categories"),
        simulation_options=simulation_options,
        compatibility=inputs.get("compatibility"),
        observed_errors=observed_errors,
    )
    report["network_calls"] = network_requests
    report["discovery_source"] = discovery_source
    report["discovery_error"] = discovery_error

    compatibility = _build_compatibility_snapshot(report)

    regions_snapshot = {}
    universes_snapshot = {}
    delays_snapshot = {}
    for region, item in sorted((report.get("regions") or {}).items()):
        regions_snapshot[region] = {
            "region": region,
            "status": item.get("status"),
            "evidence_level": item.get("evidence_level"),
            "requested": item.get("requested"),
            "observed_universes": sorted(
                (item.get("universes") or {}).keys()
            ),
            "observed_delays": list(item.get("delays") or []),
            "sources": list(item.get("sources") or []),
            "notes": list(item.get("notes") or []),
        }
        universes_snapshot[region] = sorted(
            (item.get("universes") or {}).keys()
        )
        delays_snapshot[region] = list(item.get("delays") or [])

    sync_status = {
        "schema_version": 1,
        "last_sync": utc_now(),
        "mode": discovery_source,
        "discovery_error": discovery_error,
        "network_requests": network_requests,
        "requested_regions": requested_regions,
        "region_statuses": {
            region: (report.get("regions") or {})[region].get("status")
            for region in requested_regions
            if region in (report.get("regions") or {})
        },
        "verified_regions": list(report.get("verified_regions") or []),
        "summary": dict(report.get("summary") or {}),
        "catalogues": {
            "field_count": _count_records(
                FIELD_CATALOGUE_PATH, "fields"
            ),
            "dataset_count": _count_records(
                DATASET_CATALOGUE_PATH, "datasets"
            ),
            "operator_count": _count_records(OPERATOR_CATALOGUE_PATH),
            "category_count": _count_records(
                CATEGORY_CATALOGUE_PATH, "category_count"
            ),
        },
        "limitations": list(report.get("limitations") or []),
    }

    snapshots = {
        "compatibility": compatibility,
        "regional_intelligence": report,
        "regions": regions_snapshot,
        "universes": universes_snapshot,
        "delays": delays_snapshot,
        "sync_status": sync_status,
    }

    changes = {}
    for name, data in snapshots.items():
        old_data = load_json(name)
        old_hash = fingerprint(old_data) if old_data is not None else None
        new_hash = fingerprint(data)
        if old_hash == new_hash:
            status = "unchanged"
        elif old_data is None:
            status = "created"
        else:
            status = "updated"
        save_json(name, data)
        changes[name] = {
            "status": status,
            "fingerprint": new_hash,
        }
        print(f"{name}: {status}")

    history = load_json("sync_history") or []
    history.append({
        "timestamp": utc_now(),
        "mode": discovery_source,
        "network_requests": network_requests,
        "requested_regions": requested_regions,
        "verified_regions": list(report.get("verified_regions") or []),
        "region_statuses": sync_status["region_statuses"],
        "changes": changes,
    })
    save_json("sync_history", history)

    capabilities = {
        "last_sync": utc_now(),
        "network_discovery_enabled": bool(
            discover and session is not None
        ),
        "network_requests": network_requests,
        "simulation_submission_enabled": False,
        "regions": list(requested_regions),
        "verified_regions": list(report.get("verified_regions") or []),
        "region_statuses": sync_status["region_statuses"],
        "observed_delay": sorted({
            delay
            for item in (report.get("regions") or {}).values()
            for delay in (item.get("delays") or [])
        }),
        "complete_catalogue": False,
        "catalogues": sync_status["catalogues"],
    }
    save_json("capabilities", capabilities)

    print("\nPlatform synchronization completed.")
    print("Mode:", discovery_source)
    print("Network requests:", network_requests)
    print("Requested regions:", len(requested_regions))
    print("Verified regions:", list(report.get("verified_regions") or []))
    print("Simulation submission: DISABLED")

    return changes
