"""Policy and adapter tests. All network interactions are mocked."""

import pytest
import requests

from brain_research.brain_api import (
    BrainApiConfig,
    BrainSimulationAdapter,
    build_simulation_payload,
    resolve_simulation_location,
    validate_simulation_payload,
)
from brain_research.config import load_config
from brain_research.simulation.exceptions import (
    AlphaDetailsUnavailableError,
    AmbiguousSubmissionError,
    AuthenticationExpiredError,
    MalformedResponseError,
    PollingNetworkError,
    RateLimitError,
    SimulationDisabledError,
    SimulationDryRunError,
    SimulationPolicyError,
    SubmissionRejectedError,
)
from brain_research.simulation.policy import (
    policy_from_config,
    research_filters_from_config,
)

SETTINGS = {
    "language": "FASTEXPR",
    "instrumentType": "EQUITY",
    "region": "CHN",
    "universe": "TOP2000U",
    "delay": 1,
    "decay": 4,
    "neutralization": "SUBINDUSTRY",
}
EXPRESSION = "ts_mean(field_a, 20)"


class FakeResponse:
    def __init__(self, status_code, json_data=None, headers=None, text=""):
        self.status_code = status_code
        self._json = json_data
        self.headers = headers or {}
        self.text = text
        self.url = "https://api.worldquantbrain.com/mock"

    def json(self):
        if self._json is None:
            raise ValueError("No JSON")
        return self._json


class FakeSession:
    def __init__(self, post_response=None, post_exception=None,
                 get_responses=None):
        self.post_response = post_response
        self.post_exception = post_exception
        self.get_responses = list(get_responses or [])
        self.post_calls = []
        self.get_calls = []

    def post(self, url, json=None, timeout=None):
        self.post_calls.append({"url": url, "json": json, "timeout": timeout})
        if self.post_exception is not None:
            raise self.post_exception
        return self.post_response

    def get(self, url, timeout=None):
        self.get_calls.append({"url": url, "timeout": timeout})
        item = self.get_responses.pop(0)
        if isinstance(item, Exception):
            raise item
        return item


def payload():
    return build_simulation_payload(EXPRESSION, SETTINGS)


def live_adapter(session):
    return BrainSimulationAdapter(
        config=BrainApiConfig(dry_run=False),
        session=session,
    )


def test_default_config_policy_enables_autonomous_simulation():
    config = load_config()
    policy = policy_from_config(config)
    assert policy.enabled is True
    assert policy.dry_run is False
    assert policy.allow_automatic_submission is True
    assert policy.require_human_approval is False
    assert policy.allow_alpha_submission is False
    assert policy.allow_live_trading is False
    assert policy.max_submissions_per_run == 5
    assert policy.max_submissions_per_batch == 5
    assert policy.max_submissions_per_day == 20
    assert policy.max_concurrent_simulations == 4
    assert policy.max_qualifying_alphas == 10
    assert policy.target_sharpe == 2.2
    assert policy.target_fitness == 1.0
    assert policy.allowed_distinct_field_counts == (2, 3)
    assert policy.require_two_or_three_fields is True
    assert policy.require_verified_fields is True
    assert policy.require_compatible_configuration is True
    assert policy.prevent_duplicate_active_jobs is True
    assert policy.prevent_duplicate_submissions is True
    assert policy.automatic_monitoring is True
    assert policy.automatic_result_collection is True
    assert policy.automatic_research_feedback is True
    assert policy.use_submission_unknown_state is True
    # Only an explicit policy object with a hard prohibition blocks live use.
    with pytest.raises(SimulationDisabledError):
        policy_from_config(
            {"simulation_policy": {"enabled": False}}
        ).require_live_submission_allowed()


def test_dry_run_policy_rejects_live_submission():
    policy = policy_from_config({
        "simulation_policy": {
            "enabled": True,
            "dry_run": True,
            "allow_automatic_submission": True,
        }
    })
    with pytest.raises(SimulationDryRunError):
        policy.require_live_submission_allowed()


def test_automatic_submission_flag_required():
    policy = policy_from_config({
        "simulation_policy": {
            "enabled": True,
            "dry_run": False,
            "allow_automatic_submission": False,
        }
    })
    with pytest.raises(SimulationPolicyError):
        policy.require_live_submission_allowed()


