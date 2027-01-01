"""Regional platform intelligence with explicit evidence states.

This module never turns absence of evidence into proof of unsupported regions.
Every requested region receives a status derived from recorded evidence:

* ``verified``: authenticated simulation options or recorded API observations
  provide at least one usable universe/delay.
* ``metadata_only``: the region appears in category metadata but has no
  universe-level API observation.
* ``unchecked``: no local or live evidence has been collected yet.
* ``unsupported``: an authenticated API explicitly rejected the region or a
  successfully parsed options schema omits it.
* ``temporarily_unavailable``: discovery hit 429/5xx/auth/network limits.
"""

from __future__ import annotations

import json
import time
from datetime import datetime, timezone
from pathlib import Path

import requests

ROOT = Path(__file__).resolve().parents[2]

DEFAULT_REGIONAL_REPORT_PATH = (
    ROOT / "knowledge" / "platform" / "regional_intelligence.json"
)
DEFAULT_DATASET_CATALOGUE_PATH = (
    ROOT / "knowledge" / "fields" / "dataset_catalogue.json"
)
DEFAULT_FIELD_CATALOGUE_PATH = (
    ROOT / "knowledge" / "fields" / "field_catalogue.json"
)
DEFAULT_CATEGORY_PATH = (
    ROOT / "knowledge" / "metadata" / "data_categories.json"
)
DEFAULT_COMPATIBILITY_PATH = (
    ROOT / "knowledge" / "platform" / "compatibility.json"
)

REQUESTED_REGIONS = (
    "CHN",
    "ASI",
    "USA",
    "GLB",
    "GBR",
    "EUR",
    "TWN",
    "AMR",
    "HKG",
    "DEU",
    "IND",
    "ALL",
)

REGION_ALIASES = {
    "TWN": "TWN",
    "TAIWAN": "TWN",
    "CHINA": "CHN",
    "ASIA": "ASI",
    "UNITEDSTATES": "USA",
    "UNITED_STATES": "USA",
    "GLOBAL": "GLB",
    "UNITEDKINGDOM": "GBR",
    "UNITED_KINGDOM": "GBR",
    "EUROPE": "EUR",
    "AMERICAS": "AMR",
    "HONGKONG": "HKG",
    "HONG_KONG": "HKG",
    "GERMANY": "DEU",
    "INDIA": "IND",
    "ALL": "ALL",
}

STATUSES = (
    "verified",
    "metadata_only",
    "unchecked",
    "unsupported",
    "temporarily_unavailable",
)


class RegionalIntelligenceError(Exception):
    pass


def utc_now():
    return datetime.now(timezone.utc).isoformat()


def normalize_region(value):
    if value is None:
        raise ValueError("Region identifier is required.")
    text = str(value).strip()
    if not text:
        raise ValueError("Region identifier is required.")
    upper = text.upper()
    compact = (
        upper.replace(" ", "")
        .replace("-", "")
        .replace("_", "")
    )
    if upper in REGION_ALIASES:
        return REGION_ALIASES[upper]
    if compact in REGION_ALIASES:
        return REGION_ALIASES[compact]
    # All BRAIN region identifiers are short alphabetic codes; uppercase is
    # the canonical representation (including Twn -> TWN).
    return upper


def normalize_regions(regions):
    normalized = []
    for value in regions or []:
        try:
            canonical = normalize_region(value)
        except ValueError:
            continue
        if canonical not in normalized:
            normalized.append(canonical)
    return normalized


def _load_json(path, fallback=None):
    path = Path(path)
    if not path.exists():
        return fallback
    try:
        with path.open(encoding="utf-8") as file:
            return json.load(file)
    except (OSError, json.JSONDecodeError):
        return fallback


def _atomic_save(path, data):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(path.suffix + ".tmp")
    with temporary.open("w", encoding="utf-8") as file:
        json.dump(data, file, indent=2, ensure_ascii=False)
        file.write("\n")
    temporary.replace(path)
    return path


def save_regional_intelligence(
    report, path=DEFAULT_REGIONAL_REPORT_PATH
):
    return _atomic_save(path, report)


