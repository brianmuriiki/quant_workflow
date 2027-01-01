"""Generate a Markdown autonomous research progress report."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from brain_research.autonomous.status import build_status_report
from brain_research.config import load_config
from brain_research.ledger import connect
from brain_research.simulation.policy import policy_from_config

DB_PATH = ROOT / "experiments/brain_research.db"


def render(report):
    q = report["qualifying"]
    lines = [
        "# Autonomous Research Report",
        "",
        f"Generated: {report['generated_at']}",
        f"Run state: **{report['run_state']}**",
        "",
        "## Qualification progress",
        "",
        f"- Qualifying alphas found: **{q['qualifying_alphas_found']} / {q['target']}**",
        f"- Remaining: **{q['remaining']}**",
        f"- Criteria: actual completed success, Sharpe > {q['target_sharpe']}, "
        f"Fitness > {q['target_fitness']}, exactly 2 or 3 distinct verified fields, "
        "unique fingerprint",
        f"- Target reached: `{q['target_reached']}`",
        "",
        "### Qualifying alpha evidence",
        "",
    ]
    if q["alphas"]:
        lines.append(
            "| Simulation | Alpha | Region/Universe/D | Sharpe | Fitness |"
        )
        lines.append("|---|---|---|---|---|")
        for alpha in q["alphas"]:
            lines.append(
                f"| {alpha.get('simulation_id')} | {alpha.get('alpha_id')} | "
                f"{alpha.get('region')}/{alpha.get('universe')}/"
                f"D{alpha.get('delay')} | {alpha.get('sharpe')} | "
                f"{alpha.get('fitness')} |"
            )
    else:
        lines.append(
            "No qualifying alpha has been confirmed by actual simulation "
            "results yet. This is not a claim of success."
        )
    lines += [
        "",
        "## Ledger and queue counts",
        "",
        f"- Experiments: {report['counts']['experiments']}",
        f"- Simulation jobs: {report['counts']['simulation_jobs']}",
        f"- Simulation results: {report['counts']['simulation_results']}",
        f"- Jobs by status: `{json.dumps(report['counts']['jobs_by_status'], sort_keys=True)}`",
        f"- Queue paused: `{report['queue']['paused']}`",
        f"- Submissions today: {report['usage']['submissions_today']} / "
        f"{report['usage']['max_submissions_per_day']}",
        f"- Active jobs: {report['usage']['active_jobs']} / "
        f"{report['usage']['max_concurrent_simulations']}",
        "",
        "## Regions",
        "",
        f"- Verified regions: {', '.join(report['regions']['verified_regions']) or 'none'}",
        f"- Statuses: `{json.dumps(report['regions']['statuses'], sort_keys=True)}`",
        "",
        "## Health",
        "",
        f"- Lock held: `{report['health']['lock'].get('held')}`",
        f"- Last heartbeat: {report['health'].get('last_heartbeat')}",
        f"- Heartbeat stale: `{report['health']['heartbeat_stale']}`",
        f"- Stop reason: {report['health'].get('stop_reason')}",
        "",
        "## Run state snapshot",
        "",
        "```json",
        json.dumps(report.get("run_status") or {}, indent=2, ensure_ascii=False),
        "```",
        "",
        "Only actual stored simulation results are used for qualification; "
        "missing metrics are never estimated or fabricated.",
        "",
    ]
    return "\n".join(lines)


def main(argv=None):
    parser = argparse.ArgumentParser(
        description="Write autonomous research report from persisted state."
    )
    parser.add_argument("--config", type=Path, default=None)
    parser.add_argument("--db", type=Path, default=DB_PATH)
    parser.add_argument(
        "--output",
        type=Path,
        default=ROOT / "reports/autonomous_report.md",
    )
    args = parser.parse_args(argv)
    config = load_config(args.config)
    policy = policy_from_config(config)
    conn = connect(args.db)
    report = build_status_report(conn, config, policy)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(render(report), encoding="utf-8")
    print("Report written:", args.output)
    print(
        "Qualifying alphas:",
        f"{report['qualifying']['qualifying_alphas_found']}/"
        f"{report['qualifying']['target']}",
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