def test_legacy_keys_are_loaded_conservatively():
    policy = policy_from_config({
        "simulation_policy": {
            "enabled": False,
            "dry_run": True,
            "max_new_per_run": 5,
            "max_new_per_day": 7,
            "max_concurrent": 2,
            "require_validation": True,
            "block_exact_duplicates": True,
            "stop_on_auth_or_quota_error": True,
            "production_submission_enabled": False,
        }
    })
    assert policy.max_submissions_per_run == 5
    assert policy.max_submissions_per_day == 7
    assert policy.max_concurrent_simulations == 2
    assert policy.require_validated_expression is True
    assert policy.require_unique_fingerprint is True
    assert policy.allow_alpha_submission is False


def test_alpha_submission_or_live_trading_config_is_rejected():
    with pytest.raises(SimulationPolicyError):
        policy_from_config({
            "simulation_policy": {"allow_alpha_submission": True}
        })
    with pytest.raises(SimulationPolicyError):
        policy_from_config({
            "simulation_policy": {"allow_live_trading": True}
        })
    with pytest.raises(SimulationPolicyError):
        policy_from_config({
            "simulation_policy": {"production_submission_enabled": True}
        })


def test_research_filters_from_config():
    filters = research_filters_from_config(load_config())
    assert filters.sharpe_min == 3.0
    assert filters.fitness_min == 2.0
    assert filters.turnover_min == 0.02
    assert filters.turnover_max == 0.35


def test_payload_builder_uses_verified_protocol_shape():
    built = payload()
    assert set(built) == {"type", "settings", "regular"}
    assert built["type"] == "REGULAR"
    assert built["regular"] == EXPRESSION
    assert built["settings"]["region"] == "CHN"
    assert built["settings"]["language"] == "FASTEXPR"
    assert "truncation" in built["settings"]


def test_payload_builder_rejects_unknown_setting_and_invalid_shapes():
    with pytest.raises(SimulationPolicyError):
        build_simulation_payload(
            EXPRESSION, {**SETTINGS, "notARealSetting": 1}
        )
    with pytest.raises(SimulationPolicyError):
        validate_simulation_payload({
            "type": "SUPER",
            "settings": SETTINGS,
            "regular": EXPRESSION,
        })
    with pytest.raises(SimulationPolicyError):
        validate_simulation_payload({
            "type": "REGULAR",
            "settings": {**SETTINGS, "delay": 5},
            "regular": EXPRESSION,
        })
    with pytest.raises(SimulationPolicyError):
        validate_simulation_payload({
            "type": "REGULAR",
            "settings": SETTINGS,
            "regular": "",
        })


def test_resolve_location_accepts_relative_and_same_origin():
    url, sim_id = resolve_simulation_location("/simulations/abc123")
    assert url == "https://api.worldquantbrain.com/simulations/abc123"
    assert sim_id == "abc123"
    url, sim_id = resolve_simulation_location(
        "https://api.worldquantbrain.com/simulations/xyz"
    )
    assert sim_id == "xyz"
    with pytest.raises(MalformedResponseError):
        resolve_simulation_location("https://evil.example/simulations/xyz")
    with pytest.raises(MalformedResponseError):
        resolve_simulation_location("/alphas/abc")


def test_adapter_dry_run_makes_no_network_calls():
    session = FakeSession()
    adapter = BrainSimulationAdapter(
        config=BrainApiConfig(dry_run=True), session=session
    )
    assert adapter.status()["network_calls"] is False
    with pytest.raises(SimulationDryRunError):
        adapter.create_simulation(payload())
    with pytest.raises(SimulationDryRunError):
        adapter.get_simulation("abc")
    assert session.post_calls == []
    assert session.get_calls == []


def test_adapter_create_simulation_success():
    response = FakeResponse(
        201,
        headers={"Location": "/simulations/sim42"},
        text="",
    )
    session = FakeSession(post_response=response)
    adapter = live_adapter(session)
    result = adapter.create_simulation(payload())

    assert result["accepted"] is True
    assert result["simulation_id"] == "sim42"
    assert result["location_url"] == (
        "https://api.worldquantbrain.com/simulations/sim42"
    )
    assert len(session.post_calls) == 1
    assert session.post_calls[0]["json"] == payload()
    assert "cookies" not in str(result).lower()


