from pathlib import Path

from brain_research.ledger import add_experiment, connect
from brain_research.reporting.reports import (
    compatibility_report,
    dataset_inventory_report,
    experiment_summary_report,
    expression_validation_report,
    field_inventory_report,
    field_scout_report,
    generate_all_reports,
    hypothesis_report,
    missing_metadata_report,
)


def dataset_catalogue():
    return {
        "record_count": 1,
        "datasets": [{
            "id": "analyst10",
            "name": "Analyst Dataset",
            "description": "Analyst estimate revisions.",
            "category": "Analyst",
            "subcategory": "Analyst Estimates",
            "field_count": 2,
            "coverage": 0.9,
            "date_coverage": 0.9,
            "value_score": 4.0,
            "compatibility": [{
                "region": "CHN",
                "universe": "TOP2000U",
                "delay": 1,
                "evidence": "observed_response",
            }],
        }],
    }


def field_catalogue():
    return {
        "field_count": 1,
        "fields": [{
            "id": "field_a",
            "dataset_id": "analyst10",
            "name": "Field A",
            "description": "Analyst estimate revision.",
            "category": "Analyst",
            "subcategory": "Analyst Estimates",
            "type": "MATRIX",
            "coverage": 0.9,
            "date_coverage": 0.9,
            "compatibility": [{
                "region": "CHN",
                "universe": "TOP2000U",
                "delay": 1,
                "evidence": "observed_field_response",
            }],
        }],
    }


def test_individual_reports_contain_expected_sections():
    datasets = dataset_catalogue()
    fields = field_catalogue()

    inventory = dataset_inventory_report(
        datasets,
        {"datasets": [{
            "dataset_id": "analyst10",
            "priority_rank": 1,
            "total_priority_score": 0.82,
        }]},
    )
    assert "# Dataset Inventory Report" in inventory
    assert "analyst10" in inventory
    assert "not alpha performance" in inventory.lower()

    field_report = field_inventory_report(fields)
    assert "Field Inventory Report" in field_report
    assert "field_a" not in field_report  # summary tables only

    compat = compatibility_report(datasets, fields)
    assert "Compatibility Report" in compat
    assert "CHN_TOP2000U_D1" in compat
    assert "never inherited" in compat

    missing = missing_metadata_report(datasets, fields)
    assert "Missing Metadata Report" in missing
    assert "Unverified compatibility" in missing

    scout = field_scout_report({
        "profile": {"region": "CHN", "universe": "TOP2000U", "delay": 1},
        "total_fields_scanned": 1,
        "field_count": 1,
        "fields": [{
            "field_id": "field_a",
            "dataset_id": "analyst10",
            "category": "Analyst",
            "subcategory": "Analyst Estimates",
            "type": "MATRIX",
            "total_score": 0.9,
            "score_components": {"compatibility_evidence": 1.0},
        }],
    })
    assert "Field Scout Report" in scout
    assert "NOT alpha return predictions" in scout

    hypotheses = hypothesis_report({
        "hypothesis_count": 1,
        "family_status": [{
            "family_code": "A",
            "label": "Analyst estimate revisions",
            "status": "generated",
            "reason": None,
            "hypothesis_ids": ["H-A-1"],
        }],
        "hypotheses": [{
            "hypothesis_id": "H-A-1",
            "research_family": "Analyst estimate revisions",
            "required_fields": ["field_a"],
            "required_operators": ["ts_zscore"],
            "research_priority": {"label": "high"},
            "candidate_expression": "ts_zscore(field_a, 20)",
            "alpha_validation_status": "not_simulated",
        }],
    })
    assert "Research Hypothesis Report" in hypotheses
    assert "not validated alphas" in hypotheses.lower()
    assert "H-A-1" in hypotheses

    validation = expression_validation_report([
        {
            "experiment_id": 1,
            "hypothesis_id": "H-A-1",
            "expression": "ts_zscore(field_a, 20)",
            "validation_status": "valid",
            "validation_errors": [],
        },
        {
            "experiment_id": 2,
            "hypothesis_id": "H-X",
            "expression": "unknown(field_a)",
            "validation_status": "invalid",
            "validation_errors": [{"message": "unknown operator"}],
        },
    ])
    assert "Valid: 1" in validation
    assert "Invalid/Rejected: 1" in validation
    assert "unknown operator" in validation

    summary = experiment_summary_report([{
        "id": 1,
        "hypothesis_id": "H-A-1",
        "status": "validated",
        "simulation_status": "not_submitted",
        "region": "CHN",
        "universe": "TOP2000U",
        "delay": 1,
        "fingerprint": "abcdef1234567890",
        "expression": "rank(field_a)",
    }])
    assert "Experiment Summary Report" in summary
    assert "Simulation submission remains disabled" in summary
    assert "not_submitted" in summary


def test_generate_all_reports_writes_files_with_ledger(tmp_path):
    db_path = tmp_path / "ledger.db"
    conn = connect(db_path)
    add_experiment(
        conn,
        "fp-1",
        "rank(field_a)",
        "H",
        "CHN",
        {"region": "CHN"},
        status="validated",
        hypothesis_id="H-A-1",
    )

    reports_dir = tmp_path / "reports"
    written = generate_all_reports(
        dataset_catalogue(),
        field_catalogue(),
        reports_dir,
        priority_report={"datasets": []},
        scout_results={
            "profile": {"region": "CHN", "universe": "TOP2000U", "delay": 1},
            "total_fields_scanned": 1,
            "field_count": 0,
            "fields": [],
        },
        hypotheses_report={
            "hypothesis_count": 0,
            "family_status": [],
            "hypotheses": [],
        },
        db_path=db_path,
    )

    assert len(written) == 8
    assert all(Path(path).exists() for path in written)
    assert not list(reports_dir.glob("*.tmp"))
    summary = (reports_dir / "experiment_summary_report.md").read_text()
    assert "Rank" not in summary  # no fabricated rankings
    assert "rank(field_a)" in summary
