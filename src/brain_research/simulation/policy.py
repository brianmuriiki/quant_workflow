"""Configurable simulation policy and research filters.

The project starts disabled and in dry-run mode. Nothing in this module
mutates configuration; enabling simulation is an explicit user action.
"""

from __future__ import annotations

from dataclasses import dataclass, asdict
from pathlib import Path

from brain_research.config import load_config, ROOT
from brain_research.simulation.exceptions import (
    SimulationDisabledError,
    SimulationDryRunError,
    SimulationPolicyError,
)

DEFAULT_POLLING_INTERVAL_SECONDS = 10.0
DEFAULT_MAX_WAIT_SECONDS = 600.0


def _as_bool(value, default=False):
    if value is None:
        return default
    if isinstance(value, bool):
        return value
    if isinstance(value, (int, float)):
        return bool(value)
    if isinstance(value, str):
        return value.strip().lower() in {"1", "true", "yes", "on"}
    return bool(value)


def _as_int(value, default):
    if value is None:
        return default
    if isinstance(value, bool):
        raise SimulationPolicyError("Numeric policy setting cannot be boolean.")
    try:
        number = int(value)
    except (TypeError, ValueError) as exc:
        raise SimulationPolicyError(
            f"Invalid integer policy setting: {value!r}"
        ) from exc
    if number < 0:
        raise SimulationPolicyError(
            "Policy numeric setting must be non-negative."
        )
    return number


def _as_float(value, default):
    if value is None:
        return default
    if isinstance(value, bool):
        raise SimulationPolicyError("Numeric policy setting cannot be boolean.")
    try:
        number = float(value)
    except (TypeError, ValueError) as exc:
        raise SimulationPolicyError(
            f"Invalid numeric policy setting: {value!r}"
        ) from exc
    if number < 0:
        raise SimulationPolicyError(
            "Policy numeric setting must be non-negative."
        )
    return number


@dataclass(frozen=True)
class SimulationPolicy:
    enabled: bool = False
    dry_run: bool = True
    max_submissions_per_run: int = 3
    max_submissions_per_batch: int = 5
    max_submissions_per_day: int = 20
    max_concurrent_simulations: int = 1
    require_validated_expression: bool = True
    require_compatible_fields: bool = True
    require_verified_fields: bool = False
    require_compatible_configuration: bool = False
    require_unique_fingerprint: bool = True
    prevent_duplicate_active_jobs: bool = True
    # Legacy direct-construction default is False so existing archives remain
    # inspectable; policy_from_config defaults this to True for Phase 2.
    require_two_or_three_fields: bool = False
    use_submission_unknown_state: bool = False
    allow_automatic_submission: bool = False
    allow_alpha_submission: bool = False
    allow_live_trading: bool = False
    polling_interval_seconds: float = DEFAULT_POLLING_INTERVAL_SECONDS
    max_wait_seconds: float = DEFAULT_MAX_WAIT_SECONDS

    def to_dict(self):
        return asdict(self)

    @property
    def live_submission_configured(self):
        return (
            self.enabled
            and not self.dry_run
            and self.allow_automatic_submission
        )

    def require_live_submission_allowed(self):
        """Raise if live submission is not explicitly and safely enabled."""
        if self.allow_alpha_submission or self.allow_live_trading:
            raise SimulationPolicyError(
                "Alpha submission and live trading are not implemented and "
                "must remain disabled."
            )
        if not self.enabled:
            raise SimulationDisabledError(
                "Simulation is disabled (simulation_policy.enabled=false)."
            )
        if self.dry_run:
            raise SimulationDryRunError(
                "Simulation policy is in dry-run mode "
                "(simulation_policy.dry_run=true)."
            )
        if not self.allow_automatic_submission:
            raise SimulationPolicyError(
                "Live submission requires "
                "simulation_policy.allow_automatic_submission=true."
            )
        if self.max_submissions_per_run <= 0:
            raise SimulationPolicyError(
                "max_submissions_per_run must be positive."
            )
        if self.max_submissions_per_batch <= 0:
            raise SimulationPolicyError(
                "max_submissions_per_batch must be positive."
            )
        if self.max_concurrent_simulations <= 0:
            raise SimulationPolicyError(
                "max_concurrent_simulations must be positive."
            )


