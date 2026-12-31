
import pytest

from brain_research.ingestion.fields import (
    FieldIngestionError,
    FieldRateLimitError,
    configuration_key,
    raw_cache_path,
    validate_payload,
    fetch_field_page,
    ingest_fields,
)


def sample_field():
    return {
        "id": "actual_update_flag_bps",
        "description": "Book value per share update flag.",
        "dataset": {
            "id": "analyst10",
            "name": "Performance-Weighted Analyst Estimates",
        },
        "category": {
            "id": "analyst",
            "name": "Analyst",
        },
        "subcategory": {
            "id": "analyst-analyst-estimates",
            "name": "Analyst Estimates",
        },
        "region": "CHN",
        "delay": 1,
        "universe": "TOP2000U",
        "type": "MATRIX",
        "dateCoverage": 1.0,
        "coverage": 1.0,
        "userCount": 13,
        "alphaCount": 20,
        "pyramidMultiplier": 1.8,
        "themes": [],
        "dateCreated": "2026-04-01",
        "underutilized": True,
    }


def sample_payload():
    return {
        "count": 1,
        "results": [sample_field()],
    }


def test_configuration_key():
    assert configuration_key(
        "CHN", "TOP2000U", 1
    ) == "CHN_TOP2000U_D1"


def test_raw_cache_path_separates_datasets_and_pages():
    first = raw_cache_path(
        "CHN", "TOP2000U", 1, "analyst10", 0
    )

    second = raw_cache_path(
        "CHN", "TOP2000U", 1, "analyst10", 25
    )

    third = raw_cache_path(
        "CHN", "TOP2000U", 1, "fundamental", 0
    )

    assert first != second
    assert first != third


def test_validate_field_payload():
    payload = sample_payload()

    assert validate_payload(
        payload, "analyst10"
    ) == payload


def test_reject_invalid_field_payload():
    with pytest.raises(FieldIngestionError):
        validate_payload({"results": []})


def test_reject_wrong_dataset():
    payload = sample_payload()
    payload["results"][0]["dataset"]["id"] = "other_dataset"

    with pytest.raises(FieldIngestionError):
        validate_payload(payload, "analyst10")


def test_fetch_field_page(monkeypatch, tmp_path):
    import brain_research.ingestion.fields as module

    monkeypatch.setattr(module, "RAW_CACHE_DIR", tmp_path)

    class FakeResponse:
        status_code = 200

        def json(self):
            return sample_payload()

    class FakeSession:
        def __init__(self):
            self.calls = 0

        def get(self, *args, **kwargs):
            self.calls += 1
            return FakeResponse()

    session = FakeSession()

    first = module.fetch_field_page(
        session,
        "https://api.worldquantbrain.com",
        "CHN",
        "TOP2000U",
        1,
        "analyst10",
        25,
        0,
    )

    second = module.fetch_field_page(
        session,
        "https://api.worldquantbrain.com",
        "CHN",
        "TOP2000U",
        1,
        "analyst10",
        25,
        0,
    )

    assert first == second
    assert session.calls == 1


def test_fetch_field_page_stops_on_rate_limit(monkeypatch, tmp_path):
    import brain_research.ingestion.fields as module

    monkeypatch.setattr(module, "RAW_CACHE_DIR", tmp_path)

    class FakeResponse:
        status_code = 429

    class FakeSession:
        def get(self, *args, **kwargs):
            return FakeResponse()

    with pytest.raises(FieldRateLimitError):
        module.fetch_field_page(
            FakeSession(),
            "https://api.worldquantbrain.com",
            "CHN",
            "TOP2000U",
            1,
            "analyst10",
            25,
            0,
        )