def load_regional_intelligence(path=DEFAULT_REGIONAL_REPORT_PATH):
    return _load_json(path)


def _choice_values(node):
    """Extract normalized choice values from a DRF-style choice node."""
    values = []

    def add(value):
        if value is None:
            return
        if isinstance(value, dict):
            if "value" in value:
                add(value["value"])
                return
            if "id" in value and not any(
                key in value
                for key in ("children", "choices", "choice")
            ):
                add(value["id"])
                return
            for key in ("children", "choices", "choice"):
                if key in value:
                    add(value[key])
                    return
            return
        if isinstance(value, (list, tuple)):
            for item in value:
                add(item)
            return
        text = str(value).strip()
        if not text:
            return
        if text not in values:
            values.append(text)

    add(node)
    return values


def _find_child(settings_children, *names):
    wanted = {name.lower() for name in names}
    if not isinstance(settings_children, dict):
        return None
    for key, value in settings_children.items():
        if str(key).lower() in wanted:
            return value
        if isinstance(value, dict):
            label = str(value.get("label") or "").lower()
            if label in wanted or label.replace(" ", "") in wanted:
                return value
    return None


_CONTEXT_WRAPPERS = {
    "instrumenttype",
    "instrument_type",
    "instrument type",
    "region",
    "universe",
    "delay",
    "neutralization",
}


def _descend_context(node, context_value):
    """Find nested choice branches keyed by a context value."""
    if not isinstance(node, dict):
        return []
    target = str(context_value).lower()
    for key, value in node.items():
        if str(key).lower() == target:
            return [value]
    found = []
    for key, value in node.items():
        if str(key).lower() in _CONTEXT_WRAPPERS:
            found.extend(_descend_context(value, context_value))
    # Some schemas omit context wrapper names and nest directly by codes.
    if not found:
        for value in node.values():
            if isinstance(value, dict):
                nested = _descend_context(value, context_value)
                if nested:
                    found.extend(nested)
    return found


def _context_choices(choice_node, *path_values):
    """Walk a nested choices mapping using a list of context values."""
    nodes = [choice_node]

    for context_value in path_values:
        next_nodes = []
        for node in nodes:
            next_nodes.extend(_descend_context(node, context_value))
        nodes = next_nodes
        if not nodes:
            return []
    values = []
    for node in nodes:
        for value in _choice_values(node):
            if value not in values:
                values.append(value)
    return values


