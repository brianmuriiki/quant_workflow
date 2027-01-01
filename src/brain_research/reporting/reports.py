"""Readable, reproducible research reports from local artefacts."""

from __future__ import annotations

import json
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

from brain_research.research_catalogue.catalogue import inspect_quality
from brain_research.research_catalogue.catalogue import (
    compatibility_evidence_report,
)
from brain_research.ledger import connect, list_experiments


def _now():
    return datetime.now(timezone.utc).isoformat()


def _table(headers, rows):
    lines = [
        "| " + " | ".join(str(header) for header in headers) + " |",
        "| " + " | ".join("---" for _ in headers) + " |",
    ]

    for row in rows:
        lines.append(
            "| "
            + " | ".join(
                str(value).replace("\n", " ").replace("|", "\\|")
                if value is not None
                else ""
                for value in row
            )
            + " |"
        )

    return "\n".join(lines)


def _write(path, content):
    destination = Path(path)
    destination.parent.mkdir(parents=True, exist_ok=True)
    temporary = destination.with_suffix(destination.suffix + ".tmp")
    temporary.write_text(content, encoding="utf-8")
    temporary.replace(destination)
    return destination


def _header(title):
    return (
        f"# {title}\n\n"
        f"Generated: {_now()}\n\n"
    )


def dataset_inventory_report(
    dataset_catalogue,
    priority_report=None,
):
    datasets = dataset_catalogue.get("datasets", [])
    categories = Counter(
        dataset.get("category") or "Unknown" for dataset in datasets
    )
    lines = [_header("Dataset Inventory Report")]
    lines.append(f"- Datasets catalogued: {len(datasets)}")
    lines.append(
        f"- Source catalogue record_count: "
        f"{dataset_catalogue.get('record_count')}"
    )
    lines.append("")
    lines.append("## Categories")
    lines.append("")
    lines.append(_table(
        ["Category", "Datasets"],
        sorted(categories.items(), key=lambda item: (-item[1], item[0])),
    ))
    lines.append("")

    priority_by_id = {}

    if priority_report:
        priority_by_id = {
            item.get("dataset_id"): item
            for item in priority_report.get("datasets", [])
        }

    lines.append("## Datasets")
    lines.append("")
    rows = []

    for dataset in sorted(
        datasets, key=lambda item: str(item.get("id"))
    ):
        priority = priority_by_id.get(dataset.get("id"), {})
        rows.append([
            dataset.get("id"),
            dataset.get("name"),
            dataset.get("category"),
            dataset.get("subcategory"),
            dataset.get("field_count"),
            dataset.get("coverage"),
            dataset.get("date_coverage"),
            dataset.get("value_score"),
            priority.get("priority_rank", ""),
            priority.get("total_priority_score", ""),
        ])

    lines.append(_table(
        [
            "ID",
            "Name",
            "Category",
            "Subcategory",
            "Declared fields",
            "Coverage",
            "Date coverage",
            "Platform valueScore (metadata only)",
            "Research priority rank",
            "Research priority score",
        ],
        rows,
    ))
    lines.append("")
    lines.append(
        "Note: platform valueScore and research priority scores are "
        "metadata/prioritization signals, not alpha performance."
    )
    lines.append("")
    return "\n".join(lines)


def field_inventory_report(field_catalogue):
    fields = field_catalogue.get("fields", [])
    lines = [_header("Field Inventory Report")]
    lines.append(f"- Catalogue field_count: {field_catalogue.get('field_count')}")
    lines.append(f"- Actual field records: {len(fields)}")
    lines.append(
        f"- Unique field IDs: {len({field.get('id') for field in fields})}"
    )
    lines.append("")
    lines.append("## By dataset")
    lines.append("")
    dataset_counts = Counter(
        field.get("dataset_id") or "Unknown" for field in fields
    )
    lines.append(_table(
        ["Dataset", "Fields"],
        sorted(dataset_counts.items(), key=lambda item: (-item[1], item[0])),
    ))
    lines.append("")
    lines.append("## By category")
    lines.append("")
    category_counts = Counter(
        field.get("category") or "Unknown" for field in fields
    )
    lines.append(_table(
        ["Category", "Fields"],
        sorted(category_counts.items(), key=lambda item: (-item[1], item[0])),
    ))
    lines.append("")
    lines.append("## By type")
    lines.append("")
    type_counts = Counter(
        field.get("type") or "Unknown" for field in fields
    )
    lines.append(_table(
        ["Type", "Fields"],
        sorted(type_counts.items(), key=lambda item: (-item[1], item[0])),
    ))
    lines.append("")
    lines.append("## Metadata completeness")
    lines.append("")
    keys = (
        "description",
        "category",
        "subcategory",
        "type",
        "coverage",
        "date_coverage",
    )
    lines.append(_table(
        ["Metadata key", "Missing count"],
        [
            (
                key,
                sum(
                    1 for field in fields
                    if field.get(key) in (None, "")
                ),
            )
            for key in keys
        ],
    ))
    lines.append("")
    return "\n".join(lines)


