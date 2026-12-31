"""Generate a local simulation status and evidence-based feedback report.

This command performs no network calls.
"""

from __future__ import annotations

import argparse
import json
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from brain_research.config import load_config
from brain_research.ledger import connect, utc_now
from brain_research.simulation.feedback import generate_research_feedback
from brain_research.simulation.policy import (
    policy_from_config,
    policy_status,
    research_filters_from_config,
)
from brain_research.simulation.queue import (
    is_queue_paused,
    list_jobs,
    queue_pause_reason,
)

DB_PATH = ROOT / "experiments/brain_research.db"


def build_report(conn, config):
    policy = policy_from_config(config)
    filters = research_filters_from_config(config)
    jobs = list_jobs(conn)
    status_counts = Counter(job["status"] for job in jobs)
    feedback = generate_research_feedback(conn, filters)

    return {
        "generated_at": utc_now(),
        "policy": policy_status(policy),
        "research_filters": filters.to_dict(),
        "queue": {
            "paused": is_queue_paused(conn),
            "pause_reason": queue_pause_reason(conn),
            "total_jobs": len(jobs),
            "status_counts": dict(sorted(status_counts.items())),
            "jobs": [
                {
                    "job_id": job["id"],
                    "experiment_id": job["experiment_id"],
                    "status": job["status"],
                    "candidate_fingerprint": job["candidate_fingerprint"],
                    "simulation_id": job.get("simulation_id"),
                    "error_code": job.get("error_code"),
                    "error_message": job.get("error_message"),
                }
                for job in jobs
            ],
        },
        "feedback": feedback,
    }


def render_markdown(report):
    lines = [
        "# Simulation Report",
        "",
        f"Generated at: {report['generated_at']}",
        "",
        "## Policy",
        "",
        "| Setting | Value |",
        "|---|---|",
    ]
    for key, value in report["policy"].items():
        lines.append(f"| {key} | {value} |")

    lines.extend([
        "",
        "## Queue",
        "",
        f"- Paused: {report['queue']['paused']}",
        f"- Total jobs: {report['queue']['total_jobs']}",
        f"- Status counts: {report['queue']['status_counts']}",
        "",
        "| Job | Experiment | Status | Simulation ID | Error |",
        "|---|---|---|---|---|",
    ])
    for job in report["queue"]["jobs"]:
        lines.append(
            f"| {job['job_id']} | {job['experiment_id']} | {job['status']} | "
            f"{job.get('simulation_id') or '-'} | "
            f"{job.get('error_message') or '-'} |"
        )

    summary = report["feedback"]["summary"]
    lines.extend([
        "",
        "## Results summary",
        "",
        f"- Total results: {summary['total_results']}",
        f"- Classification counts: {summary['classification_counts']}",
        f"- Missing metric counts: {summary['missing_metric_counts']}",
        f"- Failed target counts: {summary['failed_target_counts']}",
        f"- Error reason counts: {summary['error_reason_counts']}",
        "",
        "### Metric availability (recorded values only)",
        "",
        "| Metric | Count | Mean | Min | Max |",
        "|---|---|---|---|---|",
    ])
    for key, item in summary["metric_summary"].items():
        lines.append(
            f"| {key} | {item['count']} | {item['mean']} | "
            f"{item['min']} | {item['max']} |"
        )

    lines.extend(["", "## Results", ""])
    if not summary["results"]:
        lines.append("No simulation results recorded.")
    else:
        lines.extend([
            "| Result | Experiment | Classification | Alpha ID | Available metrics | Missing metrics |",
            "|---|---|---|---|---|---|",
        ])
        for item in summary["results"]:
            lines.append(
                f"| {item['result_id']} | {item['experiment_id']} | "
                f"{item['classification']} | {item.get('alpha_id') or '-'} | "
                f"{', '.join(item.get('available_metrics') or []) or '-'} | "
                f"{', '.join(item.get('missing_metrics') or []) or '-'} |"
            )

    lines.extend(["", "## Evidence-based feedback", ""])
    if not report["feedback"]["recommendations"]:
        lines.append("No recommendations.")
    for recommendation in report["feedback"]["recommendations"]:
        lines.append(
            f"- **{recommendation['code']}**: {recommendation['message']} "
            f"(results={recommendation.get('evidence_result_ids')}, "
            f"experiments={recommendation.get('evidence_experiment_ids')})"
        )

    lines.extend([
        "",
        "_Evidence basis: local stored simulation_results only; missing metrics are not estimated._",
        "",
    ])
    return "\n".join(lines)


def build_parser():
    parser = argparse.ArgumentParser(
        description="Local simulation queue/results report (no network calls)."
    )
    parser.add_argument("--db", type=Path, default=DB_PATH)
    parser.add_argument("--config", type=Path, default=None)
    parser.add_argument("--json", action="store_true", dest="as_json")
    parser.add_argument(
        "--output",
        type=Path,
        default=None,
        help="Optional file path to write the rendered report.",
    )
    return parser


def main(argv=None):
    args = build_parser().parse_args(argv)
    config = load_config(args.config)
    conn = connect(args.db)
    report = build_report(conn, config)

    if args.as_json:
        text = json.dumps(report, indent=2, ensure_ascii=False)
    else:
        text = render_markdown(report)

    if args.output:
        output = Path(args.output)
        output.parent.mkdir(parents=True, exist_ok=True)
        output.write_text(text + ("\n" if not text.endswith("\n") else ""),
                          encoding="utf-8")
        print(f"Wrote {output}")
    else:
        print(text)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