def parse_simulation_options_schema(schema):
    """Parse ``OPTIONS /simulations`` into region/universe/delay maps.

    BRAIN's DRF schema nests dependent choices (universe depends on region,
    delay may depend on universe). This parser accepts both nested and flat
    choice shapes and never invents options that are not in the payload.
    """
    if not isinstance(schema, dict):
        raise RegionalIntelligenceError(
            "Simulation options schema must be a JSON object."
        )

    actions = schema.get("actions")
    post = None
    if isinstance(actions, dict):
        post = actions.get("POST") or actions.get("post")
    if not isinstance(post, dict):
        post = schema
    settings = post.get("settings") if isinstance(post, dict) else None
    if not isinstance(settings, dict):
        raise RegionalIntelligenceError(
            "Simulation options schema has no settings object."
        )

    children = settings.get("children")
    if not isinstance(children, dict):
        children = settings

    instrument_node = _find_child(
        children, "instrumentType", "instrument_type", "instrument type"
    )
    region_node = _find_child(children, "region", "regions")
    universe_node = _find_child(
        children, "universe", "universes", "universeType"
    )
    delay_node = _find_child(children, "delay", "delays")
    neutralization_node = _find_child(
        children, "neutralization", "neutralizations"
    )

    instrument_values = _choice_values(
        instrument_node.get("choices") if isinstance(instrument_node, dict)
        else instrument_node
    )
    instrument = "EQUITY"
    if instrument_values:
        for value in instrument_values:
            if str(value).upper() == "EQUITY":
                instrument = value
                break

    region_choices = (
        region_node.get("choices") if isinstance(region_node, dict)
        else region_node
    )
    regions = _context_choices(region_choices, instrument)
    if not regions:
        # Some schemas expose region choices directly at instrument level.
        regions = _choice_values(region_choices)

    universe_choices = (
        universe_node.get("choices")
        if isinstance(universe_node, dict)
        else universe_node
    )
    delay_choices = (
        delay_node.get("choices") if isinstance(delay_node, dict)
        else delay_node
    )
    neutralization_choices = (
        neutralization_node.get("choices")
        if isinstance(neutralization_node, dict)
        else neutralization_node
    )

    universes_by_region = {}
    delays_by_region = {}
    neutralizations_by_region = {}

    for region in regions:
        code = normalize_region(region)

        region_universes = _context_choices(
            universe_choices, instrument, code
        )
        if not region_universes:
            region_universes = _context_choices(
                universe_choices, instrument, region
            )

        # A flat list of universes may be returned for all regions; only use
        # it when the schema is clearly not region-scoped.
        if not region_universes and isinstance(universe_choices, list):
            region_universes = _choice_values(universe_choices)
        elif (
            not region_universes
            and isinstance(universe_choices, dict)
            and not any(
                str(key).lower() == str(code).lower()
                for key in _walk_dict_keys(universe_choices)
            )
        ):
            flat = _choice_values(universe_choices)
            if flat and all(" " not in str(item) for item in flat) and len(
                region_universes
            ) == 0:
                # Likely a direct {value: label} choice mapping under
                # instrumentType rather than a region map.
                if not isinstance(universe_choices.get(instrument), dict):
                    region_universes = flat

        region_universes = sorted(
            {str(value) for value in region_universes if str(value).strip()}
        )
        universes_by_region[code] = region_universes

        region_delays = _context_choices(
            delay_choices, instrument, code
        )
        if not region_delays and region_universes:
            region_delays = _context_choices(
                delay_choices,
                instrument,
                code,
                region_universes[0],
            )
        if not region_delays and isinstance(delay_choices, list):
            region_delays = _choice_values(delay_choices)
        delays_by_region[code] = sorted({
            _coerce_delay(value)
            for value in region_delays
            if _coerce_delay(value) is not None
        })

        region_neutralizations = _context_choices(
            neutralization_choices, instrument, code
        )
        if not region_neutralizations and isinstance(
            neutralization_choices, list
        ):
            region_neutralizations = _choice_values(
                neutralization_choices
            )
        neutralizations_by_region[code] = sorted({
            str(value)
            for value in region_neutralizations
            if str(value).strip()
        })

    if not regions:
        raise RegionalIntelligenceError(
            "Could not extract region choices from simulation options."
        )

    return {
        "source": "OPTIONS /simulations",
        "instrument_type": instrument,
        "regions": sorted(universes_by_region),
        "universes_by_region": universes_by_region,
        "delays_by_region": delays_by_region,
        "neutralizations_by_region": neutralizations_by_region,
        "complete_schema": True,
    }


def _walk_dict_keys(node):
    if isinstance(node, dict):
        for key, value in node.items():
            yield key
            yield from _walk_dict_keys(value)
    elif isinstance(node, list):
        for item in node:
            yield from _walk_dict_keys(item)


def _coerce_delay(value):
    if isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        return int(value) if float(value).is_integer() else None
    text = str(value).strip()
    if text.isdigit():
        return int(text)
    return None


def _region_metadata_presence(data_categories):
    """Return region codes present in category metadata."""
    present = set()
    if isinstance(data_categories, dict):
        data_categories = data_categories.get("results") or data_categories.get("data") or []
    if not isinstance(data_categories, list):
        return present
    for record in data_categories:
        if not isinstance(record, dict):
            continue
        raw = record.get("region")
        if isinstance(raw, str):
            raw = [raw]
        if isinstance(raw, list):
            for item in raw:
                if isinstance(item, str) and item.strip():
                    present.add(normalize_region(item))
    return present