def compatibility_report(dataset_catalogue, field_catalogue):
    unified = {
        "datasets": dataset_catalogue,
        "fields": field_catalogue,
    }
    report = compatibility_evidence_report(unified)
    lines = [_header("Compatibility Report")]
    lines.append(
        "Dataset compatibility and field compatibility are separate "
        "evidence sources. Dataset compatibility is never inherited by "
        "fields."
    )
    lines.append("")
    lines.append("## Observed configurations")
    lines.append("")
    rows = []

    for key, counts in sorted(
        report["configuration_summary"].items()
    ):
        rows.append([key, counts["datasets"], counts["fields"]])

    lines.append(_table(
        ["Configuration", "Dataset observations", "Field observations"],
        rows,
    ))
    lines.append("")
    lines.append(
        f"- Unverified observations: "
        f"{len(report['unverified_observations'])}"
    )
    lines.append("")
    return "\n".join(lines)


def missing_metadata_report(dataset_catalogue, field_catalogue):
    unified = {
        "datasets": dataset_catalogue,
        "fields": field_catalogue,
    }
    quality = inspect_quality(unified)
    lines = [_header("Missing Metadata Report")]
    counts = quality["counts"]
    lines.append("## Summary")
    lines.append("")
    lines.append(_table(
        ["Check", "Count"],
        [[key, value] for key, value in sorted(counts.items())],
    ))
    lines.append("")
    lines.append("## Incomplete dataset metadata")
    lines.append("")
    lines.append(_table(
        ["Dataset", "Missing keys"],
        [
            [
                item.get("dataset_id"),
                ", ".join(item.get("missing", [])),
            ]
            for item in quality["missing_dataset_metadata"]
        ],
    ) if quality["missing_dataset_metadata"] else "_None._")
    lines.append("")
    lines.append("## Incomplete field metadata")
    lines.append("")
    lines.append(_table(
        ["Field", "Missing keys"],
        [
            [
                item.get("field_id"),
                ", ".join(item.get("missing", [])),
            ]
            for item in quality["missing_field_metadata"][:200]
        ],
    ) if quality["missing_field_metadata"] else "_None._")
    if len(quality["missing_field_metadata"]) > 200:
        lines.append("")
        lines.append(
            f"_Showing first 200 of "
            f"{len(quality['missing_field_metadata'])}._"
        )
    lines.append("")
    lines.append("## Metadata conflicts")
    lines.append("")
    lines.append(
        f"- Dataset conflicts: {len(quality['dataset_metadata_conflicts'])}"
    )
    lines.append(
        f"- Field conflicts: {len(quality['field_metadata_conflicts'])}"
    )
    lines.append(f"- Orphan fields: {len(quality['orphan_fields'])}")
    lines.append(
        f"- Duplicate field IDs: {len(quality['duplicate_fields'])}"
    )
    lines.append(
        f"- Unverified compatibility observations: "
        f"{len(quality['unverified_compatibility'])}"
    )
    lines.append(
        f"- Incomplete configuration observations: "
        f"{len(quality['incomplete_configurations'])}"
    )
    lines.append("")
    return "\n".join(lines)


