"""Dedicated BRAIN API adapter.

Phase 2 adds controlled simulation submission and polling. The adapter
itself never retries POST requests and refuses network access while
``dry_run`` is true.

Verified protocol (WorldQuant BRAIN API documentation mirror):
- ``POST /simulations`` with ``{"type": "REGULAR", "settings": {...},
  "regular": "<expression>"}``
- Success: ``201 Created`` with ``Location: /simulations/<id>``.
- ``GET /simulations/<id>``: while running returns ``200`` with a
  ``Retry-After`` header and progress; when finished returns ``200`` with
  terminal ``status`` and, for COMPLETE/WARNING, an ``alpha`` id.
- ``GET /alphas/<id>`` returns alpha details including ``is`` metrics.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import datetime, timezone
from urllib.parse import urljoin, urlsplit

import requests

from brain_research.simulation.exceptions import (
    AlphaDetailsUnavailableError,
    AmbiguousSubmissionError,
    AuthenticationExpiredError,
    MalformedResponseError,
    PollingNetworkError,
    RateLimitError,
    SimulationDryRunError,
    SimulationPolicyError,
    SubmissionRejectedError,
)


DEFAULT_BASE_URL = "https://api.worldquantbrain.com"

SAFE_RESPONSE_HEADERS = {
    "location",
    "retry-after",
    "content-type",
    "x-ratelimit-limit",
    "x-ratelimit-remaining",
    "x-ratelimit-reset",
    "date",
}

TERMINAL_SIMULATION_STATUSES = {
    "COMPLETE",
    "WARNING",
    "CANCELLED",
    "TIMEOUT",
    "ERROR",
    "FAIL",
}

IN_PROGRESS_SIMULATION_STATUSES = {"WAITING", "SIMULATING"}

ALLOWED_PAYLOAD_SETTINGS = {
    "instrumentType",
    "region",
    "universe",
    "delay",
    "decay",
    "neutralization",
    "truncation",
    "pasteurization",
    "testPeriod",
    "unitHandling",
    "nanHandling",
    "selectionHandling",
    "selectionLimit",
    "language",
    "visualization",
}

REQUIRED_PAYLOAD_SETTINGS = {
    "instrumentType",
    "region",
    "universe",
    "delay",
    "decay",
    "neutralization",
    "language",
}

# Values from the documented BRAIN API example; optional keys that are
# missing from an experiment's stored settings are filled with these
# documented protocol defaults. The exact payload sent is always recorded.
SIMULATION_PROTOCOL_DEFAULTS = {
    "instrumentType": "EQUITY",
    "language": "FASTEXPR",
    "truncation": 0.08,
    "pasteurization": "ON",
    "unitHandling": "VERIFY",
    "nanHandling": "OFF",
    "visualization": False,
}

SIMULATION_LOCATION_PATTERN = re.compile(r"^/simulations/([^/\s?#]+)/?$")
ALPHA_ID_PATTERN = re.compile(r"^[A-Za-z0-9_-]+$")


def _utc_now():
    return datetime.now(timezone.utc).isoformat()


def _header_value(headers, name):
    target = name.lower()

    for key, value in (headers or {}).items():
        if str(key).lower() == target:
            return value

    return None


def _safe_headers(response):
    safe = {}
    headers = getattr(response, "headers", {}) or {}

    for key, value in headers.items():
        lowered = str(key).lower()
        if lowered in SAFE_RESPONSE_HEADERS:
            safe[lowered] = str(value)

    return safe


def _clean_url(url):
    parts = urlsplit(str(url))
    return f"{parts.scheme}://{parts.netloc}{parts.path}"


def _body_preview(response, limit=1000):
    try:
        data = response.json()
        return data
    except Exception:
        pass

    text = getattr(response, "text", "")
    if not isinstance(text, str):
        return None
    return text[:limit]


def response_metadata(response):
    """Extract non-sensitive response metadata (never cookies/headers)."""
    return {
        "status_code": getattr(response, "status_code", None),
        "url": _clean_url(getattr(response, "url", "")),
        "headers": _safe_headers(response),
        "body": _body_preview(response),
        "captured_at": _utc_now(),
    }


def _parse_retry_after(headers):
    raw = _header_value(headers, "retry-after")
    if raw is None or str(raw).strip() == "":
        return None
    try:
        value = float(raw)
    except (TypeError, ValueError):
        return None
    if value < 0:
        return None
    return value


def _origin(url):
    parts = urlsplit(url)
    return parts.scheme, parts.netloc


def resolve_simulation_location(location, base_url=DEFAULT_BASE_URL):
    """Resolve and validate a BRAIN simulation Location header.

    Returns ``(resolved_url, simulation_id)``.
    """
    if not isinstance(location, str) or not location.strip():
        raise MalformedResponseError("Missing Location header.")

    base = base_url.rstrip("/") + "/"
    candidate = location.strip()

    if candidate.startswith(("http://", "https://")):
        if _origin(candidate) != _origin(base_url):
            raise MalformedResponseError(
                "Location points to an unexpected host."
            )
        resolved = candidate
        path = urlsplit(candidate).path
    elif candidate.startswith("/"):
        resolved = urljoin(base, candidate.lstrip("/"))
        path = urlsplit(resolved).path
    else:
        resolved = urljoin(base, candidate)
        path = urlsplit(resolved).path

    match = SIMULATION_LOCATION_PATTERN.match(path)
    if match is None:
        raise MalformedResponseError(
            "Location does not match /simulations/<id>."
        )

    return resolved, match.group(1)


def build_simulation_payload(expression, settings):
    """Build a REGULAR simulation payload from stored settings."""
    if not isinstance(expression, str) or not expression.strip():
        raise SimulationPolicyError(
            "Simulation expression must be a non-empty string."
        )
    if not isinstance(settings, dict):
        raise SimulationPolicyError("Simulation settings must be a mapping.")

    unknown_input = set(settings.keys()) - ALLOWED_PAYLOAD_SETTINGS
    if unknown_input:
        raise SimulationPolicyError(
            "Unsupported simulation setting key(s): "
            + ", ".join(sorted(unknown_input))
        )

    merged = dict(SIMULATION_PROTOCOL_DEFAULTS)
    merged.update({
        key: value
        for key, value in settings.items()
        if key in ALLOWED_PAYLOAD_SETTINGS and value is not None
    })

    payload = {
        "type": "REGULAR",
        "settings": merged,
        "regular": expression,
    }
    validate_simulation_payload(payload)
    return payload


def validate_simulation_payload(payload):
    """Validate payload structure before spending an API request."""
    if not isinstance(payload, dict):
        raise SimulationPolicyError("Simulation payload must be a mapping.")

    if set(payload.keys()) != {"type", "settings", "regular"}:
        raise SimulationPolicyError(
            "Simulation payload must contain exactly type, settings, regular."
        )
    if payload.get("type") != "REGULAR":
        raise SimulationPolicyError(
            "Only REGULAR simulations are supported; SUPER is not supported."
        )

    expression = payload.get("regular")
    if not isinstance(expression, str) or not expression.strip():
        raise SimulationPolicyError(
            "Simulation payload requires a non-empty regular expression."
        )

    settings = payload.get("settings")
    if not isinstance(settings, dict):
        raise SimulationPolicyError("Simulation settings must be a mapping.")

    unknown_keys = set(settings.keys()) - ALLOWED_PAYLOAD_SETTINGS
    if unknown_keys:
        raise SimulationPolicyError(
            "Unsupported simulation setting key(s): "
            + ", ".join(sorted(unknown_keys))
        )

    missing = REQUIRED_PAYLOAD_SETTINGS - set(settings.keys())
    if missing:
        raise SimulationPolicyError(
            "Missing required simulation setting(s): "
            + ", ".join(sorted(missing))
        )

    for key in ("instrumentType", "region", "universe", "neutralization",
                "language"):
        if not isinstance(settings.get(key), str) or not settings[key]:
            raise SimulationPolicyError(
                f"Simulation setting {key!r} must be a non-empty string."
            )

    if settings.get("delay") not in (0, 1):
        raise SimulationPolicyError(
            "Simulation setting 'delay' must be 0 or 1."
        )
    if settings.get("decay") is None or isinstance(settings.get("decay"), bool):
        raise SimulationPolicyError(
            "Simulation setting 'decay' must be numeric."
        )
    if settings.get("language") != "FASTEXPR":
        raise SimulationPolicyError(
            "Only FASTEXPR simulation language is supported."
        )

    return True


@dataclass
class BrainApiConfig:
    base_url: str = DEFAULT_BASE_URL
    dry_run: bool = True
    timeout_seconds: float = 30.0
    connect_timeout_seconds: float = 10.0


@dataclass
class BrainSimulationAdapter:
    """Adapter for the verified BRAIN simulation protocol."""

    config: BrainApiConfig
    session: object = None
    request_log: list = field(default_factory=list)

    def __post_init__(self):
        self.config.base_url = self.config.base_url.rstrip("/")

    def status(self):
        return {
            "mode": "dry-run" if self.config.dry_run else "live-guarded",
            "network_calls": False,
        }

    def _timeout(self):
        return (
            self.config.connect_timeout_seconds,
            self.config.timeout_seconds,
        )

    def _require_live_session(self):
        if self.config.dry_run:
            raise SimulationDryRunError(
                "BRAIN API adapter is in dry-run mode; no network call made."
            )
        if self.session is None:
            raise AuthenticationExpiredError(
                "No authenticated BRAIN session is available."
            )

    def _record(self, method, url):
        self.request_log.append({
            "method": method,
            "url": _clean_url(url),
            "at": _utc_now(),
        })

    def create_simulation(self, payload):
        """POST /simulations. Never retries, even after ambiguous failures."""
        validate_simulation_payload(payload)
        self._require_live_session()

        url = f"{self.config.base_url}/simulations"
        self._record("POST", url)
        request_meta = {
            "method": "POST",
            "url": url,
            "payload": payload,
            "sent_at": _utc_now(),
        }

        try:
            response = self.session.post(
                url,
                json=payload,
                timeout=self._timeout(),
            )
        except requests.RequestException as exc:
            raise AmbiguousSubmissionError(
                f"Submission POST failed with {type(exc).__name__}; "
                "the request may or may not have been accepted.",
                metadata={"request": request_meta},
            ) from exc
        except (TimeoutError, ConnectionError) as exc:
            raise AmbiguousSubmissionError(
                f"Submission POST failed with {type(exc).__name__}; "
                "the request may or may not have been accepted.",
                metadata={"request": request_meta},
            ) from exc

        metadata = response_metadata(response)
        metadata["request"] = request_meta
        status = getattr(response, "status_code", None)
        headers = getattr(response, "headers", {}) or {}

        if status == 429:
            raise RateLimitError(
                "BRAIN rate limit (HTTP 429) on simulation POST.",
                retry_after=_parse_retry_after(headers),
                metadata=metadata,
            )

        if status in (401, 403):
            raise AuthenticationExpiredError(
                "BRAIN authentication expired or unauthorized on POST.",
                metadata=metadata,
            )

        if status in (400, 422):
            validation_errors = _body_preview(response)
            raise SubmissionRejectedError(
                f"BRAIN rejected simulation payload with HTTP {status}.",
                status_code=status,
                validation_errors=validation_errors,
                metadata=metadata,
            )

        if status in (200, 201, 202):
            location = _header_value(headers, "location")
            if not location:
                raise AmbiguousSubmissionError(
                    "BRAIN accepted the POST response without a Location "
                    "header; submission state is ambiguous.",
                    metadata=metadata,
                )
            try:
                resolved_url, simulation_id = resolve_simulation_location(
                    location, self.config.base_url
                )
            except MalformedResponseError as exc:
                raise AmbiguousSubmissionError(
                    "BRAIN returned an invalid Location header; "
                    "submission state is ambiguous.",
                    metadata=metadata,
                ) from exc

            return {
                "accepted": True,
                "simulation_id": simulation_id,
                "location_url": resolved_url,
                "status_code": status,
                "request": request_meta,
                "response_metadata": metadata,
            }

        if status and status >= 500:
            raise AmbiguousSubmissionError(
                f"BRAIN returned HTTP {status} on simulation POST; "
                "submission state is ambiguous.",
                metadata=metadata,
            )

        raise SubmissionRejectedError(
            f"Unexpected HTTP {status} on simulation POST.",
            status_code=status,
            metadata=metadata,
        )

    def get_simulation(self, location_or_id):
        """GET /simulations/<id> and report progress/terminal state."""
        self._require_live_session()

        if isinstance(location_or_id, str) and location_or_id.startswith(
            ("http://", "https://", "/")
        ):
            resolved_url, simulation_id = resolve_simulation_location(
                location_or_id, self.config.base_url
            )
        else:
            if not isinstance(location_or_id, str) or not location_or_id.strip():
                raise MalformedResponseError("Simulation id is required.")
            simulation_id = location_or_id.strip()
            if "/" in simulation_id or "?" in simulation_id:
                raise MalformedResponseError("Invalid simulation id.")
            resolved_url = (
                f"{self.config.base_url}/simulations/{simulation_id}"
            )

        self._record("GET", resolved_url)

        try:
            response = self.session.get(
                resolved_url,
                timeout=self._timeout(),
            )
        except requests.RequestException as exc:
            raise PollingNetworkError(
                f"Simulation poll failed with {type(exc).__name__}.",
                metadata={
                    "method": "GET",
                    "url": resolved_url,
                    "error": type(exc).__name__,
                },
            ) from exc
        except (TimeoutError, ConnectionError) as exc:
            raise PollingNetworkError(
                f"Simulation poll failed with {type(exc).__name__}.",
                metadata={
                    "method": "GET",
                    "url": resolved_url,
                    "error": type(exc).__name__,
                },
            ) from exc

        metadata = response_metadata(response)
        status_code = getattr(response, "status_code", None)
        headers = getattr(response, "headers", {}) or {}
        retry_after = _parse_retry_after(headers)

        if status_code == 429:
            raise RateLimitError(
                "BRAIN rate limit (HTTP 429) while polling simulation.",
                retry_after=retry_after,
                metadata=metadata,
            )

        if status_code in (401, 403):
            raise AuthenticationExpiredError(
                "BRAIN authentication expired or unauthorized while polling.",
                metadata=metadata,
            )

        if status_code == 503 and retry_after is not None:
            return {
                "simulation_id": simulation_id,
                "status": None,
                "terminal": False,
                "retry_after": retry_after,
                "progress": None,
                "body": _body_preview(response),
                "response_metadata": metadata,
            }

        if status_code != 200:
            raise PollingNetworkError(
                f"Unexpected HTTP {status_code} while polling simulation.",
                metadata=metadata,
            )

        try:
            body = response.json()
        except Exception as exc:
            raise MalformedResponseError(
                "Simulation poll returned invalid JSON.",
                metadata=metadata,
            ) from exc

        if not isinstance(body, dict):
            raise MalformedResponseError(
                "Simulation poll returned a non-object JSON body.",
                metadata=metadata,
            )

        sim_status = body.get("status")
        progress = body.get("progress")

        if retry_after is not None:
            return {
                "simulation_id": simulation_id,
                "status": sim_status,
                "terminal": False,
                "retry_after": retry_after,
                "progress": progress,
                "body": body,
                "response_metadata": metadata,
            }

        if sim_status in TERMINAL_SIMULATION_STATUSES:
            return {
                "simulation_id": simulation_id,
                "status": sim_status,
                "terminal": True,
                "retry_after": None,
                "progress": progress,
                "body": body,
                "response_metadata": metadata,
            }

        if sim_status in IN_PROGRESS_SIMULATION_STATUSES:
            return {
                "simulation_id": simulation_id,
                "status": sim_status,
                "terminal": False,
                "retry_after": None,
                "progress": progress,
                "body": body,
                "response_metadata": metadata,
            }

        raise MalformedResponseError(
            "Simulation poll response has no recognised status.",
            metadata=metadata,
        )

    def get_alpha(self, alpha_id):
        """GET /alphas/<id> for simulation metrics (read-only)."""
        return self._get_alpha_resource(alpha_id)

    def get_alpha_checks(self, alpha_id):
        """GET /alphas/<id>/check: run BRAIN's submission checks (read-only).

        Returns the checks, including the correlation ones that simulation
        results leave PENDING. This never submits the alpha. While BRAIN is
        still computing, ``AlphaDetailsUnavailableError`` is raised.
        """
        result = self._get_alpha_resource(alpha_id, "/check")
        is_block = result["body"].get("is")
        checks = is_block.get("checks") if isinstance(is_block, dict) else None
        if not isinstance(checks, list) or not checks:
            raise MalformedResponseError(
                "Alpha check response has no checks.",
                metadata=result["response_metadata"],
            )
        return {**result, "checks": checks}

    def _get_alpha_resource(self, alpha_id, suffix=""):
        self._require_live_session()

        if not isinstance(alpha_id, str) or not ALPHA_ID_PATTERN.match(alpha_id):
            raise MalformedResponseError("Invalid alpha id.")

        url = f"{self.config.base_url}/alphas/{alpha_id}{suffix}"
        self._record("GET", url)

        try:
            response = self.session.get(url, timeout=self._timeout())
        except requests.RequestException as exc:
            raise PollingNetworkError(
                f"Alpha detail fetch failed with {type(exc).__name__}.",
                metadata={"method": "GET", "url": url,
                          "error": type(exc).__name__},
            ) from exc
        except (TimeoutError, ConnectionError) as exc:
            raise PollingNetworkError(
                f"Alpha detail fetch failed with {type(exc).__name__}.",
                metadata={"method": "GET", "url": url,
                          "error": type(exc).__name__},
            ) from exc

        metadata = response_metadata(response)
        status_code = getattr(response, "status_code", None)
        headers = getattr(response, "headers", {}) or {}
        retry_after = _parse_retry_after(headers)

        if status_code == 429:
            raise RateLimitError(
                "BRAIN rate limit (HTTP 429) fetching alpha details.",
                retry_after=retry_after,
                metadata=metadata,
            )
        if status_code in (401, 403):
            raise AuthenticationExpiredError(
                "BRAIN authentication expired fetching alpha details.",
                metadata=metadata,
            )
        if status_code == 503 and retry_after is not None:
            raise AlphaDetailsUnavailableError(
                "Alpha details are still computing.",
                retry_after=retry_after,
                metadata=metadata,
            )
        if status_code != 200:
            raise MalformedResponseError(
                f"Unexpected HTTP {status_code} fetching alpha details.",
                metadata=metadata,
            )
        if retry_after is not None:
            raise AlphaDetailsUnavailableError(
                "Alpha details are still computing.",
                retry_after=retry_after,
                metadata=metadata,
            )

        try:
            body = response.json()
        except Exception as exc:
            raise MalformedResponseError(
                "Alpha detail response is not valid JSON.",
                metadata=metadata,
            ) from exc

        if not isinstance(body, dict):
            raise MalformedResponseError(
                "Alpha detail response is not a JSON object.",
                metadata=metadata,
            )

        return {
            "alpha_id": alpha_id,
            "body": body,
            "response_metadata": metadata,
        }


class BrainApiClient:
    """Backward-compatible facade for setup checks.

    Actual simulation work uses :class:`BrainSimulationAdapter`. This class
    never submits anything by itself.
    """

    def __init__(self, config):
        self.config = config

    def status(self):
        if self.config.dry_run:
            return {"mode": "dry-run", "network_calls": False}
        return {"mode": "live-guarded", "network_calls": False}

    def submit_simulation(self, expression, settings):
        if getattr(self.config, "dry_run", True):
            raise SimulationDryRunError(
                "Simulation submission is disabled while dry_run is true."
            )
        raise SimulationPolicyError(
            "Use BrainSimulationAdapter with explicit simulation policy, "
            "queue and live confirmation."
        )