def _observation_counts(dataset_catalogue, field_catalogue):
    """Aggregate verified compatibility evidence per region/universe/delay."""
    counts = {}

    def add(region, universe, delay, source):
        if not region or not universe or delay is None:
            return
        key = (normalize_region(region), str(universe), int(delay))
        entry = counts.setdefault(
            key,
            {
                "region": key[0],
                "universe": key[1],
                "delay": key[2],
                "dataset_observations": 0,
                "field_observations": 0,
                "sources": [],
            },
        )
        if source == "dataset":
            entry["dataset_observations"] += 1
        else:
            entry["field_observations"] += 1
        if source not in entry["sources"]:
            entry["sources"].append(source)

    for dataset in (dataset_catalogue or {}).get("datasets", []):
        for observation in dataset.get("compatibility", []) or []:
            if not isinstance(observation, dict):
                continue
            if not observation.get("evidence"):
                continue
            add(
                observation.get("region"),
                observation.get("universe"),
                observation.get("delay"),
                "dataset",
            )

    for field in (field_catalogue or {}).get("fields", []):
        for observation in field.get("compatibility", []) or []:
            if not isinstance(observation, dict):
                continue
            if not observation.get("evidence"):
                continue
            add(
                observation.get("region"),
                observation.get("universe"),
                observation.get("delay"),
                "field",
            )

    return counts


def _compatibility_observations(compatibility):
    rows = []
    if not isinstance(compatibility, dict):
        return rows
    for region, details in (compatibility.get("regions") or {}).items():
        if not isinstance(details, dict):
            continue
        delay = details.get("delay")
        for universe, info in (details.get("universes") or {}).items():
            observation_delay = (
                info.get("delay")
                if isinstance(info, dict) and info.get("delay") is not None
                else delay
            )
            dataset_count = (
                info.get("dataset_count")
                if isinstance(info, dict)
                else None
            )
            rows.append({
                "region": normalize_region(region),
                "universe": str(universe),
                "delay": observation_delay,
                "dataset_count": dataset_count,
                "source": compatibility.get("source", "compatibility"),
            })
    return rows