def field_scout_report(scout_results):
    lines = [_header("Field Scout Report")]
    lines.append(
        "Scores rank metadata quality, research relevance, coverage and "
        "compatibility evidence. They are NOT alpha return predictions."
    )
    lines.append("")
    profile = scout_results.get("profile", {})
    lines.append(
        f"- Profile: {profile.get('region')} {profile.get('universe')} "
        f"D{profile.get('delay')}"
    )
    lines.append(
        f"- Fields scanned: {scout_results.get('total_fields_scanned')}"
    )
    lines.append(
        f"- Fields returned: {scout_results.get('field_count')}"
    )
    lines.append("")
    lines.append("## Top fields")
    lines.append("")
    rows = []

    for item in scout_results.get("fields", [])[:50]:
        rows.append([
            item.get("field_id"),
            item.get("dataset_id"),
            item.get("category"),
            item.get("subcategory"),
            item.get("type"),
            item.get("total_score"),
            item.get("score_components", {}).get(
                "compatibility_evidence"
            ),
        ])

    lines.append(_table(
        [
            "Field",
            "Dataset",
            "Category",
            "Subcategory",
            "Type",
            "Priority score",
            "Compatibility score",
        ],
        rows,
    ))
    lines.append("")
    return "\n".join(lines)


def hypothesis_report(hypotheses_report):
    lines = [_header("Research Hypothesis Report")]
    lines.append(
        "Hypotheses are metadata-grounded research candidates, not "
        "validated alphas. Profitability is unproven without authorized "
        "simulation evidence."
    )
    lines.append("")
    lines.append(
        f"- Hypotheses generated: "
        f"{hypotheses_report.get('hypothesis_count')}"
    )
    lines.append("")
    lines.append("## Family status")
    lines.append("")
    lines.append(_table(
        ["Code", "Family", "Status", "Reason", "Hypotheses"],
        [
            [
                item.get("family_code"),
                item.get("label"),
                item.get("status"),
                item.get("reason") or "",
                ", ".join(item.get("hypothesis_ids", [])),
            ]
            for item in hypotheses_report.get("family_status", [])
        ],
    ))
    lines.append("")
    lines.append("## Hypotheses")
    lines.append("")
    rows = []

    for item in hypotheses_report.get("hypotheses", []):
        rows.append([
            item.get("hypothesis_id"),
            item.get("research_family"),
            ", ".join(item.get("required_fields", [])),
            ", ".join(item.get("required_operators", [])),
            item.get("research_priority", {}).get("label"),
            item.get("candidate_expression"),
            item.get("alpha_validation_status"),
        ])

    lines.append(_table(
        [
            "ID",
            "Family",
            "Fields",
            "Operators",
            "Research priority",
            "Candidate expression",
            "Alpha validation status",
        ],
        rows,
    ))
    lines.append("")
    return "\n".join(lines)


def expression_validation_report(validation_results):
    lines = [_header("Expression Validation Report")]
    lines.append(
        f"- Expressions reviewed: {len(validation_results)}"
    )
    valid = [
        item for item in validation_results
        if item.get("validation_status") == "valid"
        or item.get("valid") is True
    ]
    invalid = [
        item for item in validation_results
        if item not in valid
    ]
    lines.append(f"- Valid: {len(valid)}")
    lines.append(f"- Invalid/Rejected: {len(invalid)}")
    lines.append("")
    lines.append("## Results")
    lines.append("")
    rows = []

    for item in validation_results:
        errors = item.get("validation_errors") or item.get("errors") or []
        rows.append([
            item.get("experiment_id", ""),
            item.get("hypothesis_id", ""),
            item.get("expression"),
            item.get("validation_status")
            or ("valid" if item.get("valid") else "invalid"),
            "; ".join(
                error.get("message", str(error))
                if isinstance(error, dict)
                else str(error)
                for error in errors
            )
            or item.get("rejection_reason")
            or "",
        ])

    lines.append(_table(
        [
            "Experiment",
            "Hypothesis",
            "Expression",
            "Validation",
            "Errors",
        ],
        rows,
    ))
    lines.append("")
    return "\n".join(lines)