def test_ingest_fields_persists_catalogue(monkeypatch, tmp_path):
    import brain_research.ingestion.fields as module

    monkeypatch.setattr(module, "RAW_CACHE_DIR", tmp_path / "raw")

    class FakeResponse:
        status_code = 200

        def json(self):
            return sample_payload()

    class FakeSession:
        def get(self, *args, **kwargs):
            return FakeResponse()

    catalogue_path = tmp_path / "field_catalogue.json"

    catalogue = ingest_fields(
        session=FakeSession(),
        base_url="https://api.worldquantbrain.com",
        region="CHN",
        universe="TOP2000U",
        delay=1,
        dataset_id="analyst10",
        limit=25,
        max_pages=1,
        catalogue_path=catalogue_path,
    )

    assert catalogue["field_count"] == 1
    assert catalogue["fields"][0]["id"] == "actual_update_flag_bps"
    assert catalogue["fields"][0]["evidence"] == "verified_api"
    assert catalogue["ingestion_history"][0]["configuration_complete"] is True
    assert catalogue_path.exists()


# ---------------------------------------------------------------------------
# Interruption-safe incremental ingestion regression tests
# ---------------------------------------------------------------------------

import json

import requests

from brain_research.field_intelligence.fields import load_catalogue

BASE = "https://api.worldquantbrain.com"


def make_field(field_id, description=None, **overrides):
    record = {
        "id": field_id,
        "description": description or f"Description for {field_id}.",
        "dataset": {
            "id": "analyst10",
            "name": "Performance-Weighted Analyst Estimates",
        },
        "category": {"id": "analyst", "name": "Analyst"},
        "subcategory": {
            "id": "analyst-analyst-estimates",
            "name": "Analyst Estimates",
        },
        "region": "CHN",
        "delay": 1,
        "universe": "TOP2000U",
        "type": "MATRIX",
        "dateCoverage": 1.0,
        "coverage": 1.0,
        "userCount": 1,
        "alphaCount": 0,
        "themes": [],
    }
    record.update(overrides)
    return record


def make_payload(count, field_ids, **field_kwargs):
    return {
        "count": count,
        "results": [
            make_field(field_id, **field_kwargs)
            for field_id in field_ids
        ],
    }


class FakeResponse:
    def __init__(self, status_code=200, payload=None, invalid_json=False):
        self.status_code = status_code
        self._payload = payload
        self._invalid_json = invalid_json

    def json(self):
        if self._invalid_json:
            raise ValueError("not json")
        return self._payload


class ScriptedSession:
    """Returns scripted responses in order; an Exception raises on get()."""

    def __init__(self, responses):
        self.responses = list(responses)
        self.calls = 0
        self.offsets = []

    def get(self, url, params=None, timeout=None):
        self.calls += 1
        self.offsets.append((params or {}).get("offset"))
        item = self.responses.pop(0)
        if isinstance(item, Exception):
            raise item
        return item


@pytest.fixture
def isolated(monkeypatch, tmp_path):
    import brain_research.ingestion.fields as module

    monkeypatch.setattr(module, "RAW_CACHE_DIR", tmp_path / "raw")
    catalogue_path = tmp_path / "field_catalogue.json"
    return module, tmp_path, catalogue_path


def run_ingest(module, session, catalogue_path, **kwargs):
    options = dict(
        session=session,
        base_url=BASE,
        region="CHN",
        universe="TOP2000U",
        delay=1,
        dataset_id="analyst10",
        limit=25,
        max_pages=1,
        catalogue_path=catalogue_path,
    )
    options.update(kwargs)
    return module.ingest_fields(**options)


def test_successful_first_page_records_complete_state(isolated):
    module, tmp_path, catalogue_path = isolated
    session = ScriptedSession([
        FakeResponse(200, make_payload(1, ["field_a"])),
    ])

    catalogue = run_ingest(module, session, catalogue_path)

    assert session.calls == 1
    assert catalogue["field_count"] == 1
    run = catalogue["ingestion_history"][-1]
    assert run["status"] == "completed"
    assert run["complete"] is True
    assert run["configuration_complete"] is True
    assert run["reported_total"] == 1
    assert run["offsets"] == [0]
    assert run["api_offsets"] == [0]
    assert run["records_collected"] == 1
    assert run["records_new"] == 1
    assert run["dataset_field_count"] == 1
    assert run["catalogue_field_count"] == 1
    state = catalogue["ingestion_state"]["CHN_TOP2000U_D1/analyst10"]
    assert state["status"] == "completed"
    assert catalogue_path.exists()