def build_regional_intelligence(
    requested_regions=None,
    *,
    dataset_catalogue=None,
    field_catalogue=None,
    data_categories=None,
    simulation_options=None,
    compatibility=None,
    observed_errors=None,
    generated_at=None,
):
    """Build a complete, evidence-labelled regional capability report."""
    requested = normalize_regions(
        requested_regions or REQUESTED_REGIONS
    )
    dataset_catalogue = dataset_catalogue or {}
    field_catalogue = field_catalogue or {}

    observations = _observation_counts(
        dataset_catalogue, field_catalogue
    )
    compatibility_rows = _compatibility_observations(compatibility)

    # Merge compatibility file observations as evidence only when they
    # contain explicit dataset counts from prior API diagnostics.
    for row in compatibility_rows:
        # Zero counts produced by options discovery are not dataset/field
        # observations; treating them as observations would mask
        # metadata_only status and imply evidence that was never collected.
        if not row.get("dataset_count"):
            continue
        key = (
            row["region"],
            row["universe"],
            row["delay"],
        )
        if key[0] is None or key[1] is None or key[2] is None:
            continue
        entry = observations.setdefault(
            key,
            {
                "region": key[0],
                "universe": key[1],
                "delay": int(key[2]),
                "dataset_observations": 0,
                "field_observations": 0,
                "sources": [],
            },
        )
        if row["dataset_count"] and not entry["dataset_observations"]:
            entry["dataset_observations"] = int(row["dataset_count"])
        if "compatibility" not in entry["sources"]:
            entry["sources"].append("compatibility")

    metadata_regions = _region_metadata_presence(data_categories)
    option_regions = {}
    options_complete = False
    if isinstance(simulation_options, dict):
        options_complete = bool(
            simulation_options.get("complete_schema")
        )
        for region in simulation_options.get("regions", []):
            code = normalize_region(region)
            option_regions[code] = {
                "universes": list(
                    simulation_options.get(
                        "universes_by_region", {}
                    ).get(code, [])
                ),
                "delays": list(
                    simulation_options.get(
                        "delays_by_region", {}
                    ).get(code, [])
                ),
                "neutralizations": list(
                    simulation_options.get(
                        "neutralizations_by_region", {}
                    ).get(code, [])
                ),
            }

    observed_errors = observed_errors or {}
    regions = {}

    # Include every requested region plus any region observed in metadata or
    # options so nothing is silently hidden.
    extra = sorted(
        (set(observations_keys := {
            key[0] for key in observations
        }) | metadata_regions | set(option_regions)) - set(requested)
    )

    for region in [*requested, *extra]:
        observations_for_region = {
            key: value
            for key, value in observations.items()
            if key[0] == region
        }
        option_info = option_regions.get(region)
        error_info = observed_errors.get(region)
        is_requested = region in requested

        universe_map = {}

        if option_info and option_info.get("universes"):
            delays = option_info.get("delays") or [1]
            for universe in option_info["universes"]:
                local = [
                    value
                    for key, value in observations_for_region.items()
                    if key[1] == universe
                ]
                universe_map[universe] = {
                    "status": "verified",
                    "delays": sorted({
                        *delays,
                        *[
                            value["delay"]
                            for value in local
                            if value.get("delay") is not None
                        ],
                    }),
                    "dataset_count": max(
                        [
                            value["dataset_observations"]
                            for value in local
                        ]
                        or [0]
                    ),
                    "field_count": max(
                        [
                            value["field_observations"]
                            for value in local
                        ]
                        or [0]
                    ),
                    "evidence": [
                        "authenticated_options_schema"
                    ] + sorted({
                        source
                        for value in local
                        for source in value["sources"]
                    }),
                }

        for key, value in sorted(observations_for_region.items()):
            universe = key[1]
            delay = key[2]
            existing = universe_map.setdefault(
                universe,
                {
                    "status": "verified",
                    "delays": [],
                    "dataset_count": 0,
                    "field_count": 0,
                    "evidence": [],
                },
            )
            if delay not in existing["delays"]:
                existing["delays"].append(delay)
            existing["delays"] = sorted(existing["delays"])
            existing["dataset_count"] = max(
                existing["dataset_count"],
                value["dataset_observations"],
            )
            existing["field_count"] = max(
                existing["field_count"],
                value["field_observations"],
            )
            for source in value["sources"]:
                if source not in existing["evidence"]:
                    existing["evidence"].append(source)

        # Drop duplicate evidence labels.
        for universe, item in universe_map.items():
            item["evidence"] = sorted(set(item["evidence"]))
            item["status"] = (
                "verified"
                if item["evidence"]
                and (item["dataset_count"] or item["field_count"] or
                     "authenticated_options_schema" in item["evidence"])
                else "unchecked"
            )

        has_verified_universe = any(
            item.get("status") == "verified"
            for item in universe_map.values()
        )
        if option_info and option_info.get("universes"):
            status = "verified"
            evidence_level = "authenticated_simulation_options"
        elif has_verified_universe:
            status = "verified"
            evidence_level = "recorded_api_observations"
        elif universe_map:
            status = "unchecked"
            evidence_level = "insufficient_observation_counts"
        elif error_info:
            status = error_info.get("status", "temporarily_unavailable")
            if status not in STATUSES:
                status = "temporarily_unavailable"
            evidence_level = "discovery_error"
        elif options_complete and region not in option_regions:
            status = "unsupported"
            evidence_level = "authenticated_simulation_options"
        elif region in metadata_regions:
            status = "metadata_only"
            evidence_level = "category_metadata_only"
        else:
            status = "unchecked"
            evidence_level = "no_evidence_collected"

        notes = []
        if status == "metadata_only":
            notes.append(
                "Region appears in cached category metadata only; no "
                "universe/delay API evidence has been collected."
            )
        if status == "unchecked":
            notes.append(
                "No local or authenticated evidence is available; absence "
                "from caches is not proof of unsupported status."
            )
        if region == "ALL":
            notes.append(
                "ALL appears in category metadata as an aggregate marker; "
                "treat simulation-region support as unverified until an "
                "authenticated OPTIONS /simulations response confirms it."
            )
        if error_info and error_info.get("message"):
            notes.append(str(error_info["message"]))
        if region == "TWN" and status == "unchecked":
            notes.append(
                "TWN is a requested identifier and has not been observed "
                "in the local metadata cache yet."
            )

        regions[region] = {
            "region": region,
            "requested": is_requested,
            "status": status,
            "evidence_level": evidence_level,
            "complete_universe_discovery": bool(
                option_info and option_info.get("universes")
            ),
            "delays": sorted({
                delay
                for item in universe_map.values()
                for delay in item.get("delays", [])
            }),
            "universes": dict(sorted(universe_map.items())),
            "sources": sorted({
                source
                for item in universe_map.values()
                for source in item.get("evidence", [])
            } | (
                {"category_metadata"}
                if region in metadata_regions
                else set()
            ) | (
                {"authenticated_options_schema"}
                if option_info
                else set()
            )),
            "notes": notes,
        }

    summary = {status: 0 for status in STATUSES}
    for item in regions.values():
        summary[item["status"]] = summary.get(item["status"], 0) + 1

    included_requested = {
        region: regions[region] for region in requested
    }
    other = {
        region: item for region, item in regions.items()
        if region not in requested
    }

    return {
        "schema_version": 1,
        "generated_at": generated_at or utc_now(),
        "requested_regions": requested,
        "normalization": {
            "canonical_uppercase": True,
            "Twn": "TWN",
            "aliases": dict(REGION_ALIASES),
        },
        "status_definitions": {
            "verified": (
                "Authenticated simulation options or recorded API "
                "observations confirm at least one universe/delay."
            ),
            "metadata_only": (
                "Appears in category metadata but has no universe-level "
                "API verification."
            ),
            "unchecked": "No evidence has been collected yet.",
            "unsupported": (
                "An authenticated API explicitly rejected the region or a "
                "successful options schema omitted it."
            ),
            "temporarily_unavailable": (
                "Discovery was blocked by 429/5xx/auth/network conditions."
            ),
        },
        "summary": {
            "requested_count": len(requested),
            "observed_total": len(regions),
            **summary,
        },
        "regions": {
            **included_requested,
            **other,
        },
        "requested_region_statuses": {
            region: regions[region]["status"]
            for region in requested
        },
        "verified_regions": sorted(
            region for region, item in regions.items()
            if item["status"] == "verified"
        ),
        "limitations": [
            "Absence from cached metadata does not prove unsupported status.",
            "Universe counts are observations, not a complete platform list, "
            "unless evidence_level is authenticated_simulation_options.",
            "Dataset compatibility is never inherited by fields; field "
            "compatibility is reported separately in the field catalogue.",
        ],
    }