def experiment_summary_report(experiments):
    lines = [_header("Experiment Summary Report")]
    lines.append(f"- Experiments recorded: {len(experiments)}")
    lines.append(
        "- Simulation submission remains disabled; no simulation results "
        "are invented."
    )
    lines.append("")
    status_counts = Counter(
        item.get("status") or "unknown" for item in experiments
    )
    simulation_counts = Counter(
        item.get("simulation_status") or "unknown"
        for item in experiments
    )
    lines.append("## Status counts")
    lines.append("")
    lines.append(_table(
        ["Status", "Experiments"],
        sorted(status_counts.items()),
    ))
    lines.append("")
    lines.append("## Simulation status counts")
    lines.append("")
    lines.append(_table(
        ["Simulation status", "Experiments"],
        sorted(simulation_counts.items()),
    ))
    lines.append("")
    lines.append("## Experiments")
    lines.append("")
    lines.append(_table(
        [
            "ID",
            "Hypothesis",
            "Status",
            "Simulation status",
            "Region",
            "Universe",
            "Delay",
            "Fingerprint",
            "Expression",
        ],
        [
            [
                item.get("id"),
                item.get("hypothesis_id"),
                item.get("status"),
                item.get("simulation_status"),
                item.get("region"),
                item.get("universe"),
                item.get("delay"),
                (item.get("fingerprint") or "")[:16],
                item.get("expression"),
            ]
            for item in experiments
        ],
    ))
    lines.append("")
    return "\n".join(lines)


def regional_intelligence_report(regional_report):
    lines = [_header("Regional Intelligence Report")]
    lines.append(
        "Evidence states distinguish verified API/metadata observations "
        "from metadata-only, unchecked, unsupported and temporarily "
        "unavailable regions. Absence of evidence is not proof of "
        "unsupported status."
    )
    lines.append("")
    summary = regional_report.get("summary") or {}
    lines.append(
        f"- Requested regions: {summary.get('requested_count')} "
        f"({', '.join(regional_report.get('requested_regions', []))})"
    )
    lines.append(
        "- Normalization: uppercase canonical region codes; "
        "`Twn` -> `TWN`"
    )
    lines.append(
        f"- Verified regions: "
        f"{', '.join(regional_report.get('verified_regions', [])) or 'none'}"
    )
    lines.append(
        f"- Status summary: "
        + ", ".join(
            f"{key}={value}" for key, value in sorted(summary.items())
            if key not in ("observed_total",)
        )
    )
    lines.append("")
    lines.append("## Regions")
    lines.append("")
    rows = []
    for region in regional_report.get("requested_regions", []):
        item = (regional_report.get("regions") or {}).get(region, {})
        items = []
        for universe, details in sorted(
            (item.get("universes") or {}).items()
        ):
            items.append(
                f"{universe} D{','.join(str(d) for d in details.get('delays', []))} "
                f"(ds={details.get('dataset_count')}, "
                f"fields={details.get('field_count')})"
            )
        rows.append([
            region,
            item.get("status"),
            item.get("evidence_level"),
            "; ".join(items) or "-",
            ", ".join(item.get("sources") or []) or "-",
        ])
    lines.append(_table(
        ["Region", "Status", "Evidence level", "Universes", "Sources"],
        rows,
    ))
    lines.append("")
    lines.append("## Limitations")
    lines.append("")
    for limitation in regional_report.get("limitations", []):
        lines.append(f"- {limitation}")
    lines.append("")
    notes = []
    for region in regional_report.get("requested_regions", []):
        item = (regional_report.get("regions") or {}).get(region, {})
        for note in item.get("notes") or []:
            notes.append(f"- {region}: {note}")
    if notes:
        lines.append("## Region notes")
        lines.append("")
        lines.extend(notes)
        lines.append("")
    return "\n".join(lines)


def sync_status_report(sync_status, regional_report=None):
    lines = [_header("Platform Sync Status Report")]
    lines.append(f"- Last sync: {sync_status.get('last_sync')}")
    lines.append(f"- Mode: {sync_status.get('mode')}")
    lines.append(
        f"- Network requests: {sync_status.get('network_requests')}"
    )
    lines.append(
        f"- Verified regions: "
        f"{', '.join(sync_status.get('verified_regions', [])) or 'none'}"
    )
    lines.append("")
    lines.append("## Region sync status")
    lines.append("")
    lines.append(_table(
        ["Region", "Status"],
        sorted((sync_status.get("region_statuses") or {}).items()),
    ))
    lines.append("")
    catalogues = sync_status.get("catalogues") or {}
    lines.append("## Catalogue counts")
    lines.append("")
    lines.append(_table(
        ["Catalogue", "Count"],
        sorted(catalogues.items()),
    ))
    lines.append("")
    lines.append(
        "Synchronization never submits simulations. Statuses reflect only "
        "recorded local/API evidence."
    )
    lines.append("")
    return "\n".join(lines)


