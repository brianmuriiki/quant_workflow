"""Phase 2 tests: regional intelligence, sync, strict fields, concurrency.

All network interactions are mocked or local-only. No BRAIN API calls occur.
"""

import json
from pathlib import Path

import pytest

from brain_research.alpha_research.engine import build_candidate
from brain_research.analytics.metrics import summarize_by_dimension
from brain_research.expression_intelligence.operators import (
    DEFAULT_OPERATORS_PATH,
    load_operator_index,
)
from brain_research.expression_intelligence.validator import (
    expression_fingerprint,
)
from brain_research.fingerprint import simulation_fingerprint
from brain_research.hypothesis_engine.engine import generate_hypotheses
from brain_research.ledger import (
    add_experiment,
    connect,
    get_events,
    get_experiment,
    utc_now,
)
from brain_research.regional_intelligence import (
    RegionalIntelligenceError,
    build_regional_intelligence,
    fetch_simulation_options,
    normalize_region,
    normalize_regions,
    parse_simulation_options_schema,
)
from brain_research.reporting.reports import (
    concurrency_report,
    field_rule_report,
    regional_intelligence_report,
    sync_status_report,
)
from brain_research.simulation.exceptions import (
    AmbiguousSubmissionError,
    DuplicateCandidateError,
    QueueRejectionError,
    SubmissionLimitError,
)
from brain_research.simulation.feedback import generate_research_feedback
from brain_research.simulation.policy import policy_from_config
from brain_research.simulation.queue import (
    concurrency_evidence,
    enqueue_experiment,
    list_jobs,
    update_job,
    validate_candidate_for_simulation,
)
from brain_research.simulation.results import store_simulation_result
from brain_research.simulation.runner import run_simulations
from brain_research.synchronization import cache as sync_cache
from brain_research.synchronization.multi_region import (
    build_sync_plan,
    synchronize_configurations,
)
from brain_research.synchronization.synchronizer import synchronize

ROOT = Path(__file__).resolve().parents[1]
OPERATOR_INDEX = load_operator_index(DEFAULT_OPERATORS_PATH)

SETTINGS = {
    "language": "FASTEXPR",
    "instrumentType": "EQUITY",
    "region": "CHN",
    "universe": "TOP2000U",
    "delay": 1,
    "decay": 4,
    "neutralization": "SUBINDUSTRY",
}

VERIFIED_REPORT = {
    "regions": {
        "CHN": {
            "region": "CHN",
            "status": "verified",
            "delays": [1],
            "universes": {
                "TOP2000U": {
                    "status": "verified",
                    "delays": [1],
                    "evidence": ["recorded_api_observations"],
                }
            },
        }
    }
}


def fake_field(field_id, evidence="observed_field_response"):
    return {
        "id": field_id,
        "dataset_id": "ds1",
        "dataset_name": "ds1",
        "category": "Analyst",
        "subcategory": "Analyst Estimates",
        "type": "MATRIX",
        "description": "Analyst estimate field.",
        "compatibility": [{
            "region": "CHN",
            "universe": "TOP2000U",
            "delay": 1,
            "evidence": evidence,
        }],
    }


def fake_catalogue(count=8, evidence="observed_field_response"):
    return {
        "generated_at": "2026-01-01T00:00:00+00:00",
        "fields": [
            fake_field(f"field_{index}", evidence=evidence)
            for index in range(count)
        ],
    }


def add_candidate(
    conn,
    expression,
    field_ids,
    *,
    settings=None,
    status="validated",
):
    settings = dict(settings or SETTINGS)
    return add_experiment(
        conn,
        simulation_fingerprint(expression, settings),
        expression,
        "Phase 2 test hypothesis",
        settings["region"],
        settings,
        status=status,
        hypothesis_id="H-PHASE2",
        universe=settings["universe"],
        delay=settings["delay"],
        decay=settings.get("decay"),
        neutralization=settings.get("neutralization"),
        expression_fingerprint=expression_fingerprint(expression),
        field_ids=list(field_ids),
        operator_ids=[],
        validation_status="valid",
        validation_errors=[],
        simulation_status="not_submitted",
    )