def load_local_inputs():
    return {
        "dataset_catalogue": _load_json(
            DEFAULT_DATASET_CATALOGUE_PATH, {}
        ),
        "field_catalogue": _load_json(
            DEFAULT_FIELD_CATALOGUE_PATH, {}
        ),
        "data_categories": _load_json(
            DEFAULT_CATEGORY_PATH, []
        ),
        "compatibility": _load_json(
            DEFAULT_COMPATIBILITY_PATH, {}
        ),
    }


def build_local_regional_intelligence(
    requested_regions=None,
    *,
    simulation_options=None,
    observed_errors=None,
    inputs=None,
):
    inputs = inputs or load_local_inputs()
    return build_regional_intelligence(
        requested_regions=requested_regions,
        dataset_catalogue=inputs.get("dataset_catalogue"),
        field_catalogue=inputs.get("field_catalogue"),
        data_categories=inputs.get("data_categories"),
        simulation_options=simulation_options,
        compatibility=inputs.get("compatibility"),
        observed_errors=observed_errors,
    )


def fetch_simulation_options(
    session,
    base_url,
    *,
    max_retries=2,
    backoff_seconds=(1, 2),
    sleep_fn=time.sleep,
):
    """Call read-only ``OPTIONS /simulations`` with bounded 429 backoff.

    Authentication errors (401/403) propagate as
    :class:`RegionalIntelligenceError` without retry. No simulations are
    submitted.
    """
    url = f"{base_url.rstrip('/')}/simulations"
    attempts = max(0, int(max_retries)) + 1
    last_error = None
    request_log = []

    for attempt in range(attempts):
        try:
            response = session.options(url, timeout=(10, 60))
        except TypeError:
            # Some minimal mock sessions expose only request().
            response = session.request("OPTIONS", url, timeout=(10, 60))
        except requests.RequestException as exc:
            last_error = (
                f"OPTIONS /simulations network error: "
                f"{type(exc).__name__}"
            )
            if attempt + 1 < attempts:
                sleep_fn(
                    backoff_seconds[
                        min(attempt, len(backoff_seconds) - 1)
                    ]
                )
                continue
            raise RegionalIntelligenceError(last_error) from exc

        request_log.append({
            "method": "OPTIONS",
            "url": url,
            "status_code": getattr(response, "status_code", None),
            "attempt": attempt + 1,
        })
        status = getattr(response, "status_code", None)

        if status == 429:
            last_error = (
                "OPTIONS /simulations rate limited (HTTP 429)."
            )
            if attempt + 1 < attempts:
                retry_after = None
                headers = getattr(response, "headers", {}) or {}
                for key, value in headers.items():
                    if str(key).lower() == "retry-after":
                        try:
                            retry_after = max(0.0, float(value))
                        except (TypeError, ValueError):
                            retry_after = None
                        break
                delay = (
                    retry_after
                    if retry_after is not None
                    else backoff_seconds[
                        min(attempt, len(backoff_seconds) - 1)
                    ]
                )
                sleep_fn(delay)
                continue
            raise RegionalIntelligenceError(last_error)

        if status in (401, 403):
            raise RegionalIntelligenceError(
                f"Authentication error during OPTIONS /simulations "
                f"(HTTP {status})."
            )

        if status in (500, 502, 503, 504):
            last_error = (
                f"OPTIONS /simulations temporarily unavailable "
                f"(HTTP {status})."
            )
            if attempt + 1 < attempts:
                sleep_fn(
                    backoff_seconds[
                        min(attempt, len(backoff_seconds) - 1)
                    ]
                )
                continue
            raise RegionalIntelligenceError(last_error)

        if status != 200:
            raise RegionalIntelligenceError(
                f"OPTIONS /simulations failed with HTTP {status}."
            )

        try:
            schema = response.json()
        except ValueError as exc:
            raise RegionalIntelligenceError(
                "OPTIONS /simulations returned invalid JSON."
            ) from exc

        parsed = parse_simulation_options_schema(schema)
        parsed["request_log"] = request_log
        return schema, parsed

    raise RegionalIntelligenceError(
        last_error or "OPTIONS /simulations failed."
    )


