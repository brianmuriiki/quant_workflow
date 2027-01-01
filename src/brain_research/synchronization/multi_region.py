"""Multi-region synchronization planning and bounded catalogue ingestion.

All helpers are read-only with respect to BRAIN unless a session is supplied
and a live sync function is explicitly invoked. Sync plans are derived from
evidenced regional intelligence, never from unverified assumptions.
"""

from __future__ import annotations

import json
import time
from datetime import datetime, timezone
from pathlib import Path

from brain_research.ingestion.datasets import (
    DatasetAuthenticationError,
    DatasetIngestionError,
    DatasetRateLimitError,
    ingest_datasets,
)
from brain_research.ingestion.fields import (
    FIELD_CATALOGUE_PATH,
    FieldAuthenticationError,
    FieldIngestionError,
    FieldRateLimitError,
    configuration_key,
    ingest_fields,
)
from brain_research.regional_intelligence import load_regional_intelligence


ROOT = Path(__file__).resolve().parents[3]
SYNC_STATUS_PATH = ROOT / "knowledge" / "platform" / "sync_status.json"


def utc_now():
    return datetime.now(timezone.utc).isoformat()


def build_sync_plan(regional_report=None, *, include_unverified=False):
    """Build a list of configuration targets from evidenced universes.

    Each item records the evidence source and status so callers can never
    confuse a planned target with a verified result.
    """
    report = regional_report or load_regional_intelligence() or {}
    plan = []

    for region, item in sorted((report.get("regions") or {}).items()):
        if not isinstance(item, dict):
            continue
        status = item.get("status")
        if status != "verified" and not include_unverified:
            continue
        for universe, universe_info in sorted(
            (item.get("universes") or {}).items()
        ):
            delays = universe_info.get("delays") or item.get("delays") or []
            for delay in delays:
                plan.append({
                    "region": region,
                    "universe": universe,
                    "delay": int(delay),
                    "evidence_status": (
                        "verified" if status == "verified" else "unverified"
                    ),
                    "evidence": universe_info.get("evidence") or [],
                })
    return plan