def phase2_policy(**overrides):
    values = dict(
        enabled=True,
        dry_run=False,
        max_submissions_per_run=10,
        max_submissions_per_batch=10,
        max_submissions_per_day=20,
        max_concurrent_simulations=4,
        allow_automatic_submission=True,
        polling_interval_seconds=0.0,
        max_wait_seconds=60.0,
    )
    values.update(overrides)
    return policy_from_config({"simulation_policy": values})


class FakeSubmissionAdapter:
    def __init__(self, error=None):
        self.error = error
        self.create_calls = []
        self.request_log = []

    def create_simulation(self, payload):
        self.create_calls.append(payload)
        self.request_log.append({"method": "POST", "url": "/simulations"})
        if self.error is not None:
            raise self.error
        return {
            "accepted": True,
            "simulation_id": f"sim{len(self.create_calls)}",
            "location_url": "/simulations/x",
            "status_code": 201,
            "response_metadata": {"status_code": 201},
        }


# --- Regional intelligence -------------------------------------------------


def test_region_normalization_including_twn():
    assert normalize_region("Twn") == "TWN"
    assert normalize_region("twn") == "TWN"
    assert normalize_region("usa") == "USA"
    assert normalize_regions(["Twn", "TWN", "CHN", ""]) == ["TWN", "CHN"]


def test_local_regional_intelligence_distinguishes_evidence_states():
    report = build_regional_intelligence(
        requested_regions=["Twn", "CHN", "USA", "ALL"],
        dataset_catalogue={
            "datasets": [{
                "compatibility": [{
                    "region": "CHN",
                    "universe": "TOP2000U",
                    "delay": 1,
                    "evidence": "observed_dataset_response",
                }],
            }],
        },
        field_catalogue={"fields": []},
        data_categories=[{"region": ["USA", "ALL"]}],
        generated_at="2026-01-01T00:00:00+00:00",
    )
    assert report["requested_regions"] == ["TWN", "CHN", "USA", "ALL"]
    assert report["regions"]["CHN"]["status"] == "verified"
    assert "TOP2000U" in report["regions"]["CHN"]["universes"]
    assert report["regions"]["TWN"]["status"] == "unchecked"
    assert report["regions"]["USA"]["status"] == "metadata_only"
    assert report["regions"]["ALL"]["status"] == "metadata_only"
    assert report["verified_regions"] == ["CHN"]
    assert report["summary"]["requested_count"] == 4
    assert "Twn" in report["normalization"]


def test_parse_simulation_options_nested_choices():
    schema = {
        "actions": {
            "POST": {
                "settings": {
                    "children": {
                        "instrumentType": {"choices": ["EQUITY"]},
                        "region": {
                            "choices": {
                                "instrumentType": {
                                    "EQUITY": ["USA", "TWN", "ALL"]
                                }
                            }
                        },
                        "universe": {
                            "choices": {
                                "instrumentType": {
                                    "EQUITY": {
                                        "USA": ["TOP3000", "TOP1000"],
                                        "TWN": ["TOP500"],
                                        "ALL": ["LARGE"],
                                    }
                                }
                            }
                        },
                        "delay": {
                            "choices": {
                                "instrumentType": {
                                    "EQUITY": {
                                        "USA": [0, 1],
                                        "TWN": [1],
                                        "ALL": [1],
                                    }
                                }
                            }
                        },
                    }
                }
            }
        }
    }
    parsed = parse_simulation_options_schema(schema)
    assert parsed["regions"] == ["ALL", "TWN", "USA"]
    assert parsed["universes_by_region"]["TWN"] == ["TOP500"]
    assert parsed["delays_by_region"]["USA"] == [0, 1]
    assert parsed["complete_schema"] is True


class FakeResponse:
    def __init__(self, status_code, payload=None, headers=None):
        self.status_code = status_code
        self._payload = payload
        self.headers = headers or {}

    def json(self):
        return self._payload


class FakeOptionsSession:
    def __init__(self, responses):
        self.responses = list(responses)
        self.calls = 0

    def options(self, url, timeout=None):
        self.calls += 1
        item = self.responses.pop(0)
        if isinstance(item, Exception):
            raise item
        return item