def test_successful_multiple_pages(isolated):
    module, tmp_path, catalogue_path = isolated
    session = ScriptedSession([
        FakeResponse(200, make_payload(3, ["f1", "f2"])),
        FakeResponse(200, make_payload(3, ["f3"])),
    ])

    catalogue = run_ingest(
        module, session, catalogue_path, limit=2, max_pages=3
    )

    assert session.calls == 2
    run = catalogue["ingestion_history"][-1]
    assert run["status"] == "completed"
    assert run["offsets"] == [0, 2]
    assert run["records_collected"] == 3
    assert run["pages_processed"] == 2
    assert {f["id"] for f in catalogue["fields"]} == {"f1", "f2", "f3"}


def test_rate_limit_after_successful_pages_preserves_progress(isolated):
    module, tmp_path, catalogue_path = isolated
    session = ScriptedSession([
        FakeResponse(200, make_payload(5, ["f1", "f2"])),
        FakeResponse(429),
    ])

    with pytest.raises(FieldRateLimitError):
        run_ingest(
            module, session, catalogue_path, limit=2, max_pages=5
        )

    catalogue = load_catalogue(catalogue_path)
    assert catalogue["field_count"] == 2
    assert {f["id"] for f in catalogue["fields"]} == {"f1", "f2"}

    run = catalogue["ingestion_history"][-1]
    assert run["status"] == "rate_limited"
    assert run["complete"] is False
    assert run["configuration_complete"] is False
    assert run["reported_total"] == 5
    assert run["offsets"] == [0]
    assert run["api_offsets"] == [0]
    assert run["records_collected"] == 2
    assert "429" in run["error"]


def test_network_exception_after_successful_pages(isolated):
    module, tmp_path, catalogue_path = isolated
    session = ScriptedSession([
        FakeResponse(200, make_payload(5, ["f1", "f2"])),
        requests.ConnectionError("network down"),
    ])

    with pytest.raises(FieldIngestionError):
        run_ingest(
            module, session, catalogue_path, limit=2, max_pages=5
        )

    catalogue = load_catalogue(catalogue_path)
    assert catalogue["field_count"] == 2
    run = catalogue["ingestion_history"][-1]
    assert run["status"] == "failed"
    assert run["complete"] is False
    assert "ConnectionError" in run["error"]
    assert run["reported_total"] == 5
    assert run["offsets"] == [0]


def test_malformed_response_is_handled_safely(isolated):
    module, tmp_path, catalogue_path = isolated
    session = ScriptedSession([
        FakeResponse(200, invalid_json=True),
    ])

    with pytest.raises(FieldIngestionError):
        run_ingest(module, session, catalogue_path)

    catalogue = load_catalogue(catalogue_path)
    assert catalogue["field_count"] == 0
    run = catalogue["ingestion_history"][-1]
    assert run["status"] == "failed"
    assert "invalid JSON" in run["error"]


def test_malformed_payload_missing_count_is_handled(isolated):
    module, tmp_path, catalogue_path = isolated
    session = ScriptedSession([
        FakeResponse(200, {"results": [make_field("f1")]}),
    ])

    with pytest.raises(FieldIngestionError):
        run_ingest(module, session, catalogue_path)

    catalogue = load_catalogue(catalogue_path)
    assert catalogue["field_count"] == 0
    assert catalogue["ingestion_history"][-1]["status"] == "failed"


