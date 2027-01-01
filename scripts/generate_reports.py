"""CLI for generating local research reports."""

import argparse
from pathlib import Path

from brain_research.reporting.reports import (
    generate_all_reports,
    read_json_if_exists,
)

ROOT = Path(__file__).resolve().parents[1]


def main():
    parser = argparse.ArgumentParser(
        description=(
            "Generate reproducible research reports from local catalogue, "
            "scout, hypothesis and ledger artefacts."
        )
    )
    parser.add_argument(
        "--reports-dir", type=Path, default=ROOT / "reports"
    )
    parser.add_argument(
        "--datasets",
        type=Path,
        default=ROOT / "knowledge/fields/dataset_catalogue.json",
    )
    parser.add_argument(
        "--fields",
        type=Path,
        default=ROOT / "knowledge/fields/field_catalogue.json",
    )
    parser.add_argument(
        "--priority",
        type=Path,
        default=(
            ROOT
            / "knowledge/research_catalogue/dataset_priority.json"
        ),
    )
    parser.add_argument(
        "--scout",
        type=Path,
        default=(
            ROOT
            / "knowledge/research_catalogue/field_scout_results.json"
        ),
    )
    parser.add_argument(
        "--hypotheses",
        type=Path,
        default=ROOT / "knowledge/hypotheses/hypotheses.json",
    )
    parser.add_argument(
        "--db",
        type=Path,
        default=ROOT / "experiments/brain_research.db",
    )
    parser.add_argument(
        "--regional",
        type=Path,
        default=ROOT / "knowledge/platform/regional_intelligence.json",
    )
    parser.add_argument(
        "--sync-status",
        type=Path,
        default=ROOT / "knowledge/platform/sync_status.json",
    )
    args = parser.parse_args()

    dataset_catalogue = read_json_if_exists(args.datasets)
    field_catalogue = read_json_if_exists(args.fields)

    if dataset_catalogue is None or field_catalogue is None:
        raise SystemExit(
            "Dataset and field catalogues are required to build reports."
        )

    written = generate_all_reports(
        dataset_catalogue,
        field_catalogue,
        args.reports_dir,
        priority_report=read_json_if_exists(args.priority),
        scout_results=read_json_if_exists(args.scout),
        hypotheses_report=read_json_if_exists(args.hypotheses),
        db_path=args.db,
        regional_report=read_json_if_exists(args.regional),
        sync_status=read_json_if_exists(args.sync_status),
    )

    print(f"Reports written: {len(written)}")

    for path in written:
        print(f"- {path}")


if __name__ == "__main__":
    main()