def options_schema():
    return {
        "actions": {
            "POST": {
                "settings": {
                    "children": {
                        "instrumentType": {"choices": ["EQUITY"]},
                        "region": {
                            "choices": {
                                "instrumentType": {"EQUITY": ["USA", "TWN"]}
                            }
                        },
                        "universe": {
                            "choices": {
                                "instrumentType": {
                                    "EQUITY": {
                                        "USA": ["TOP3000"],
                                        "TWN": ["TOP500"],
                                    }
                                }
                            }
                        },
                        "delay": {
                            "choices": {
                                "instrumentType": {
                                    "EQUITY": {"USA": [1], "TWN": [1]}
                                }
                            }
                        },
                    }
                }
            }
        }
    }


def test_fetch_simulation_options_retries_429_then_succeeds():
    session = FakeOptionsSession([
        FakeResponse(429, headers={"Retry-After": "0"}),
        FakeResponse(200, payload=options_schema()),
    ])
    sleeps = []
    schema, parsed = fetch_simulation_options(
        session,
        "https://example.invalid",
        max_retries=2,
        backoff_seconds=(0, 0),
        sleep_fn=sleeps.append,
    )
    assert schema
    assert session.calls == 2
    assert len(sleeps) == 1
    assert parsed["regions"] == ["TWN", "USA"]
    assert len(parsed["request_log"]) == 2


def test_fetch_simulation_options_does_not_retry_auth_error():
    session = FakeOptionsSession([FakeResponse(401)])
    with pytest.raises(RegionalIntelligenceError):
        fetch_simulation_options(
            session,
            "https://example.invalid",
            max_retries=2,
            sleep_fn=lambda _: None,
        )
    assert session.calls == 1


# --- Synchronization -------------------------------------------------------


def test_local_synchronizer_writes_evidence_snapshots(tmp_path, monkeypatch):
    monkeypatch.setattr(sync_cache, "PLATFORM_DIR", tmp_path / "platform")
    config = {"regions": {"requested": ["Twn", "CHN", "USA"]}}
    changes = synchronize(config=config)

    assert changes["regional_intelligence"]["status"] == "created"
    assert changes["sync_status"]["status"] == "created"
    platform = tmp_path / "platform"
    regional = json.loads(
        (platform / "regional_intelligence.json").read_text()
    )
    status = json.loads((platform / "sync_status.json").read_text())
    capabilities = json.loads((platform / "capabilities.json").read_text())

    assert regional["network_calls"] == 0
    assert regional["regions"]["TWN"]["status"] == "unchecked"
    assert regional["regions"]["CHN"]["status"] == "verified"
    assert regional["regions"]["USA"]["status"] == "metadata_only"
    assert status["network_requests"] == 0
    assert status["region_statuses"]["TWN"] == "unchecked"
    assert capabilities["simulation_submission_enabled"] is False
    assert capabilities["network_discovery_enabled"] is False
    assert "CHN" in capabilities["verified_regions"]


def test_sync_plan_only_targets_verified_evidence():
    report = {
        "regions": {
            "CHN": {
                "status": "verified",
                "delays": [1],
                "universes": {
                    "TOP2000U": {
                        "delays": [1],
                        "evidence": ["recorded_api_observations"],
                    }
                },
            },
            "USA": {
                "status": "metadata_only",
                "delays": [],
                "universes": {},
            },
        }
    }
    plan = build_sync_plan(report)
    assert [(p["region"], p["universe"], p["delay"]) for p in plan] == [
        ("CHN", "TOP2000U", 1)
    ]
    assert all(item["evidence_status"] == "verified" for item in plan)


def test_multi_region_sync_stops_on_429_and_records_status(
    tmp_path, monkeypatch
):
    module = __import__(
        "brain_research.synchronization.multi_region",
        fromlist=["x"],
    )

    def fake_ingest_datasets(**kwargs):
        from brain_research.ingestion.datasets import DatasetRateLimitError

        raise DatasetRateLimitError("BRAIN returned HTTP 429.")

    monkeypatch.setattr(module, "ingest_datasets", fake_ingest_datasets)
    status_path = tmp_path / "sync_status.json"
    report = synchronize_configurations(
        session=object(),
        base_url="https://example.invalid",
        plan=[
            {"region": "CHN", "universe": "TOP2000U", "delay": 1},
            {"region": "ASI", "universe": "TOP500", "delay": 1},
        ],
        status_path=status_path,
    )
    assert report["stopped_reason"]
    assert "429" in report["stopped_reason"]
    assert len(report["targets"]) == 1
    assert report["targets"][0]["status"] == "stopped"
    assert status_path.exists()