def test_adapter_create_429_does_not_retry():
    session = FakeSession(
        post_response=FakeResponse(
            429,
            json_data={"detail": "rate limited"},
            headers={"Retry-After": "3.5"},
        )
    )
    adapter = live_adapter(session)
    with pytest.raises(RateLimitError) as exc_info:
        adapter.create_simulation(payload())
    assert exc_info.value.retry_after == 3.5
    assert len(session.post_calls) == 1


def test_adapter_create_auth_expired():
    session = FakeSession(post_response=FakeResponse(401, text="unauthorized"))
    adapter = live_adapter(session)
    with pytest.raises(AuthenticationExpiredError):
        adapter.create_simulation(payload())
    assert len(session.post_calls) == 1


def test_adapter_create_rejected():
    session = FakeSession(
        post_response=FakeResponse(
            400, json_data={"message": "invalid expression"}
        )
    )
    adapter = live_adapter(session)
    with pytest.raises(SubmissionRejectedError) as exc_info:
        adapter.create_simulation(payload())
    assert exc_info.value.status_code == 400


def test_adapter_create_network_timeout_is_ambiguous_no_retry():
    session = FakeSession(post_exception=requests.Timeout("timed out"))
    adapter = live_adapter(session)
    with pytest.raises(AmbiguousSubmissionError):
        adapter.create_simulation(payload())
    assert len(session.post_calls) == 1


def test_adapter_create_500_and_missing_location_are_ambiguous():
    session = FakeSession(post_response=FakeResponse(500, text="error"))
    adapter = live_adapter(session)
    with pytest.raises(AmbiguousSubmissionError):
        adapter.create_simulation(payload())

    session = FakeSession(post_response=FakeResponse(201, headers={}))
    adapter = live_adapter(session)
    with pytest.raises(AmbiguousSubmissionError):
        adapter.create_simulation(payload())


def test_adapter_get_simulation_progress_and_terminal():
    session = FakeSession(get_responses=[
        FakeResponse(
            200,
            json_data={"progress": 0.4},
            headers={"Retry-After": "2"},
        ),
        FakeResponse(
            200,
            json_data={"status": "COMPLETE", "alpha": "alpha1"},
        ),
    ])
    adapter = live_adapter(session)

    first = adapter.get_simulation("/simulations/sim1")
    assert first["terminal"] is False
    assert first["retry_after"] == 2.0
    assert first["progress"] == 0.4

    second = adapter.get_simulation("/simulations/sim1")
    assert second["terminal"] is True
    assert second["status"] == "COMPLETE"
    assert second["body"]["alpha"] == "alpha1"
    assert session.get_calls[0]["url"].endswith("/simulations/sim1")


def test_adapter_get_simulation_errors():
    adapter = live_adapter(FakeSession(get_responses=[
        FakeResponse(429, headers={"Retry-After": "1"}),
    ]))
    with pytest.raises(RateLimitError):
        adapter.get_simulation("sim1")

    adapter = live_adapter(FakeSession(get_responses=[FakeResponse(401)]))
    with pytest.raises(AuthenticationExpiredError):
        adapter.get_simulation("sim1")

    adapter = live_adapter(FakeSession(get_responses=[
        requests.ConnectionError("network down"),
    ]))
    with pytest.raises(PollingNetworkError):
        adapter.get_simulation("sim1")

    adapter = live_adapter(FakeSession(get_responses=[
        FakeResponse(200, json_data={"unexpected": True}),
    ]))
    with pytest.raises(MalformedResponseError):
        adapter.get_simulation("sim1")


def test_adapter_get_alpha_returns_details_or_unavailable():
    session = FakeSession(get_responses=[
        FakeResponse(200, json_data={"id": "a1", "is": {"sharpe": 1.5}}),
        FakeResponse(503, headers={"Retry-After": "5"}),
    ])
    adapter = live_adapter(session)
    result = adapter.get_alpha("a1")
    assert result["body"]["is"]["sharpe"] == 1.5
    with pytest.raises(AlphaDetailsUnavailableError) as exc_info:
        adapter.get_alpha("a1")
    assert exc_info.value.retry_after == 5.0
    with pytest.raises(MalformedResponseError):
        adapter.get_alpha("bad/id")
