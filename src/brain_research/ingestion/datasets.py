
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
        raise DatasetIngestionError(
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
    """
    Ingest dataset pages into the local catalogue.

    max_pages defaults to 1 for conservative initial ingestion.
    """

    if limit < 1 or max_pages < 1:
        raise ValueError("limit and max_pages must be positive.")

    records = []
    total_count = None
    pages_processed = 0
    offsets = []

    for page_number in range(max_pages):
        offset = page_number * limit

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

        page_records = payload["results"]

        if total_count is None:
            total_count = payload["count"]
        elif payload["count"] != total_count:
            raise DatasetIngestionError(
                "Dataset count changed during pagination. "
                "Stopping to avoid an inconsistent catalogue."
            )

        records.extend(page_records)
        offsets.append(offset)
        pages_processed += 1

        if not page_records:
            break

        if len(records) >= total_count:
            break

        if len(page_records) < limit:
            break

    configuration = {
        "region": region,
        "universe": universe,
        "delay": delay,
    }

    incoming = build_catalogue(
        {"count": len(records), "results": records},
        region,
        universe,
        delay,
    )

    existing = load_catalogue(catalogue_path)

    if existing:
        catalogue = merge_catalogues(existing, incoming)
    else:
        catalogue = incoming

    collected = len(records)
    complete = (
        total_count is not None
        and collected >= total_count
    )

    catalogue["last_ingestion"] = {
        "timestamp": utc_now(),
        "configuration": configuration,
        "pages_processed": pages_processed,
        "offsets": offsets,
        "page_size": limit,
        "reported_total": total_count,
        "records_collected": collected,
        "configuration_complete": complete,
        "source": "BRAIN /data-sets",
    }

    save_catalogue(catalogue, catalogue_path)

    print("\nDataset ingestion completed.")
    print("Region:", region)
    print("Universe:", universe)
    print("Records collected:", collected)
    print("Reported total:", total_count)
    print("Pages processed:", pages_processed)
    print("Configuration complete:", complete)
    print("Catalogue datasets:", catalogue["record_count"])
    print("Simulation submission: DISABLED")

    return catalogue