def test_dataset_ingestion_preserves_page_progress_on_429(
    tmp_path, monkeypatch
):
    import brain_research.ingestion.datasets as module

    monkeypatch.setattr(module, "RAW_CACHE_DIR", tmp_path / "raw")

    class Response:
        def __init__(self, status_code, payload=None):
            self.status_code = status_code
            self._payload = payload

        def json(self):
            return self._payload

    class Session:
        def __init__(self, responses):
            self.responses = list(responses)
            self.calls = 0

        def get(self, url, params=None, timeout=None):
            self.calls += 1
            return self.responses.pop(0)

    session = Session([
        Response(200, {"count": 2, "results": [{"id": "ds1"}]}),
        Response(429),
    ])
    catalogue_path = tmp_path / "dataset_catalogue.json"
    with pytest.raises(module.DatasetRateLimitError):
        module.ingest_datasets(
            session=session,
            base_url="https://example.invalid",
            region="CHN",
            universe="TOP2000U",
            delay=1,
            limit=1,
            max_pages=5,
            catalogue_path=catalogue_path,
        )
    saved = json.loads(catalogue_path.read_text())
    assert saved["record_count"] == 1
    assert saved["datasets"][0]["id"] == "ds1"
    run = saved["ingestion_history"][-1]
    assert run["status"] == "rate_limited"
    assert run["pages_processed"] == 1
    assert run["configuration_complete"] is False
    assert session.calls == 2


# --- Strict 2/3 distinct-field generation ----------------------------------


def test_strict_generation_never_emits_one_or_four_field_expressions():
    catalogue = fake_catalogue(12)
    # Give each hypothesis meaningful descriptions to trigger keywords.
    for field in catalogue["fields"]:
        field["description"] = (
            "Analyst estimate revision forecast earnings surprise "
            "fundamental quality valuation multiple price momentum "
            "reversal volume liquidity predictive model sentiment score."
        )
    report = generate_hypotheses(catalogue, OPERATOR_INDEX)
    assert report["hypothesis_count"] > 0
    for hypothesis in report["hypotheses"]:
        assert 2 <= hypothesis["distinct_field_count"] <= 3
        assert hypothesis["field_count_compliant"] is True
        assert len(set(hypothesis["required_fields"])) in (2, 3)
        assert hypothesis["candidate_expression"]
    expressions = [h["candidate_expression"] for h in report["hypotheses"]]
    field_sets = [
        tuple(sorted(set(h["required_fields"])))
        for h in report["hypotheses"]
    ]
    assert len(expressions) == len(set(expressions))
    assert len(field_sets) == len(set(field_sets))


def test_alpha_candidate_rejects_one_and_four_fields_in_strict_mode():
    catalogue = fake_catalogue(6)
    base_hypothesis = {
        "hypothesis_id": "H-STRICT",
        "title": "Strict rule",
        "economic_rationale": "Test",
        "required_fields": ["field_0"],
        "dataset_ids": ["ds1"],
        "required_operators": ["rank"],
        "region": "CHN",
        "universe": "TOP2000U",
        "delay": 1,
        "decay_proposal": 4,
        "neutralization_proposal": "SUBINDUSTRY",
        "candidate_expression": "rank(field_0)",
        "research_priority": {"score": 0.8},
    }
    one = build_candidate(
        base_hypothesis,
        catalogue,
        OPERATOR_INDEX,
        field_count_rule="2_or_3",
        require_verified_compatibility=True,
    )
    assert one["status"] == "rejected"
    assert any(
        error["code"] == "insufficient_distinct_fields"
        for error in one["validation_errors"]
    )

    two = build_candidate(
        {
            **base_hypothesis,
            "required_fields": ["field_0", "field_1"],
            "required_operators": ["add", "rank"],
            "candidate_expression": "add(rank(field_0), rank(field_1))",
        },
        catalogue,
        OPERATOR_INDEX,
        field_count_rule="2_or_3",
        require_verified_compatibility=True,
    )
    assert two["status"] == "validated"
    assert two["distinct_field_count"] == 2

    four = build_candidate(
        {
            **base_hypothesis,
            "required_fields": [
                "field_0", "field_1", "field_2", "field_3"
            ],
            "required_operators": ["add", "rank"],
            "candidate_expression": (
                "add(add(rank(field_0), rank(field_1)), "
                "add(rank(field_2), rank(field_3)))"
            ),
        },
        catalogue,
        OPERATOR_INDEX,
        field_count_rule="2_or_3",
        require_verified_compatibility=True,
    )
    assert four["status"] == "rejected"
    assert any(
        error["code"] == "too_many_distinct_fields"
        for error in four["validation_errors"]
    )