def test_cache_reuse_without_api_requests(isolated):
    module, tmp_path, catalogue_path = isolated
    for offset, payload in (
        (0, make_payload(4, ["f1", "f2"])),
        (2, make_payload(4, ["f3", "f4"])),
    ):
        path = module.raw_cache_path(
            "CHN", "TOP2000U", 1, "analyst10", offset
        )
        module.save_raw_response(payload, path)

    session = ScriptedSession([])

    catalogue = run_ingest(
        module, session, catalogue_path, limit=2, max_pages=1
    )

    assert session.calls == 0
    run = catalogue["ingestion_history"][-1]
    assert run["status"] == "completed"
    assert run["api_pages"] == 0
    assert run["cached_pages"] == 2
    assert run["cached_offsets"] == [0, 2]
    assert run["api_offsets"] == []
    assert catalogue["field_count"] == 4


def test_resume_after_rate_limit_reuses_cache_and_completes(isolated):
    module, tmp_path, catalogue_path = isolated
    first_session = ScriptedSession([
        FakeResponse(200, make_payload(5, ["f1", "f2"])),
        FakeResponse(429),
    ])

    with pytest.raises(FieldRateLimitError):
        run_ingest(
            module, first_session, catalogue_path, limit=2, max_pages=5
        )

    second_session = ScriptedSession([
        FakeResponse(200, make_payload(5, ["f3", "f4"])),
        FakeResponse(200, make_payload(5, ["f5"])),
    ])

    catalogue = run_ingest(
        module, second_session, catalogue_path, limit=2, max_pages=5
    )

    # Cached offset 0 is reused, not re-requested.
    assert second_session.offsets == [2, 4]
    run = catalogue["ingestion_history"][-1]
    assert run["status"] == "completed"
    assert run["complete"] is True
    assert run["cached_offsets"] == [0]
    assert run["api_offsets"] == [2, 4]
    assert run["records_from_cache"] == 2
    assert run["records_from_api"] == 3
    assert run["records_new"] == 3
    assert run["records_collected"] == 5
    assert catalogue["field_count"] == 5

    # Earlier history remains intact.
    assert len(catalogue["ingestion_history"]) == 2
    assert catalogue["ingestion_history"][0]["status"] == "rate_limited"


def test_max_pages_counts_only_new_api_pages(isolated):
    module, tmp_path, catalogue_path = isolated
    # Pre-seed two cached pages covering offsets 0 and 2.
    for offset, payload in (
        (0, make_payload(9, ["f1", "f2"])),
        (2, make_payload(9, ["f3", "f4"])),
    ):
        path = module.raw_cache_path(
            "CHN", "TOP2000U", 1, "analyst10", offset
        )
        module.save_raw_response(payload, path)

    session = ScriptedSession([
        FakeResponse(200, make_payload(9, ["f5", "f6"])),
    ])

    catalogue = run_ingest(
        module, session, catalogue_path, limit=2, max_pages=1
    )

    assert session.calls == 1
    assert session.offsets == [4]
    run = catalogue["ingestion_history"][-1]
    assert run["status"] == "partial"
    assert run["complete"] is False
    assert run["completion_reason"] == "batch_limit_reached"
    assert run["cached_pages"] == 2
    assert run["api_pages"] == 1
    assert run["cached_offsets"] == [0, 2]
    assert run["api_offsets"] == [4]
    assert catalogue["field_count"] == 6


def test_duplicate_records_within_page_are_deduplicated(isolated):
    module, tmp_path, catalogue_path = isolated
    payload = {
        "count": 2,
        "results": [
            make_field("f1"),
            make_field("f1"),
            make_field("f2"),
        ],
    }
    session = ScriptedSession([FakeResponse(200, payload)])

    catalogue = run_ingest(module, session, catalogue_path)

    assert catalogue["field_count"] == 2
    run = catalogue["ingestion_history"][-1]
    assert run["duplicates_skipped"] == 1
    assert run["duplicate_ids"] == ["f1"]
    assert run["status"] == "completed"


