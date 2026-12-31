
import pytest

from brain_research.ingestion.datasets import (
    validate_payload,
    configuration_key,
    raw_cache_path,
    DatasetIngestionError,
)


def test_validate_verified_response():
    payload = {
        "count": 1,
        "results": [{"id": "acquisition_model"}],
    }

    assert validate_payload(payload) == payload


def test_reject_missing_count():
    with pytest.raises(DatasetIngestionError):
        validate_payload({
            "results": [],
        })


def test_reject_missing_results():
    with pytest.raises(DatasetIngestionError):
        validate_payload({
            "count": 0,
        })


def test_reject_invalid_dataset_record():
    with pytest.raises(DatasetIngestionError):
        validate_payload({
            "count": 1,
            "results": [{"name": "Missing ID"}],
        })


def test_configuration_key():
    assert configuration_key(
        "CHN", "TOP2000U", 1
    ) == "CHN_TOP2000U_D1"


def test_raw_cache_path_separates_pages():
    first = raw_cache_path(
        "CHN", "TOP2000U", 1, 0
    )

    second = raw_cache_path(
        "CHN", "TOP2000U", 1, 25
    )

    assert first != second
    assert "CHN_TOP2000U_D1" in str(first)