def test_queue_enforces_verified_fields_and_strict_field_count():
    conn = connect(
        Path(__file__).parent / "tmp_phase2_queue.db"
    )
    conn.close()

    # Use an isolated temporary ledger per test invocation.
    import tempfile

    directory = tempfile.mkdtemp()
    conn = connect(Path(directory) / "ledger.db")
    policy = phase2_policy(
        max_submissions_per_batch=10,
        max_submissions_per_run=10,
    )
    catalogue = fake_catalogue(5)

    one_id = add_candidate(conn, "rank(field_0)", ["field_0"])
    with pytest.raises(QueueRejectionError) as exc_info:
        enqueue_experiment(
            conn, one_id, policy, catalogue, OPERATOR_INDEX,
            regional_report=VERIFIED_REPORT,
        )
    assert "distinct" in str(exc_info.value).lower()

    duplicate_id = add_candidate(
        conn,
        "add(rank(field_0), rank(field_0))",
        ["field_0"],
    )
    with pytest.raises(QueueRejectionError):
        enqueue_experiment(
            conn, duplicate_id, policy, catalogue, OPERATOR_INDEX,
            regional_report=VERIFIED_REPORT,
        )

    four_id = add_candidate(
        conn,
        "add(add(rank(field_0), rank(field_1)), "
        "add(rank(field_2), rank(field_3)))",
        ["field_0", "field_1", "field_2", "field_3"],
    )
    with pytest.raises(QueueRejectionError) as exc_info:
        enqueue_experiment(
            conn, four_id, policy, catalogue, OPERATOR_INDEX,
            regional_report=VERIFIED_REPORT,
        )
    assert "distinct" in str(exc_info.value).lower()

    two_id = add_candidate(
        conn,
        "add(rank(field_0), rank(field_1))",
        ["field_0", "field_1"],
    )
    job = enqueue_experiment(
        conn, two_id, policy, catalogue, OPERATOR_INDEX,
        regional_report=VERIFIED_REPORT,
    )
    assert job["status"] == "queued"

    # Duplicate active candidate cannot be queued again.
    active_id = add_candidate(
        conn,
        "add(rank(field_2), rank(field_3))",
        ["field_2", "field_3"],
    )
    job2 = enqueue_experiment(
        conn, active_id, policy, catalogue, OPERATOR_INDEX,
        regional_report=VERIFIED_REPORT,
    )
    update_job(conn, job2["id"], status="submitted", simulation_id="simA")
    # Same experiment fingerprint is already represented; direct second
    # enqueue of the same experiment must be rejected.
    with pytest.raises(DuplicateCandidateError):
        enqueue_experiment(
            conn, active_id, policy, catalogue, OPERATOR_INDEX,
            regional_report=VERIFIED_REPORT,
        )

    # Metadata-only evidence is not accepted as verified.
    weak_catalogue = fake_catalogue(5, evidence="metadata_only")
    weak_id = add_candidate(
        conn,
        "add(rank(field_4), rank(field_0))",
        ["field_4", "field_0"],
    )
    with pytest.raises(QueueRejectionError) as exc_info:
        enqueue_experiment(
            conn, weak_id, policy, weak_catalogue, OPERATOR_INDEX,
            regional_report=VERIFIED_REPORT,
        )
    assert "compatibility" in str(exc_info.value).lower()

    # Unverified configuration is rejected when policy requires it.
    unverified_settings = {**SETTINGS, "region": "USA", "universe": "TOP3000"}
    usa_id = add_candidate(
        conn,
        "add(rank(field_0), rank(field_1))",
        ["field_0", "field_1"],
        settings=unverified_settings,
    )
    record = get_experiment(conn, usa_id)
    report = validate_candidate_for_simulation(
        record, policy, catalogue, OPERATOR_INDEX,
        regional_report=VERIFIED_REPORT,
    )
    assert report["valid"] is False
    assert any(
        error["code"] == "unverified_configuration"
        for error in report["errors"]
    )