def field_rule_report(experiments):
    lines = [_header("Field Rule Compliance Report")]
    lines.append(
        "Phase 2 rule: expressions must use exactly 2 or 3 distinct data "
        "fields; duplicate references count once. Historical experiments "
        "created before the rule are reported truthfully as non-compliant "
        "rather than silently rewritten."
    )
    lines.append("")
    counts = Counter()
    compliant = 0
    for experiment in experiments:
        fields = experiment.get("field_ids") or []
        distinct = {str(item) for item in fields if item}
        rule_compliant = 2 <= len(distinct) <= 3
        if rule_compliant:
            compliant += 1
        counts[len(distinct)] += 1
    lines.append(f"- Experiments inspected: {len(experiments)}")
    lines.append(f"- Compliant with 2/3 distinct-field rule: {compliant}")
    lines.append(f"- Non-compliant: {len(experiments) - compliant}")
    lines.append("")
    lines.append(_table(
        ["Distinct fields", "Experiments"],
        sorted(counts.items()),
    ))
    lines.append("")
    return "\n".join(lines)


def concurrency_report(policy, concurrency_data):
    lines = [_header("Simulation Concurrency Report")]
    lines.append(
        f"- Configured global max concurrent simulations: "
        f"{policy.max_concurrent_simulations}"
    )
    lines.append(
        f"- Configured max submissions per run: "
        f"{policy.max_submissions_per_run}"
    )
    lines.append(
        f"- Configured max submissions per batch: "
        f"{policy.max_submissions_per_batch}"
    )
    lines.append(
        f"- Configured max submissions per day: "
        f"{policy.max_submissions_per_day}"
    )
    lines.append(
        f"- Active jobs observed: {concurrency_data.get('active_job_count')}"
    )
    lines.append(
        f"- Remaining capacity: {concurrency_data.get('remaining_capacity')}"
    )
    lines.append(f"- Limit reached: {concurrency_data.get('limit_reached')}")
    lines.append("")
    lines.append(f"Enforcement: {concurrency_data.get('enforcement')}")
    lines.append("")
    return "\n".join(lines)


def read_json_if_exists(path):
    path = Path(path)

    if not path.exists():
        return None

    with path.open(encoding="utf-8") as file:
        return json.load(file)


def generate_all_reports(
    dataset_catalogue,
    field_catalogue,
    reports_dir,
    priority_report=None,
    scout_results=None,
    hypotheses_report=None,
    db_path=None,
    regional_report=None,
    sync_status=None,
):
    """Write all available reports atomically and return their paths."""
    reports_dir = Path(reports_dir)
    written = []

    written.append(_write(
        reports_dir / "dataset_inventory_report.md",
        dataset_inventory_report(dataset_catalogue, priority_report),
    ))
    written.append(_write(
        reports_dir / "field_inventory_report.md",
        field_inventory_report(field_catalogue),
    ))
    written.append(_write(
        reports_dir / "compatibility_report.md",
        compatibility_report(dataset_catalogue, field_catalogue),
    ))
    written.append(_write(
        reports_dir / "missing_metadata_report.md",
        missing_metadata_report(dataset_catalogue, field_catalogue),
    ))

    if scout_results is not None:
        written.append(_write(
            reports_dir / "field_scout_report.md",
            field_scout_report(scout_results),
        ))

    if hypotheses_report is not None:
        written.append(_write(
            reports_dir / "hypothesis_report.md",
            hypothesis_report(hypotheses_report),
        ))

    experiments = []

    if db_path and Path(db_path).exists():
        conn = connect(db_path)
        experiments = list_experiments(conn)

    written.append(_write(
        reports_dir / "expression_validation_report.md",
        expression_validation_report(experiments),
    ))
    written.append(_write(
        reports_dir / "experiment_summary_report.md",
        experiment_summary_report(experiments),
    ))
    written.append(_write(
        reports_dir / "field_rule_report.md",
        field_rule_report(experiments),
    ))

    if regional_report is not None:
        written.append(_write(
            reports_dir / "regional_intelligence_report.md",
            regional_intelligence_report(regional_report),
        ))

    if sync_status is not None:
        written.append(_write(
            reports_dir / "sync_status_report.md",
            sync_status_report(sync_status, regional_report=regional_report),
        ))

    return written
