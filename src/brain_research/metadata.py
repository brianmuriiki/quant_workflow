
"""Cached, read-only BRAIN metadata discovery."""

import json
from pathlib import Path

import requests


BASE_DIR = Path(__file__).resolve().parents[2]
OUTPUT_DIR = BASE_DIR / "knowledge" / "metadata"

ENDPOINTS = {
    "operators": "/operators",
    "data_categories": "/data-categories",
}


class MetadataDiscoveryError(Exception):
    pass


def load_cached_metadata(name):
    path = OUTPUT_DIR / f"{name}.json"

    if not path.exists():
        return None

    try:
        with path.open(encoding="utf-8") as file:
            return json.load(file)
    except (json.JSONDecodeError, OSError):
        print(f"Invalid cache detected: {name}")
        return None


def save_metadata(name, data):
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    path = OUTPUT_DIR / f"{name}.json"

    temporary_path = path.with_suffix(".json.tmp")

    with temporary_path.open("w", encoding="utf-8") as file:
        json.dump(data, file, indent=2, ensure_ascii=False)

    temporary_path.replace(path)

    print(f"Saved: {path}")


def discover_metadata(
    session: requests.Session,
    base_url: str,
    resources=None,
    force=False,
):
    resources = resources or list(ENDPOINTS.keys())
    results = {}

    for name in resources:
        if name not in ENDPOINTS:
            raise ValueError(f"Unknown metadata resource: {name}")

        # Reuse existing local metadata.
        if not force:
            cached = load_cached_metadata(name)

            if cached is not None:
                count = len(cached) if isinstance(cached, list) else "available"
                print(f"{name}: using local cache ({count})")
                results[name] = cached
                continue

        url = f"{base_url.rstrip('/')}{ENDPOINTS[name]}"

        print(f"Retrieving {name}...")

        try:
            response = session.get(url, timeout=(10, 60))
        except requests.RequestException as exc:
            raise MetadataDiscoveryError(
                f"{name}: network request failed: {type(exc).__name__}"
            ) from exc

        if response.status_code != 200:
            raise MetadataDiscoveryError(
                f"{name}: HTTP {response.status_code}. "
                "Existing cache has been preserved."
            )

        try:
            data = response.json()
        except ValueError as exc:
            raise MetadataDiscoveryError(
                f"{name}: server returned invalid JSON"
            ) from exc

        save_metadata(name, data)
        results[name] = data

        count = len(data) if isinstance(data, list) else "available"
        print(f"{name}: retrieved {count}")

    return results