# --- Config, batch, and concurrency enforcement ----------------------------


def test_default_config_policy_enforces_phase2_limits():
    config = json.loads(
        (ROOT / "config" / "research.yaml").read_text()
    ) if False else None
    from brain_research.config import load_config

    policy = policy_from_config(load_config())
    assert policy.enabled is True
    assert policy.dry_run is False
    assert policy.allow_automatic_submission is True
    assert policy.max_concurrent_simulations == 4
    assert policy.max_submissions_per_batch == 5
    assert policy.require_two_or_three_fields is True
    assert policy.max_qualifying_alphas == 10
    assert policy.target_sharpe == 2.2
    assert policy.target_fitness == 1.0
    assert policy.allowed_distinct_field_counts == (2, 3)


def test_global_four_concurrency_limit_is_enforced(tmp_path):
    conn = connect(tmp_path / "ledger.db")
    policy = phase2_policy(
        max_submissions_per_run=10,
        max_submissions_per_batch=10,
        max_submissions_per_day=20,
        max_concurrent_simulations=4,
    )
    catalogue = fake_catalogue(12)
    experiments = []
    for index in range(6):
        expression = (
            f"add(rank(field_{index * 2}), rank(field_{index * 2 + 1}))"
        )
        experiment_id = add_candidate(
            conn,
            expression,
            [f"field_{index * 2}", f"field_{index * 2 + 1}"],
        )
        enqueue_experiment(
            conn, experiment_id, policy, catalogue, OPERATOR_INDEX
        )
        experiments.append(experiment_id)

    adapter = FakeSubmissionAdapter()
    result = run_simulations(
        conn,
        policy,
        field_catalogue=catalogue,
        operator_index=OPERATOR_INDEX,
        adapter=adapter,
        confirm_live=True,
    )
    assert result["submitted_count"] == 4
    assert len(adapter.create_calls) == 4
    assert "Concurrent simulation limit" in result["stopped_reason"]
    statuses = [job["status"] for job in list_jobs(conn)]
    assert statuses == [
        "submitted", "submitted", "submitted", "submitted",
        "queued", "queued",
    ]
    evidence = concurrency_evidence(conn, policy)
    assert evidence["configured_max_concurrent_simulations"] == 4
    assert evidence["active_job_count"] == 4
    assert evidence["limit_reached"] is True
    assert evidence["remaining_capacity"] == 0


def test_batch_limit_blocks_submission_before_run_limit(tmp_path):
    conn = connect(tmp_path / "ledger.db")
    policy = phase2_policy(
        max_submissions_per_run=5,
        max_submissions_per_batch=2,
        max_concurrent_simulations=4,
    )
    catalogue = fake_catalogue(6)
    for index in range(3):
        experiment_id = add_candidate(
            conn,
            f"add(rank(field_{index * 2}), rank(field_{index * 2 + 1}))",
            [f"field_{index * 2}", f"field_{index * 2 + 1}"],
        )
        enqueue_experiment(
            conn, experiment_id, policy, catalogue, OPERATOR_INDEX
        )

    adapter = FakeSubmissionAdapter()
    result = run_simulations(
        conn,
        policy,
        field_catalogue=catalogue,
        operator_index=OPERATOR_INDEX,
        adapter=adapter,
        confirm_live=True,
    )
    assert result["submitted_count"] == 2
    assert "Per-batch" in result["stopped_reason"]
    assert [job["status"] for job in list_jobs(conn)] == [
        "submitted", "submitted", "queued"
    ]

    with pytest.raises(SubmissionLimitError) as exc_info:
        from brain_research.simulation.queue import check_submission_limits

        check_submission_limits(
            conn, policy, batch_submitted=2, additional=1
        )
    assert "Per-batch" in str(exc_info.value)


