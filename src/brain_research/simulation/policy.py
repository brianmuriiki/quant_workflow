"""Configurable simulation policy and research filters.

The project starts disabled and in dry-run mode. Nothing in this module
mutates configuration; enabling simulation is an explicit user action.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, asdict
from pathlib import Path

from brain_research.config import ROOT, dry_run_forced, load_config
from brain_research.simulation.exceptions import (
    SimulationDisabledError,
    SimulationDryRunError,
    SimulationPolicyError,
)

DEFAULT_POLLING_INTERVAL_SECONDS = 10.0
DEFAULT_MAX_WAIT_SECONDS = 600.0
DEFAULT_MAX_QUALIFYING_ALPHAS = 10
DEFAULT_TARGET_SHARPE = 2.2
DEFAULT_TARGET_FITNESS = 1.0
DEFAULT_ALLOWED_DISTINCT_FIELD_COUNTS = (2, 3)
DEFAULT_MAX_OPERATORS = 8
DEFAULT_MIN_TEST_SHARPE = 1.0
# ISO-8601 duration in years, months and days, e.g. "P1Y" or "P1Y6M".
TEST_PERIOD_PATTERN = re.compile(r"P(?=\d)(\d+Y)?(\d+M)?(\d+D)?")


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


def _as_field_count_list(value, default):
    """Parse allowed distinct-field counts; only 2 and 3 are supported."""
    if value is None:
        raw = list(default)
    elif isinstance(value, str):
        raw = [item.strip() for item in value.split(",") if item.strip()]
    elif isinstance(value, (list, tuple)):
        raw = list(value)
    else:
        raise SimulationPolicyError(
            "allowed_distinct_field_counts must be a list."
        )
    if not raw:
        raise SimulationPolicyError(
            "allowed_distinct_field_counts must not be empty."
        )
    counts = []
    for item in raw:
        if isinstance(item, bool):
            raise SimulationPolicyError(
                "allowed_distinct_field_counts cannot contain boolean."
            )
        try:
            number = int(item)
        except (TypeError, ValueError) as exc:
            raise SimulationPolicyError(
                f"Invalid allowed field count: {item!r}"
            ) from exc
        if number not in (2, 3):
            raise SimulationPolicyError(
                "Only two and three distinct data fields are supported."
            )
        if number not in counts:
            counts.append(number)
    return tuple(sorted(counts))


@dataclass(frozen=True)
class SimulationPolicy:
    enabled: bool = False
    dry_run: bool = True
    max_submissions_per_run: int = 3
    max_submissions_per_batch: int = 5
    max_submissions_per_day: int = 20
    max_concurrent_simulations: int = 1
    require_human_approval: bool = False
    max_qualifying_alphas: int = DEFAULT_MAX_QUALIFYING_ALPHAS
    target_sharpe: float = DEFAULT_TARGET_SHARPE
    target_fitness: float = DEFAULT_TARGET_FITNESS
    allowed_distinct_field_counts: tuple = DEFAULT_ALLOWED_DISTINCT_FIELD_COUNTS
    max_operators: int = DEFAULT_MAX_OPERATORS
    enforce_operator_limit: bool = True
    require_validated_expression: bool = True
    require_compatible_fields: bool = True
    require_verified_fields: bool = False
    require_compatible_configuration: bool = False
    require_unique_fingerprint: bool = True
    prevent_duplicate_active_jobs: bool = True
    prevent_duplicate_submissions: bool = True
    automatic_monitoring: bool = True
    automatic_result_collection: bool = True
    automatic_research_feedback: bool = True
    # Legacy direct-construction default is False so existing archives remain
    # inspectable; policy_from_config defaults this to True for Phase 2.
    require_two_or_three_fields: bool = False
    use_submission_unknown_state: bool = False
    allow_automatic_submission: bool = False
    allow_alpha_submission: bool = False
    allow_live_trading: bool = False
    polling_interval_seconds: float = DEFAULT_POLLING_INTERVAL_SECONDS
    max_wait_seconds: float = DEFAULT_MAX_WAIT_SECONDS
    # Evidence beyond in-sample Sharpe/Fitness. Off for direct construction;
    # config/research.yaml turns both on.
    require_correlation_checks: bool = False
    test_period: str = ""
    min_test_sharpe: float = DEFAULT_MIN_TEST_SHARPE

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
                "(simulation_policy.dry_run=true or BRAIN_DRY_RUN is set)."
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

    alpha_gen = (config or {}).get("alpha_generation") or {}
    if not isinstance(alpha_gen, dict):
        alpha_gen = {}
    max_ops = _as_int(
        raw.get("max_operators", alpha_gen.get("max_operators")),
        DEFAULT_MAX_OPERATORS,
    )
    if max_ops <= 0:
        raise SimulationPolicyError("max_operators must be positive.")

    policy = SimulationPolicy(
        enabled=_as_bool(raw.get("enabled"), False),
        dry_run=_as_bool(raw.get("dry_run"), True) or dry_run_forced(),
        max_submissions_per_run=run_limit,
        max_submissions_per_batch=batch_limit,
        max_submissions_per_day=_as_int(
            raw.get("max_submissions_per_day", legacy_day), 20
        ),
        max_concurrent_simulations=_as_int(
            raw.get("max_concurrent_simulations", legacy_concurrent), 4
        ),
        require_human_approval=_as_bool(
            raw.get("require_human_approval"), False
        ),
        max_qualifying_alphas=_as_int(
            raw.get("max_qualifying_alphas"),
            DEFAULT_MAX_QUALIFYING_ALPHAS,
        ),
        target_sharpe=_as_float(
            raw.get("target_sharpe"), DEFAULT_TARGET_SHARPE
        ),
        target_fitness=_as_float(
            raw.get("target_fitness"), DEFAULT_TARGET_FITNESS
        ),
        allowed_distinct_field_counts=_as_field_count_list(
            raw.get("allowed_distinct_field_counts"),
            DEFAULT_ALLOWED_DISTINCT_FIELD_COUNTS,
        ),
        max_operators=max_ops,
        enforce_operator_limit=_as_bool(
            raw.get(
                "enforce_operator_limit",
                alpha_gen.get("reject_operator_limit_exceeded"),
            ),
            True,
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
        prevent_duplicate_submissions=_as_bool(
            raw.get("prevent_duplicate_submissions"), True
        ),
        automatic_monitoring=_as_bool(
            raw.get("automatic_monitoring"), True
        ),
        automatic_result_collection=_as_bool(
            raw.get("automatic_result_collection"), True
        ),
        automatic_research_feedback=_as_bool(
            raw.get("automatic_research_feedback"), True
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
        require_correlation_checks=_as_bool(
            raw.get("require_correlation_checks"), False
        ),
        test_period=str(raw.get("test_period") or "").strip().upper(),
        min_test_sharpe=_as_float(
            raw.get("min_test_sharpe"), DEFAULT_MIN_TEST_SHARPE
        ),
    )

    if policy.test_period and not TEST_PERIOD_PATTERN.fullmatch(
        policy.test_period
    ):
        raise SimulationPolicyError(
            f"Invalid test_period: {policy.test_period!r}; "
            "use a duration such as 'P1Y'."
        )

    if policy.max_wait_seconds <= 0:
        raise SimulationPolicyError("max_wait_seconds must be positive.")
    if policy.max_qualifying_alphas <= 0:
        raise SimulationPolicyError(
            "max_qualifying_alphas must be positive."
        )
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
