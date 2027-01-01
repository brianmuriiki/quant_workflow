"""Read-only, cached, interruption-safe BRAIN field ingestion."""

from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path

import requests

from brain_research.field_intelligence.fields import (
    CATALOGUE_VERSION,
    build_catalogue,
    load_catalogue,
    merge_catalogues,
    save_catalogue,
)


ROOT = Path(__file__).resolve().parents[3]

RAW_CACHE_DIR = (
    ROOT / "knowledge" / "fields" / "catalogues" / "raw" / "fields"
)

FIELD_CATALOGUE_PATH = (
    ROOT / "knowledge" / "fields" / "field_catalogue.json"
)


class FieldIngestionError(Exception):
    pass


class FieldRateLimitError(FieldIngestionError):
    pass


class FieldAuthenticationError(FieldIngestionError):
    """Raised when BRAIN returns HTTP 401 or 403."""


def utc_now():
    return datetime.now(timezone.utc).isoformat()


def configuration_key(region, universe, delay):
    return f"{region}_{universe}_D{delay}"


def raw_cache_path(
    region,
    universe,
    delay,
    dataset_id,
    offset,
):
    key = configuration_key(region, universe, delay)

    return (
        RAW_CACHE_DIR
        / key
        / dataset_id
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
        raise FieldIngestionError(
            f"Invalid field raw cache: {path}"
        ) from exc


def validate_payload(payload, dataset_id=None):
    if not isinstance(payload, dict):
        raise FieldIngestionError(
            "Field response must be a dictionary."
        )

    if (
        not isinstance(payload.get("count"), int)
        or isinstance(payload.get("count"), bool)
        or payload["count"] < 0
    ):
        raise FieldIngestionError(
            "Field response is missing a valid integer count."
        )

    if not isinstance(payload.get("results"), list):
        raise FieldIngestionError(
            "Field response is missing results list."
        )

    for record in payload["results"]:
        if not isinstance(record, dict) or not record.get("id"):
            raise FieldIngestionError(
                "Field response contains an invalid field record."
            )

        if dataset_id:
            dataset = record.get("dataset")

            if isinstance(dataset, dict):
                actual_dataset_id = dataset.get("id")
            else:
                actual_dataset_id = record.get("dataset_id")

            if (
                actual_dataset_id is not None
                and actual_dataset_id != dataset_id
            ):
                raise FieldIngestionError(
                    f"Field {record['id']} belongs to "
                    f"{actual_dataset_id}, not {dataset_id}."
                )

    return payload


def fetch_field_page(
    session,
    base_url,
    region,
    universe,
    delay,
    dataset_id,
    limit,
    offset,
    refresh=False,
):
    """Load a cached page or retrieve one read-only API page."""

    cache_path = raw_cache_path(
        region,
        universe,
        delay,
        dataset_id,
        offset,
    )

    if not refresh:
        cached = load_raw_response(cache_path)

        if cached is not None:
            print(
                f"Using cached field page: "
                f"{dataset_id}, offset={offset}"
            )
            return validate_payload(cached, dataset_id)

    params = {
        "instrumentType": "EQUITY",
        "region": region,
        "delay": delay,
        "universe": universe,
        "dataset.id": dataset_id,
        "limit": limit,
        "offset": offset,
    }

    url = f"{base_url.rstrip('/')}/data-fields"

    print(
        f"Requesting fields: {dataset_id}, "
        f"{region} {universe}, offset={offset}"
    )

    try:
        response = session.get(
            url,
            params=params,
            timeout=(10, 90),
        )
    except requests.RequestException as exc:
        raise FieldIngestionError(
            f"Field request failed: {type(exc).__name__}"
        ) from exc

    if response.status_code == 429:
        raise FieldRateLimitError(
            "BRAIN returned HTTP 429. Stopping without retry."
        )

    if response.status_code in (401, 403):
        raise FieldAuthenticationError(
            f"Authentication or permission error: "
            f"HTTP {response.status_code}"
        )

    if response.status_code != 200:
        raise FieldIngestionError(
            f"Field request failed: HTTP {response.status_code}"
        )

    try:
        payload = response.json()
    except ValueError as exc:
        raise FieldIngestionError(
            "BRAIN returned invalid JSON."
        ) from exc

    validate_payload(payload, dataset_id)

    save_raw_response(payload, cache_path)

    print(
        f"Retrieved {len(payload['results'])} fields. "
        f"Total matching fields: {payload['count']}"
    )

    return payload


def cached_offsets(region, universe, delay, dataset_id):
    """Return sorted integer offsets present in the raw page cache."""

    key = configuration_key(region, universe, delay)
    directory = RAW_CACHE_DIR / key / dataset_id

    if not directory.exists():
        return []

    offsets = []

    for path in directory.glob("offset_*.json"):
        suffix = path.stem.split("offset_", 1)[1]

        if suffix.isdigit():
            offsets.append(int(suffix))

    return sorted(offsets)


def _previous_reported_total(
    catalogue,
    dataset_id,
    region,
    universe,
    delay,
):
    """Find the last persisted reported total for this observation."""

    previous = None

    for record in catalogue.get("ingestion_history", []):
        if record.get("dataset_id") != dataset_id:
            continue

        config = record.get("configuration", {})

        if (
            config.get("region") == region
            and config.get("universe") == universe
            and config.get("delay") == delay
            and isinstance(record.get("reported_total"), int)
        ):
            previous = record["reported_total"]

    return previous


def _dataset_field_count(catalogue, dataset_id):
    return sum(
        1
        for field in catalogue.get("fields", [])
        if field.get("dataset_id") == dataset_id
    )


def _dedupe_page_records(records, already_seen):
    """Deduplicate records by ID, preserving the first occurrence."""

    unique = []
    duplicate_ids = []
    page_seen = set()

    for record in records:
        field_id = str(record["id"])

        if field_id in page_seen or field_id in already_seen:
            duplicate_ids.append(field_id)
            continue

        page_seen.add(field_id)
        unique.append(record)

    return unique, duplicate_ids


def ingest_fields(
    session,
    base_url,
    region,
    universe,
    dataset_id,
    delay=1,
    limit=25,
    max_pages=1,
    refresh=False,
    catalogue_path=FIELD_CATALOGUE_PATH,
):
    """
    Ingest paginated fields for one dataset, one page at a time.

    - Every successfully processed page is merged and persisted immediately.
    - Cached raw pages are reused without API requests and do not consume
      ``max_pages`` (the maximum number of *new* API pages for this run).
    - Ingestion state is recorded in the catalogue history with statuses
      ``in_progress``, ``rate_limited``, ``failed``, ``partial`` or
      ``completed``.
    - HTTP 429, network failures and malformed responses stop the run without
      retrying, preserving all previously persisted progress.
    """

    if not dataset_id or not dataset_id.strip():
        raise ValueError("dataset_id is required.")

    if limit < 1 or max_pages < 1:
        raise ValueError("limit and max_pages must be positive.")

    catalogue_path = Path(catalogue_path)

    if catalogue_path.exists():
        try:
            catalogue = load_catalogue(catalogue_path)
        except (OSError, json.JSONDecodeError) as exc:
            raise FieldIngestionError(
                f"Cannot read field catalogue: {catalogue_path}"
            ) from exc
    else:
        catalogue = {
            "catalogue_version": CATALOGUE_VERSION,
            "generated_at": utc_now(),
            "field_count": 0,
            "fields": [],
            "ingestion_history": [],
        }

    catalogue.setdefault("fields", [])
    catalogue.setdefault("ingestion_history", [])
    catalogue["catalogue_version"] = catalogue.get(
        "catalogue_version", CATALOGUE_VERSION
    )

    configuration = {
        "region": region,
        "universe": universe,
        "delay": delay,
    }

    state_key = (
        f"{configuration_key(region, universe, delay)}/{dataset_id}"
    )

    started_at = utc_now()
    previous_total = _previous_reported_total(
        catalogue, dataset_id, region, universe, delay
    )

    run = {
        "run_id": f"{state_key}:{started_at}",
        "timestamp": started_at,
        "started_at": started_at,
        "updated_at": started_at,
        "finished_at": None,
        "dataset_id": dataset_id,
        "configuration": configuration,
        "page_size": limit,
        "source": "BRAIN /data-fields",
        "status": "in_progress",
        "reported_total": None,
        "previous_reported_total": previous_total,
        "total_changed_from_previous": False,
        "pages_processed": 0,
        "api_pages": 0,
        "cached_pages": 0,
        "offsets": [],
        "api_offsets": [],
        "cached_offsets": [],
        "records_collected": 0,
        "records_from_api": 0,
        "records_from_cache": 0,
        "records_new": 0,
        "duplicates_skipped": 0,
        "duplicate_ids": [],
        "configuration_complete": False,
        "complete": False,
        "completion_reason": None,
        "error": None,
        "catalogue_field_count": len(catalogue["fields"]),
        "dataset_field_count": _dataset_field_count(
            catalogue, dataset_id
        ),
    }

    catalogue["ingestion_history"].append(run)

    ingestion_state = catalogue.setdefault("ingestion_state", {})

    def refresh_summary():
        catalogue["field_count"] = len(catalogue["fields"])
        run["catalogue_field_count"] = catalogue["field_count"]
        run["dataset_field_count"] = _dataset_field_count(
            catalogue, dataset_id
        )
        run["updated_at"] = utc_now()
        ingestion_state[state_key] = {
            "dataset_id": dataset_id,
            "configuration": dict(configuration),
            "last_run_id": run["run_id"],
            "status": run["status"],
            "reported_total": run["reported_total"],
            "configuration_complete": run["configuration_complete"],
            "last_updated": run["updated_at"],
        }
        catalogue["last_ingestion"] = dict(ingestion_state[state_key])

    def persist():
        refresh_summary()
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

    seen_ids = set()
    expected_total = None
    offset = 0
    status = "partial"
    complete = False
    reason = "batch_limit_reached"
    guard_pages = 0

    while True:
        guard_pages += 1

        if guard_pages > 10000:
            finalize(
                "failed",
                reason="pagination_guard_exceeded",
                error="Pagination exceeded safety guard.",
            )
            raise FieldIngestionError(
                "Pagination exceeded safety guard."
            )

        cache_path = raw_cache_path(
            region, universe, delay, dataset_id, offset
        )

        source = None
        payload = None

        if not refresh and cache_path.exists():
            try:
                payload = validate_payload(
                    load_raw_response(cache_path), dataset_id
                )
            except FieldIngestionError as exc:
                finalize("failed", reason="malformed_cache", error=str(exc))
                raise

            source = "cache"
            run["cached_pages"] += 1
        else:
            if run["api_pages"] >= max_pages:
                status = "partial"
                reason = "batch_limit_reached"
                complete = False
                break

            try:
                payload = fetch_field_page(
                    session=session,
                    base_url=base_url,
                    region=region,
                    universe=universe,
                    delay=delay,
                    dataset_id=dataset_id,
                    limit=limit,
                    offset=offset,
                    refresh=refresh,
                )
            except FieldRateLimitError as exc:
                finalize(
                    "rate_limited",
                    reason="http_429",
                    error=str(exc),
                )
                raise
            except FieldIngestionError as exc:
                finalize("failed", reason="request_or_payload_error", error=str(exc))
                raise

            source = "api"
            run["api_pages"] += 1

        count = payload["count"]

        if expected_total is None:
            expected_total = count
            run["reported_total"] = count

            if (
                previous_total is not None
                and previous_total != count
            ):
                run["total_changed_from_previous"] = True
        elif count != expected_total:
            message = (
                "Field count changed during pagination: "
                f"{expected_total} -> {count}. "
                "Stopping to avoid an inconsistent catalogue."
            )
            finalize("failed", reason="total_changed", error=message)
            raise FieldIngestionError(message)

        raw_records = payload["results"]

        unique_records, duplicate_ids = _dedupe_page_records(
            raw_records, seen_ids
        )

        if duplicate_ids:
            run["duplicates_skipped"] += len(duplicate_ids)
            for field_id in duplicate_ids:
                if field_id not in run["duplicate_ids"]:
                    run["duplicate_ids"].append(field_id)

        for record in unique_records:
            seen_ids.add(str(record["id"]))

        records_new = 0

        if unique_records:
            existing_ids = {
                field["id"] for field in catalogue["fields"]
            }

            try:
                incoming = build_catalogue(
                    unique_records,
                    evidence="verified_api",
                )
            except ValueError as exc:
                finalize(
                    "failed",
                    reason="normalization_error",
                    error=str(exc),
                )
                raise FieldIngestionError(str(exc)) from exc

            if catalogue["fields"]:
                catalogue = merge_catalogues(catalogue, incoming)
            else:
                catalogue["fields"] = incoming["fields"]

            # merge_catalogues returns a deep copy, so re-bind the run
            # record inside the updated catalogue.
            run = catalogue["ingestion_history"][-1]
            ingestion_state = catalogue.setdefault("ingestion_state", {})

            records_new = sum(
                1
                for field in catalogue["fields"]
                if field["id"] not in existing_ids
            )

        run["records_collected"] += len(unique_records)
        run["records_new"] += records_new

        if source == "api":
            run["records_from_api"] += len(unique_records)
            run["api_offsets"].append(offset)
        else:
            run["records_from_cache"] += len(unique_records)
            run["cached_offsets"].append(offset)

        run["offsets"].append(offset)
        run["pages_processed"] += 1
        run["status"] = "in_progress"
        run["reported_total"] = expected_total

        # Persist after every successfully processed page.
        refresh_summary()
        save_catalogue(catalogue, catalogue_path)

        page_len = len(raw_records)
        page_end = offset + page_len

        if count == 0:
            status = "completed"
            complete = True
            reason = "reported_total_zero"
            break

        if page_len == 0:
            if offset >= count:
                status = "completed"
                complete = True
                reason = "end_of_pagination"
            else:
                status = "partial"
                reason = "empty_page_before_reported_total"
            break

        if page_end >= count:
            if len(seen_ids) < count:
                status = "partial"
                reason = "unique_count_below_reported_total"
                break

            status = "completed"
            complete = True
            reason = "reported_total_reached"
            break

        if page_len < limit:
            status = "partial"
            reason = "incomplete_final_page"
            break

        offset += limit

        if offset >= count:
            status = "partial"
            reason = "pagination_gap_before_total"
            break

    if status == "completed":
        finalize("completed", complete=True, reason=reason)
    else:
        finalize("partial", complete=False, reason=reason)

    print("\nField ingestion finished.")
    print("Dataset:", dataset_id)
    print("Region:", region)
    print("Universe:", universe)
    print("Status:", run["status"])
    print("Fields collected this run:", run["records_collected"])
    print("New fields added this run:", run["records_new"])
    print("API pages this run:", run["api_pages"])
    print("Cached pages this run:", run["cached_pages"])
    print("Reported total:", run["reported_total"])
    print("Configuration complete:", run["configuration_complete"])
    print("Catalogue fields:", catalogue["field_count"])

    return catalogue