def test_ambiguous_submission_records_submission_unknown(tmp_path):
    conn = connect(tmp_path / "ledger.db")
    policy = phase2_policy()
    catalogue = fake_catalogue(2)
    experiment_id = add_candidate(
        conn,
        "add(rank(field_0), rank(field_1))",
        ["field_0", "field_1"],
    )
    enqueue_experiment(
        conn, experiment_id, policy, catalogue, OPERATOR_INDEX
    )
    adapter = FakeSubmissionAdapter(
        error=AmbiguousSubmissionError("network timeout")
    )
    with pytest.raises(AmbiguousSubmissionError):
        run_simulations(
            conn,
            policy,
            field_catalogue=catalogue,
            operator_index=OPERATOR_INDEX,
            adapter=adapter,
            confirm_live=True,
        )
    job = list_jobs(conn)[0]
    assert job["status"] == "ambiguous"
    events = get_events(conn, experiment_id)
    ambiguous_events = [
        event for event in events
        if event["event_type"] == "simulation_submission_ambiguous"
    ]
    assert ambiguous_events[-1]["details"]["submission_state"] == (
        "SUBMISSION_UNKNOWN"
    )


# --- Analytics, feedback, reporting ---------------------------------------


def test_analytics_and_feedback_group_by_region_and_universe(tmp_path):
    rows = [
        {
            "classification": "NEEDS_IMPROVEMENT",
            "region": "CHN",
            "universe": "TOP2000U",
            "metrics": {"sharpe": 1.5, "fitness": 1.0},
            "missing_metrics": ["self_correlation"],
        },
        {
            "classification": "REJECTED",
            "region": "ASI",
            "universe": "TOP500",
            "metrics": {"sharpe": -0.5, "fitness": None},
            "missing_metrics": ["fitness"],
        },
    ]
    by_region = summarize_by_dimension(rows, "region")
    assert by_region["CHN"]["count"] == 1
    assert by_region["CHN"]["metrics"]["sharpe"]["mean"] == 1.5
    assert by_region["ASI"]["classification_counts"]["REJECTED"] == 1

    conn = connect(tmp_path / "ledger.db")
    experiment_id = add_candidate(
        conn,
        "add(rank(field_0), rank(field_1))",
        ["field_0", "field_1"],
    )
    store_simulation_result(
        conn,
        job_id=1,
        experiment_id=experiment_id,
        simulation_id="sim1",
        alpha_id="alpha1",
        simulation_status="COMPLETE",
        classification="NEEDS_IMPROVEMENT",
        expression="add(rank(field_0), rank(field_1))",
        region="CHN",
        universe="TOP2000U",
        delay=1,
        decay=4,
        neutralization="SUBINDUSTRY",
        metrics={"sharpe": 1.2, "fitness": 0.9, "returns": 0.1,
                 "turnover": 0.2, "drawdown": -0.05,
                 "self_correlation": None,
                 "production_correlation": None},
        available_metrics=["sharpe", "fitness", "returns", "turnover",
                           "drawdown"],
        missing_metrics=["self_correlation", "production_correlation"],
        self_correlation=None,
        production_correlation=None,
        error_message=None,
        submission_at=utc_now(),
        completion_at=utc_now(),
        raw_simulation={},
        raw_alpha={},
        response_metadata={},
    )
    feedback = generate_research_feedback(conn)
    assert feedback["summary"]["by_region"]["CHN"]["count"] == 1
    assert feedback["summary"]["by_universe"]["TOP2000U"]["count"] == 1
    assert "CHN_TOP2000U_D1" in feedback["summary"]["by_configuration"]
    assert any(
        item["code"] == "regional_universe_coverage"
        for item in feedback["recommendations"]
    )