def _atomic_json(path, data):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_text(
        json.dumps(data, indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )
    temporary.replace(path)
    return path


def _datasets_to_sync(datasets, target, catalogue_path, refresh):
    """Order datasets so each bounded pass continues where the last stopped.

    Never-synced datasets come first, then the least recently synced. Complete
    ones are left out unless refreshing.
    """
    try:
        with Path(catalogue_path).open(encoding="utf-8") as file:
            state = json.load(file).get("ingestion_state") or {}
    except (OSError, ValueError):
        state = {}
    prefix = configuration_key(
        target.get("region"), target.get("universe"), target.get("delay", 1)
    )
    pending = []
    for dataset in datasets:
        known = state.get(f"{prefix}/{dataset.get('id')}") or {}
        if refresh or not known.get("configuration_complete"):
            pending.append((known.get("last_updated") or "", dataset))
    return [dataset for _, dataset in sorted(pending, key=lambda x: x[0])]


def _stop_kind(exc):
    if isinstance(exc, (DatasetRateLimitError, FieldRateLimitError)):
        return "rate_limited"
    if isinstance(exc, (DatasetAuthenticationError, FieldAuthenticationError)):
        return "auth_expired"
    return "error"


def synchronize_configurations(
    session,
    base_url,
    plan,
    *,
    limit=25,
    max_dataset_pages=1,
    max_field_pages=1,
    dataset_catalogue_path=None,
    field_catalogue_path=None,
    refresh=False,
    max_datasets_per_configuration=None,
    status_path=SYNC_STATUS_PATH,
):
    """Synchronize datasets and fields for evidenced configurations.

    Stops immediately on HTTP 429, auth errors, network errors or 5xx without
    retrying catalog POST-like operations. Progress is persisted page by page
    by the ingestion modules. Returns an evidence-recorded summary.
    """
    results = []
    network_requests = 0
    stopped_reason = None
    stopped_kind = None

    for target in plan:
        region = target.get("region")
        universe = target.get("universe")
        delay = target.get("delay", 1)
        entry = {
            "region": region,
            "universe": universe,
            "delay": delay,
            "status": "pending",
            "datasets": None,
            "fields": [],
            "stopped_reason": None,
        }

        dataset_kwargs = {
            "session": session,
            "base_url": base_url,
            "region": region,
            "universe": universe,
            "delay": delay,
            "limit": limit,
            "max_pages": max_dataset_pages,
            "refresh": refresh,
        }
        if dataset_catalogue_path is not None:
            dataset_kwargs["catalogue_path"] = dataset_catalogue_path

        try:
            catalogue = ingest_datasets(**dataset_kwargs)
            dataset_run = (
                catalogue.get("ingestion_history") or [{}]
            )[-1]
            network_requests += int(dataset_run.get("api_pages") or 0)
            last = catalogue.get("last_ingestion") or {}
            entry["datasets"] = {
                "reported_total": last.get("reported_total"),
                "records_collected": last.get("records_collected"),
                "configuration_complete": last.get(
                    "configuration_complete"
                ),
                "catalogue_dataset_count": catalogue.get("record_count"),
            }
            datasets_for_config = [
                dataset for dataset in catalogue.get("datasets", [])
                if any(
                    observation.get("region") == region
                    and observation.get("universe") == universe
                    and observation.get("delay") == delay
                    and observation.get("evidence")
                    for observation in dataset.get("compatibility", [])
                )
            ]
        except (DatasetRateLimitError, DatasetIngestionError) as exc:
            entry["status"] = "stopped"
            entry["stopped_reason"] = f"{type(exc).__name__}: {exc}"
            stopped_reason = entry["stopped_reason"]
            stopped_kind = _stop_kind(exc)
            results.append(entry)
            break

        if max_datasets_per_configuration is not None:
            datasets_for_config = _datasets_to_sync(
                datasets_for_config,
                target,
                field_catalogue_path or FIELD_CATALOGUE_PATH,
                refresh,
            )[:max_datasets_per_configuration]

        for dataset in datasets_for_config:
            dataset_id = dataset.get("id")
            if not dataset_id:
                continue
            field_kwargs = {
                "session": session,
                "base_url": base_url,
                "region": region,
                "universe": universe,
                "dataset_id": dataset_id,
                "delay": delay,
                "limit": limit,
                "max_pages": max_field_pages,
                "refresh": refresh,
            }
            if field_catalogue_path is not None:
                field_kwargs["catalogue_path"] = field_catalogue_path
            try:
                field_catalogue = ingest_fields(**field_kwargs)
                field_run = (
                    field_catalogue.get("ingestion_history") or [{}]
                )[-1]
                network_requests += int(field_run.get("api_pages") or 0)
                entry["fields"].append({
                    "dataset_id": dataset_id,
                    "status": field_run.get("status"),
                    "configuration_complete": field_run.get(
                        "configuration_complete"
                    ),
                    "records_collected": field_run.get(
                        "records_collected"
                    ),
                    "reported_total": field_run.get("reported_total"),
                    "api_pages": int(field_run.get("api_pages") or 0),
                })
            except (FieldRateLimitError, FieldIngestionError) as exc:
                entry["status"] = "stopped"
                entry["stopped_reason"] = f"{type(exc).__name__}: {exc}"
                entry["fields"].append({
                    "dataset_id": dataset_id,
                    "status": "stopped",
                    "error": str(exc),
                })
                stopped_reason = entry["stopped_reason"]
                stopped_kind = _stop_kind(exc)
                results.append(entry)
                break
        else:
            entry["status"] = "synced"
            results.append(entry)
            continue

        if stopped_reason:
            break

    sync_report = {
        "generated_at": utc_now(),
        "network_requests_upper_bound": network_requests,
        "stopped_reason": stopped_reason,
        "stopped_kind": stopped_kind,
        "targets": results,
        "evidence_basis": (
            "bounded read-only catalogue ingestion; stopped on first error"
        ),
    }
    if status_path is not None:
        _atomic_json(status_path, sync_report)
    return sync_report


def synchronize_platform(
    session,
    base_url,
    config=None,
    *,
    metadata_resources=("operators", "data_categories"),
    metadata_force=False,
    options_cache_path=None,
    limit=25,
    max_dataset_pages=1,
    max_field_pages=1,
    max_datasets_per_configuration=None,
    refresh=False,
    max_discovery_retries=2,
    backoff_seconds=(1, 2),
    sleep_fn=time.sleep,
    status_path=None,
    max_configurations=None,
):
    """Full read-only multi-resource BRAIN synchronization.

    Sequence: metadata (operators/categories) -> authenticated
    ``OPTIONS /simulations`` regional evidence -> dataset/field ingestion for
    evidenced configurations only. Stops on the first auth/rate-limit/network
    or unexpected error; each ingestion module persists completed pages
    atomically before any error. Never submits simulations.
    """
    from brain_research.metadata import discover_metadata
    from brain_research.regional_intelligence import (
        RegionalIntelligenceError,
        load_regional_intelligence,
    )
    from brain_research.synchronization.cache import load_json, save_json
    from brain_research.synchronization.synchronizer import (
        synchronize as synchronize_snapshots,
    )

    resources = list(metadata_resources or [])
    metadata_stats = {}
    metadata = discover_metadata(
        session,
        base_url,
        resources=resources,
        force=metadata_force,
        stats=metadata_stats,
    )

    changes = synchronize_snapshots(
        config=config,
        session=session,
        base_url=base_url,
        discover=True,
        options_cache_path=options_cache_path,
        max_discovery_retries=max_discovery_retries,
        backoff_seconds=backoff_seconds,
        sleep_fn=sleep_fn,
    )
    snapshot_status = load_json("sync_status") or {}
    if snapshot_status.get("discovery_error"):
        raise RegionalIntelligenceError(
            "Live region discovery failed: "
            + str(snapshot_status["discovery_error"])
        )

    regional_report = (
        load_regional_intelligence()
        or load_json("regional_intelligence")
        or {}
    )
    plan = build_sync_plan(regional_report)
    if max_configurations is not None:
        plan = plan[: max(0, int(max_configurations))]
    data_report = synchronize_configurations(
        session,
        base_url,
        plan,
        limit=limit,
        max_dataset_pages=max_dataset_pages,
        max_field_pages=max_field_pages,
        max_datasets_per_configuration=max_datasets_per_configuration,
        refresh=refresh,
        status_path=status_path,
    )

    total_network_requests = (
        int(metadata_stats.get("network_requests") or 0)
        + int(snapshot_status.get("network_requests") or 0)
        + int(data_report.get("network_requests_upper_bound") or 0)
    )
    snapshot_status["mode"] = "authenticated_full_sync"
    snapshot_status["metadata_sync"] = {
        "resources": metadata_stats.get("resources") or {},
        "network_requests": int(
            metadata_stats.get("network_requests") or 0
        ),
        "record_counts": {
            name: (
                len(value) if isinstance(value, list) else None
            )
            for name, value in metadata.items()
        },
    }
    snapshot_status["dataset_field_sync"] = data_report
    snapshot_status["plan_target_count"] = len(plan)
    snapshot_status["network_requests"] = total_network_requests
    save_json("sync_status", snapshot_status)

    capabilities = load_json("capabilities") or {}
    capabilities.update({
        "last_sync": utc_now(),
        "network_discovery_enabled": True,
        "network_requests": total_network_requests,
        "simulation_submission_enabled": False,
        "metadata_resources_synchronized": resources,
        "dataset_field_targets_synced": len(data_report.get("targets") or []),
    })
    save_json("capabilities", capabilities)

    return {
        "changes": changes,
        "metadata": metadata,
        "metadata_stats": metadata_stats,
        "plan": plan,
        "dataset_field_sync": data_report,
        "network_requests": total_network_requests,
        "sync_status": snapshot_status,
    }