def test_duplicate_page_records_are_detected_and_not_counted_complete(isolated):
    module, tmp_path, catalogue_path = isolated
    session = ScriptedSession([
        FakeResponse(200, make_payload(4, ["f1", "f2"])),
        FakeResponse(200, make_payload(4, ["f1", "f2"])),
    ])

    catalogue = run_ingest(
        module, session, catalogue_path, limit=2, max_pages=5
    )

    run = catalogue["ingestion_history"][-1]
    assert catalogue["field_count"] == 2
    assert run["status"] == "partial"
    assert run["complete"] is False
    assert run["completion_reason"] == "unique_count_below_reported_total"
    assert run["duplicates_skipped"] == 2


def test_metadata_conflict_is_recorded_on_reingest(isolated):
    module, tmp_path, catalogue_path = isolated
    first = ScriptedSession([
        FakeResponse(200, make_payload(1, ["f1"], description="First")),
    ])
    run_ingest(module, first, catalogue_path)

    second = ScriptedSession([
        FakeResponse(200, make_payload(1, ["f1"], description="Second")),
    ])
    catalogue = run_ingest(
        module, second, catalogue_path, refresh=True
    )

    assert catalogue["field_count"] == 1
    field = catalogue["fields"][0]
    assert field["description"] == "First"
    assert any(
        conflict["attribute"] == "description"
        and conflict["existing"] == "First"
        and conflict["incoming"] == "Second"
        for conflict in field["metadata_conflicts"]
    )
    assert len(field["source_records"]) == 2


def test_changed_total_within_run_stops_safely(isolated):
    module, tmp_path, catalogue_path = isolated
    session = ScriptedSession([
        FakeResponse(200, make_payload(4, ["f1", "f2"])),
        FakeResponse(200, make_payload(5, ["f3", "f4"])),
    ])

    with pytest.raises(FieldIngestionError):
        run_ingest(
            module, session, catalogue_path, limit=2, max_pages=5
        )

    catalogue = load_catalogue(catalogue_path)
    assert catalogue["field_count"] == 2
    run = catalogue["ingestion_history"][-1]
    assert run["status"] == "failed"
    assert run["completion_reason"] == "total_changed"
    assert run["reported_total"] == 4
    assert run["offsets"] == [0]


def test_changed_total_across_runs_is_recorded(isolated):
    module, tmp_path, catalogue_path = isolated
    first = ScriptedSession([
        FakeResponse(200, make_payload(1, ["f1"])),
    ])
    run_ingest(module, first, catalogue_path)

    second = ScriptedSession([
        FakeResponse(200, make_payload(2, ["f1", "f2"])),
    ])
    catalogue = run_ingest(
        module, second, catalogue_path, limit=2, refresh=True
    )

    run = catalogue["ingestion_history"][-1]
    assert run["status"] == "completed"
    assert run["total_changed_from_previous"] is True
    assert run["previous_reported_total"] == 1
    assert run["reported_total"] == 2


def test_empty_response_with_zero_count_completes(isolated):
    module, tmp_path, catalogue_path = isolated
    session = ScriptedSession([
        FakeResponse(200, {"count": 0, "results": []}),
    ])

    catalogue = run_ingest(module, session, catalogue_path)

    run = catalogue["ingestion_history"][-1]
    assert run["status"] == "completed"
    assert run["complete"] is True
    assert run["completion_reason"] == "reported_total_zero"
    assert catalogue["field_count"] == 0


def test_empty_page_before_reported_total_is_partial(isolated):
    module, tmp_path, catalogue_path = isolated
    session = ScriptedSession([
        FakeResponse(200, {"count": 4, "results": []}),
    ])

    catalogue = run_ingest(module, session, catalogue_path)

    run = catalogue["ingestion_history"][-1]
    assert run["status"] == "partial"
    assert run["complete"] is False
    assert run["completion_reason"] == "empty_page_before_reported_total"