def test_phase2_markdown_reports_include_required_evidence():
    report = build_regional_intelligence(
        requested_regions=["CHN", "TWN", "USA"],
        dataset_catalogue={"datasets": []},
        field_catalogue={"fields": []},
        data_categories=[{"region": ["USA"]}],
        generated_at="2026-01-01T00:00:00+00:00",
    )
    text = regional_intelligence_report(report)
    assert "TWN" in text
    assert "unchecked" in text
    assert "metadata_only" in text
    assert "Twn` -> `TWN" in text

    sync_text = sync_status_report({
        "last_sync": "2026-01-01T00:00:00+00:00",
        "mode": "local",
        "network_requests": 0,
        "verified_regions": ["CHN"],
        "region_statuses": {"CHN": "verified", "TWN": "unchecked"},
        "catalogues": {"field_count": 10, "dataset_count": 2},
    })
    assert "CHN" in sync_text
    assert "Network requests: 0" in sync_text

    field_text = field_rule_report([
        {"field_ids": ["a"]},
        {"field_ids": ["a", "b"]},
        {"field_ids": ["a", "b", "c"]},
        {"field_ids": ["a", "b", "c", "d"]},
        {"field_ids": ["a", "a", "b"]},
    ])
    assert "Compliant with 2/3 distinct-field rule: 3" in field_text
    assert "Non-compliant: 2" in field_text

    policy = policy_from_config({
        "simulation_policy": {
            "enabled": False,
            "dry_run": True,
            "max_concurrent_simulations": 4,
        }
    })
    concurrency_text = concurrency_report(policy, {
        "active_job_count": 0,
        "remaining_capacity": 4,
        "limit_reached": False,
        "enforcement": "test evidence",
    })
    assert "Configured global max concurrent simulations: 4" in (
        concurrency_text
    )


def test_full_platform_sync_orders_metadata_options_and_evidenced_data(
    tmp_path, monkeypatch
):
    from brain_research import metadata as metadata_module
    from brain_research import regional_intelligence as ri
    from brain_research.synchronization import cache as cache_module
    from brain_research.synchronization import multi_region as mr
    from brain_research.synchronization import synchronizer as sync_module

    monkeypatch.setattr(cache_module, "PLATFORM_DIR", tmp_path / "platform")
    calls = []

    def fake_metadata(session, base_url, resources=None, force=False, stats=None):
        calls.append(("metadata", list(resources or [])))
        if stats is not None:
            stats["network_requests"] = 1
            stats["resources"] = {
                name: {"source": "api", "records": 1}
                for name in (resources or [])
            }
        return {name: [{"id": "x"}] for name in (resources or [])}

    def fake_snapshots(**kwargs):
        calls.append(("options", kwargs.get("discover")))
        cache_module.save_json("sync_status", {
            "mode": "authenticated OPTIONS /simulations",
            "discovery_error": None,
            "network_requests": 1,
            "requested_regions": ["CHN", "TWN"],
            "region_statuses": {"CHN": "verified", "TWN": "verified"},
            "verified_regions": ["CHN", "TWN"],
        })
        cache_module.save_json("capabilities", {
            "simulation_submission_enabled": False,
            "network_requests": 1,
        })
        return {"sync_status": {"status": "created"}}

    def fake_data(session, base_url, plan, **kwargs):
        calls.append(("data", [(p["region"], p["universe"]) for p in plan]))
        assert kwargs["status_path"] is None
        return {
            "generated_at": "2026-01-01T00:00:00+00:00",
            "network_requests_upper_bound": 2,
            "stopped_reason": None,
            "targets": [{
                "region": "TWN",
                "universe": "TOP500",
                "delay": 1,
                "status": "synced",
            }],
        }

    monkeypatch.setattr(metadata_module, "discover_metadata", fake_metadata)
    monkeypatch.setattr(sync_module, "synchronize", fake_snapshots)
    monkeypatch.setattr(mr, "synchronize_configurations", fake_data)
    monkeypatch.setattr(
        ri,
        "load_regional_intelligence",
        lambda: {
            "regions": {
                "TWN": {
                    "status": "verified",
                    "delays": [1],
                    "universes": {
                        "TOP500": {
                            "delays": [1],
                            "evidence": ["authenticated_options_schema"],
                        }
                    },
                }
            }
        },
    )

    result = mr.synchronize_platform(
        session=object(),
        base_url="https://example.invalid",
        config={"regions": {"requested": ["CHN", "TWN"]}},
    )

    assert calls == [
        ("metadata", ["operators", "data_categories"]),
        ("options", True),
        ("data", [("TWN", "TOP500")]),
    ]
    assert result["network_requests"] == 4
    status = cache_module.load_json("sync_status")
    assert status["mode"] == "authenticated_full_sync"
    assert status["plan_target_count"] == 1
    assert status["metadata_sync"]["resources"]["operators"]["source"] == "api"
    assert status["dataset_field_sync"]["targets"][0]["status"] == "synced"
    assert status["network_requests"] == 4
    caps = cache_module.load_json("capabilities")
    assert caps["simulation_submission_enabled"] is False
    assert caps["dataset_field_targets_synced"] == 1
