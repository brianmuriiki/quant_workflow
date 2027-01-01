
"""Read-only, cached BRAIN dataset ingestion."""

import json
from datetime import datetime, timezone
from pathlib import Path

import requests

from brain_research.dataset_intelligence.datasets import (
    build_catalogue,
    load_catalogue,
    merge_catalogues,
    save_catalogue,
)


ROOT = Path(__file__).resolve().parents[3]

RAW_CACHE_DIR = (
    ROOT / "knowledge" / "fields" / "catalogues" / "raw" / "datasets"
)

DATASET_CATALOGUE_PATH = (
    ROOT / "knowledge" / "fields" / "dataset_catalogue.json"
)


class DatasetIngestionError(Exception):
    pass


class DatasetRateLimitError(DatasetIngestionError):
    pass


class DatasetAuthenticationError(DatasetIngestionError):
    """Raised when BRAIN returns HTTP 401 or 403."""


def utc_now():
    return datetime.now(timezone.utc).isoformat()


def configuration_key(region, universe, delay):
    return f"{region}_{universe}_D{delay}"


def raw_cache_path(region, universe, delay, offset):
    key = configuration_key(region, universe, delay)

    return (
        RAW_CACHE_DIR
        / key
        / f"offset_{offset}.json"
    )


def save_raw_response(payload, path):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)

    temporary = path.with_suffix(".json.tmp")

    with temporary.open("w", encoding="utf-8") as file:
        json.dump(payload, file, indent=2, ensure_ascii=False)
        file.write("\n")

    temporary.replace(path)


def load_raw_response(path):
    path = Path(path)

    if not path.exists():
        return None

    try:
        with path.open(encoding="utf-8") as file:
            return json.load(file)
    except (OSError, json.JSONDecodeError) as exc:
        raise DatasetIngestionError(
            f"Invalid raw cache: {path}"
        ) from exc


def validate_payload(payload):
    if not isinstance(payload, dict):
        raise DatasetIngestionError(
            "Dataset response must be a dictionary."
        )

    if not isinstance(payload.get("count"), int):
        raise DatasetIngestionError(
            "Dataset response is missing integer count."
        )

    if not isinstance(payload.get("results"), list):
        raise DatasetIngestionError(
            "Dataset response is missing results list."
        )

    for record in payload["results"]:
        if not isinstance(record, dict) or not record.get("id"):
            raise DatasetIngestionError(
                "Dataset response contains an invalid record."
            )

    return payload


def fetch_dataset_page(
    session,
    base_url,
    region,
    universe,
    delay,
    limit,
    offset,
    refresh=False,
):
    """Load a cached page or retrieve one read-only API page."""

    cache_path = raw_cache_path(
        region, universe, delay, offset
    )

    if not refresh:
        cached = load_raw_response(cache_path)

        if cached is not None:
            print(f"Using cached page: offset={offset}")
            return validate_payload(cached)

    params = {
        "instrumentType": "EQUITY",
        "region": region,
        "delay": delay,
        "universe": universe,
        "limit": limit,
        "offset": offset,
    }

    url = f"{base_url.rstrip('/')}/data-sets"

    print(f"Requesting {region} {universe}: offset={offset}")

    try:
        response = session.get(
            url,
            params=params,
            timeout=(10, 90),
        )
    except requests.RequestException as exc:
        raise DatasetIngestionError(
            f"Dataset request failed: {type(exc).__name__}"
        ) from exc

    if response.status_code == 429:
        raise DatasetRateLimitError(
            "BRAIN returned HTTP 429. Stopping without retry."
        )

    if response.status_code in (401, 403):
        raise DatasetAuthenticationError(
            f"Authentication or permission error: HTTP "
            f"{response.status_code}"
        )

    if response.status_code != 200:
        raise DatasetIngestionError(
            f"Dataset request failed: HTTP {response.status_code}"
        )

    try:
        payload = response.json()
    except ValueError as exc:
        raise DatasetIngestionError(
            "BRAIN returned invalid JSON."
        ) from exc

    validate_payload(payload)

    # Cache the original API payload without normalization.
    save_raw_response(payload, cache_path)

    print(
        f"Retrieved {len(payload['results'])} records. "
        f"Total matching datasets: {payload['count']}"
    )

    return payload