def test_incomplete_final_page_is_not_complete(isolated):
    module, tmp_path, catalogue_path = isolated
    session = ScriptedSession([
        FakeResponse(200, make_payload(6, ["f1", "f2"])),
        FakeResponse(200, make_payload(6, ["f3", "f4"])),
        FakeResponse(200, make_payload(6, ["f5"])),
    ])

    catalogue = run_ingest(
        module, session, catalogue_path, limit=2, max_pages=5
    )

    run = catalogue["ingestion_history"][-1]
    assert run["status"] == "partial"
    assert run["complete"] is False
    assert run["completion_reason"] == "incomplete_final_page"
    assert catalogue["field_count"] == 5


def test_existing_catalogue_is_merged_without_data_loss(isolated):
    module, tmp_path, catalogue_path = isolated
    existing = {
        "catalogue_version": 1,
        "generated_at": "2026-01-01T00:00:00+00:00",
        "field_count": 1,
        "fields": [
            {
                "id": "existing_other_dataset",
                "dataset_id": "fundamental6",
                "description": "Preserve me.",
                "compatibility": [
                    {
                        "region": "CHN",
                        "universe": "TOP2000U",
                        "delay": 1,
                        "evidence": "observed_field_response",
                    }
                ],
                "evidence": "verified_api",
            }
        ],
        "ingestion_history": [
            {"dataset_id": "fundamental6", "reported_total": 1}
        ],
    }
    catalogue_path.write_text(json.dumps(existing))

    session = ScriptedSession([
        FakeResponse(200, make_payload(1, ["f1"])),
    ])
    catalogue = run_ingest(module, session, catalogue_path)

    assert catalogue["field_count"] == 2
    ids = {f["id"] for f in catalogue["fields"]}
    assert ids == {"existing_other_dataset", "f1"}
    preserved = next(
        f for f in catalogue["fields"] if f["id"] == "existing_other_dataset"
    )
    assert preserved["description"] == "Preserve me."
    assert len(catalogue["ingestion_history"]) == 2
    run = catalogue["ingestion_history"][-1]
    assert run["dataset_field_count"] == 1
    assert run["catalogue_field_count"] == 2


def test_history_does_not_confuse_run_records_with_catalogue_total(isolated):
    module, tmp_path, catalogue_path = isolated
    # Pre-seed a catalogue with an unrelated dataset field.
    catalogue_path.write_text(json.dumps({
        "catalogue_version": 1,
        "generated_at": "2026-01-01T00:00:00+00:00",
        "field_count": 1,
        "fields": [{
            "id": "preexisting",
            "dataset_id": "fundamental6",
            "compatibility": [],
            "evidence": "verified_api",
        }],
        "ingestion_history": [],
    }))

    first = ScriptedSession([
        FakeResponse(200, make_payload(2, ["f1"])),
        FakeResponse(429),
    ])
    with pytest.raises(FieldRateLimitError):
        run_ingest(module, first, catalogue_path, limit=1, max_pages=5)

    second = ScriptedSession([
        FakeResponse(200, make_payload(2, ["f2"])),
    ])
    catalogue = run_ingest(
        module, second, catalogue_path, limit=1, max_pages=5
    )

    first_run = catalogue["ingestion_history"][0]
    assert first_run["records_collected"] == 1
    assert first_run["records_new"] == 1
    assert first_run["catalogue_field_count"] == 2

    second_run = catalogue["ingestion_history"][1]
    assert second_run["records_collected"] == 2
    assert second_run["records_new"] == 1
    assert second_run["records_from_cache"] == 1
    assert second_run["records_from_api"] == 1
    assert second_run["catalogue_field_count"] == 3
    assert second_run["dataset_field_count"] == 2
    assert second_run["status"] == "completed"