def discover_regional_intelligence(
    session,
    base_url,
    requested_regions=None,
    *,
    options_cache_path=None,
    max_retries=2,
    backoff_seconds=(1, 2),
    sleep_fn=time.sleep,
):
    """Discover region/universe options from an authenticated session."""
    schema, parsed = fetch_simulation_options(
        session,
        base_url,
        max_retries=max_retries,
        backoff_seconds=backoff_seconds,
        sleep_fn=sleep_fn,
    )
    if options_cache_path is not None:
        _atomic_save(options_cache_path, {
            "retrieved_at": utc_now(),
            "endpoint": "/simulations",
            "method": "OPTIONS",
            "schema": schema,
            "parsed": parsed,
        })
    report = build_local_regional_intelligence(
        requested_regions,
        simulation_options=parsed,
    )
    report["network_calls"] = len(parsed.get("request_log") or [])
    report["discovery_source"] = "authenticated OPTIONS /simulations"
    return report


def probe_universe(
    session,
    base_url,
    region,
    universe,
    delay=1,
    *,
    max_retries=2,
    backoff_seconds=(1, 2),
    sleep_fn=time.sleep,
):
    """Read-only single-universe probe via ``GET /data-sets?limit=1``."""
    url = f"{base_url.rstrip('/')}/data-sets"
    params = {
        "instrumentType": "EQUITY",
        "region": normalize_region(region),
        "delay": delay,
        "universe": universe,
        "limit": 1,
        "offset": 0,
    }
    attempts = max(0, int(max_retries)) + 1
    last = None

    for attempt in range(attempts):
        try:
            response = session.get(url, params=params, timeout=(10, 30))
        except requests.RequestException as exc:
            last = {
                "status": "temporarily_unavailable",
                "message": f"Network error: {type(exc).__name__}",
                "network_calls": attempt + 1,
            }
            if attempt + 1 < attempts:
                sleep_fn(
                    backoff_seconds[
                        min(attempt, len(backoff_seconds) - 1)
                    ]
                )
                continue
            return last

        status = getattr(response, "status_code", None)
        if status == 429:
            last = {
                "status": "temporarily_unavailable",
                "message": "HTTP 429 while probing universe.",
                "network_calls": attempt + 1,
            }
            if attempt + 1 < attempts:
                retry_after = None
                for key, value in (
                    getattr(response, "headers", {}) or {}
                ).items():
                    if str(key).lower() == "retry-after":
                        try:
                            retry_after = max(0.0, float(value))
                        except (TypeError, ValueError):
                            retry_after = None
                        break
                sleep_fn(
                    retry_after
                    if retry_after is not None
                    else backoff_seconds[
                        min(attempt, len(backoff_seconds) - 1)
                    ]
                )
                continue
            return last

        if status in (401, 403):
            raise RegionalIntelligenceError(
                f"Authentication error probing {region} {universe} "
                f"(HTTP {status})."
            )

        if status in (400, 404, 422):
            return {
                "status": "unsupported",
                "message": f"API rejected configuration (HTTP {status}).",
                "network_calls": attempt + 1,
            }

        if status in (500, 502, 503, 504):
            last = {
                "status": "temporarily_unavailable",
                "message": f"HTTP {status} while probing universe.",
                "network_calls": attempt + 1,
            }
            if attempt + 1 < attempts:
                sleep_fn(
                    backoff_seconds[
                        min(attempt, len(backoff_seconds) - 1)
                    ]
                )
                continue
            return last

        if status != 200:
            return {
                "status": "temporarily_unavailable",
                "message": f"Unexpected HTTP {status}.",
                "network_calls": attempt + 1,
            }

        try:
            payload = response.json()
        except ValueError:
            return {
                "status": "temporarily_unavailable",
                "message": "Invalid JSON response.",
                "network_calls": attempt + 1,
            }

        count = payload.get("count") if isinstance(payload, dict) else None
        if isinstance(count, int) and count > 0:
            return {
                "status": "verified",
                "message": f"Observed {count} matching datasets.",
                "dataset_count": count,
                "delay": delay,
                "network_calls": attempt + 1,
            }
        # A zero result is an observation, not proof of unsupported status.
        return {
            "status": "unchecked",
            "message": "Zero matching datasets; unsupported not proven.",
            "dataset_count": count,
            "network_calls": attempt + 1,
        }

    return last or {
        "status": "temporarily_unavailable",
        "message": "Probe failed.",
        "network_calls": attempts,
    }


def merge_regional_reports(local_report, discovered_report):
    """Merge live discovery evidence over a local regional report."""
    if not isinstance(discovered_report, dict):
        return local_report

    # Rebuild with discovered options as authoritative and preserve local
    # observation counts for regions not covered by live options.
    inputs = load_local_inputs()
    options = {
        "complete_schema": True,
        "regions": discovered_report.get("verified_regions", []),
        "universes_by_region": {},
        "delays_by_region": {},
        "neutralizations_by_region": {},
    }
    for region, item in discovered_report.get("regions", {}).items():
        if item.get("evidence_level") == (
            "authenticated_simulation_options"
        ) or item.get("complete_universe_discovery"):
            options["regions"].append(region)
            options["universes_by_region"][region] = sorted(
                item.get("universes", {})
            )
            options["delays_by_region"][region] = item.get(
                "delays", [1]
            )
    options["regions"] = sorted(set(options["regions"]))
    return build_regional_intelligence(
        local_report.get("requested_regions"),
        dataset_catalogue=inputs.get("dataset_catalogue"),
        field_catalogue=inputs.get("field_catalogue"),
        data_categories=inputs.get("data_categories"),
        simulation_options=options,
        compatibility=inputs.get("compatibility"),
    )