def policy_from_config(config):
    raw = (config or {}).get("simulation_policy") or {}
    if not isinstance(raw, dict):
        raise SimulationPolicyError(
            "simulation_policy must be a mapping in config."
        )

    # Legacy keys are accepted only when the new keys are absent.
    legacy_run = raw.get("max_new_per_run")
    legacy_day = raw.get("max_new_per_day")
    legacy_concurrent = raw.get("max_concurrent")
    legacy_stop = raw.get("stop_on_auth_or_quota_error")
    legacy_production = raw.get("production_submission_enabled")

    allow_alpha = _as_bool(raw.get("allow_alpha_submission"), False)
    allow_live = _as_bool(raw.get("allow_live_trading"), False)

    if legacy_production is not None:
        allow_alpha = allow_alpha or _as_bool(legacy_production, False)

    if allow_alpha or allow_live:
        raise SimulationPolicyError(
            "allow_alpha_submission and allow_live_trading are unsupported "
            "and must be false."
        )

    batch_limit = _as_int(
        raw.get("max_submissions_per_batch", raw.get("max_submissions_per_run", legacy_run)),
        5,
    )
    run_limit = _as_int(
        raw.get("max_submissions_per_run", raw.get("max_submissions_per_batch", legacy_run)),
        batch_limit,
    )
    compatible_fields = _as_bool(
        raw.get(
            "require_compatible_fields",
            raw.get("require_verified_fields"),
        ),
        True,
    )
    verified_fields = _as_bool(
        raw.get("require_verified_fields", compatible_fields), True
    )
    compatible_configuration = _as_bool(
        raw.get(
            "require_compatible_configuration",
            compatible_fields or verified_fields,
        ),
        True,
    )

    policy = SimulationPolicy(
        enabled=_as_bool(raw.get("enabled"), False),
        dry_run=_as_bool(raw.get("dry_run"), True),
        max_submissions_per_run=run_limit,
        max_submissions_per_batch=batch_limit,
        max_submissions_per_day=_as_int(
            raw.get("max_submissions_per_day", legacy_day), 20
        ),
        max_concurrent_simulations=_as_int(
            raw.get("max_concurrent_simulations", legacy_concurrent), 4
        ),
        require_validated_expression=_as_bool(
            raw.get("require_validated_expression", raw.get("require_validation")),
            True,
        ),
        require_compatible_fields=compatible_fields,
        require_verified_fields=verified_fields,
        require_compatible_configuration=compatible_configuration,
        require_unique_fingerprint=_as_bool(
            raw.get("require_unique_fingerprint",
                    raw.get("block_exact_duplicates")),
            True,
        ),
        prevent_duplicate_active_jobs=_as_bool(
            raw.get("prevent_duplicate_active_jobs"), True
        ),
        require_two_or_three_fields=_as_bool(
            raw.get("require_two_or_three_fields"), True
        ),
        use_submission_unknown_state=_as_bool(
            raw.get("use_submission_unknown_state"), True
        ),
        allow_automatic_submission=_as_bool(
            raw.get("allow_automatic_submission"), False
        ),
        allow_alpha_submission=False,
        allow_live_trading=False,
        polling_interval_seconds=_as_float(
            raw.get("polling_interval_seconds"),
            DEFAULT_POLLING_INTERVAL_SECONDS,
        ),
        max_wait_seconds=_as_float(
            raw.get("max_wait_seconds"), DEFAULT_MAX_WAIT_SECONDS
        ),
    )

    if policy.max_wait_seconds <= 0:
        raise SimulationPolicyError("max_wait_seconds must be positive.")
    if _as_bool(legacy_stop, True) is False:
        raise SimulationPolicyError(
            "Stopping on auth/quota errors is mandatory and cannot be disabled."
        )

    return policy


def load_policy(config=None, path=None):
    if config is None:
        config = load_config(path)
    return policy_from_config(config)


def policy_status(policy):
    return {
        **policy.to_dict(),
        "live_submission_configured": policy.live_submission_configured,
        "config_path": str(ROOT / "config" / "research.yaml"),
    }


@dataclass(frozen=True)
class ResearchFilters:
    sharpe_min: float = 3.0
    fitness_min: float = 2.0
    turnover_min: float = 0.02
    turnover_max: float = 0.35
    self_correlation_max: float = 0.70
    production_correlation_max: float = 0.65

    def to_dict(self):
        return asdict(self)


def research_filters_from_config(config):
    raw = (config or {}).get("targets") or {}
    if not isinstance(raw, dict):
        raw = {}
    return ResearchFilters(
        sharpe_min=_as_float(raw.get("sharpe_aspiration"), 3.0),
        fitness_min=_as_float(raw.get("fitness_aspiration"), 2.0),
        turnover_min=_as_float(raw.get("turnover_min"), 0.02),
        turnover_max=_as_float(raw.get("turnover_max"), 0.35),
        self_correlation_max=_as_float(
            raw.get("self_correlation_max"), 0.70
        ),
        production_correlation_max=_as_float(
            raw.get("production_correlation_max"), 0.65
        ),
    )


def load_research_filters(config=None, path=None):
    if config is None:
        config = load_config(path)
    return research_filters_from_config(config)