def ingest_datasets(
    session,
    base_url,
    region,
    universe,
    delay=1,
    limit=25,
    max_pages=1,
    refresh=False,
    catalogue_path=DATASET_CATALOGUE_PATH,
):
    """Ingest dataset pages interruption-safely into the local catalogue.

    Each successfully retrieved page is merged and persisted immediately so
    HTTP 429, network failures or process interruption preserve prior
    progress. ``max_pages`` bounds new API pages per invocation; cached pages
    can still be consumed without network calls.
    """
    if limit < 1 or max_pages < 1:
        raise ValueError("limit and max_pages must be positive.")

    catalogue_path = Path(catalogue_path)
    try:
        catalogue = load_catalogue(catalogue_path)
    except (OSError, json.JSONDecodeError) as exc:
        raise DatasetIngestionError(
            f"Cannot read dataset catalogue: {catalogue_path}"
        ) from exc

    if catalogue is None:
        catalogue = {
            "schema_version": 2,
            "record_count": 0,
            "complete_field_catalogue": False,
            "datasets": [],
            "ingestion_history": [],
            "ingestion_state": {},
        }
    catalogue.setdefault("datasets", [])
    catalogue.setdefault("ingestion_history", [])
    catalogue.setdefault("ingestion_state", {})

    configuration = {
        "region": region,
        "universe": universe,
        "delay": delay,
    }
    key = configuration_key(region, universe, delay)
    started = utc_now()
    run = {
        "run_id": f"{key}:datasets:{started}",
        "timestamp": started,
        "started_at": started,
        "updated_at": started,
        "finished_at": None,
        "configuration": configuration,
        "page_size": limit,
        "source": "BRAIN /data-sets",
        "status": "in_progress",
        "reported_total": None,
        "pages_processed": 0,
        "api_pages": 0,
        "cached_pages": 0,
        "offsets": [],
        "api_offsets": [],
        "cached_offsets": [],
        "records_collected": 0,
        "records_new": 0,
        "configuration_complete": False,
        "complete": False,
        "completion_reason": None,
        "error": None,
        "catalogue_dataset_count": len(catalogue.get("datasets", [])),
    }
    catalogue["ingestion_history"].append(run)

    def persist():
        catalogue["record_count"] = len(catalogue.get("datasets", []))
        run["catalogue_dataset_count"] = catalogue["record_count"]
        run["updated_at"] = utc_now()
        catalogue["ingestion_state"][key] = {
            "configuration": dict(configuration),
            "last_run_id": run["run_id"],
            "status": run["status"],
            "reported_total": run["reported_total"],
            "configuration_complete": run["configuration_complete"],
            "last_updated": run["updated_at"],
        }
        catalogue["last_ingestion"] = {
            "timestamp": run["started_at"],
            "configuration": configuration,
            "pages_processed": run["pages_processed"],
            "offsets": run["offsets"],
            "page_size": limit,
            "reported_total": run["reported_total"],
            "records_collected": run["records_collected"],
            "configuration_complete": run["configuration_complete"],
            "source": "BRAIN /data-sets",
        }
        save_catalogue(catalogue, catalogue_path)

    def finalize(status, *, complete=False, reason=None, error=None):
        run["status"] = status
        run["complete"] = complete
        run["configuration_complete"] = complete
        run["completion_reason"] = reason
        run["error"] = error
        run["finished_at"] = utc_now()
        persist()

    persist()

    total_count = None
    offset = 0
    status = "partial"
    complete = False
    reason = "batch_limit_reached"

    while True:
        cache_path = raw_cache_path(region, universe, delay, offset)
        source = None
        if not refresh and cache_path.exists():
            try:
                payload = validate_payload(load_raw_response(cache_path))
            except DatasetIngestionError as exc:
                finalize("failed", reason="malformed_cache", error=str(exc))
                raise
            source = "cache"
            run["cached_pages"] += 1
        else:
            if run["api_pages"] >= max_pages:
                break
            try:
                payload = fetch_dataset_page(
                    session=session,
                    base_url=base_url,
                    region=region,
                    universe=universe,
                    delay=delay,
                    limit=limit,
                    offset=offset,
                    refresh=refresh,
                )
            except DatasetRateLimitError as exc:
                finalize("rate_limited", reason="http_429", error=str(exc))
                raise
            except DatasetIngestionError as exc:
                finalize(
                    "failed",
                    reason="request_or_payload_error",
                    error=str(exc),
                )
                raise
            source = "api"
            run["api_pages"] += 1

        page_records = payload["results"]
        count = payload["count"]
        if total_count is None:
            total_count = count
            run["reported_total"] = count
        elif count != total_count:
            message = (
                "Dataset count changed during pagination: "
                f"{total_count} -> {count}. Stopping to avoid an "
                "inconsistent catalogue."
            )
            finalize("failed", reason="total_changed", error=message)
            raise DatasetIngestionError(message)

        existing_ids = {
            str(dataset.get("id"))
            for dataset in catalogue.get("datasets", [])
        }
        incoming = build_catalogue(
            {"count": count, "results": page_records},
            region,
            universe,
            delay,
        )
        base = {
            key_name: value
            for key_name, value in catalogue.items()
            if key_name not in ("schema_version", "record_count",
                                "complete_field_catalogue", "datasets")
        }
        merged = merge_catalogues(catalogue, incoming)
        merged.update(base)
        merged["record_count"] = len(merged.get("datasets", []))
        catalogue = merged
        run = catalogue["ingestion_history"][-1]

        run["pages_processed"] += 1
        run["records_collected"] += len(page_records)
        run["records_new"] += sum(
            1 for dataset in incoming["datasets"]
            if str(dataset.get("id")) not in existing_ids
        )
        run["offsets"].append(offset)
        if source == "api":
            run["api_offsets"].append(offset)
        else:
            run["cached_offsets"].append(offset)
        run["reported_total"] = total_count
        persist()

        page_len = len(page_records)
        if total_count == 0:
            status, complete, reason = "completed", True, "reported_total_zero"
            break
        if page_len == 0:
            if offset >= total_count:
                status, complete, reason = "completed", True, "end_of_pagination"
            else:
                reason = "empty_page_before_reported_total"
            break
        if offset + page_len >= total_count:
            status, complete, reason = "completed", True, "reported_total_reached"
            break
        if page_len < limit:
            reason = "incomplete_final_page"
            break
        offset += limit
        if offset >= total_count:
            reason = "pagination_gap_before_total"
            break

    finalize(status, complete=complete, reason=reason)

    print("\nDataset ingestion completed.")
    print("Region:", region)
    print("Universe:", universe)
    print("Records collected:", run["records_collected"])
    print("Reported total:", total_count)
    print("Pages processed:", run["pages_processed"])
    print("Configuration complete:", complete)
    print("Catalogue datasets:", catalogue["record_count"])
    print("Simulation submission: DISABLED")

    return catalogue
