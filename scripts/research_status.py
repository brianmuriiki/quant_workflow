"""Show autonomous research progress, health, queue, and qualification."""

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


def main(argv=None):
    parser = argparse.ArgumentParser(
        description="Inspect autonomous run status and qualification progress."
    )
    parser.add_argument("--config", type=Path, default=None)
    parser.add_argument("--db", type=Path, default=DB_PATH)
    parser.add_argument("--json", action="store_true", dest="as_json")
    args = parser.parse_args(argv)
    config = load_config(args.config)
    policy = policy_from_config(config)
    conn = connect(args.db)
    report = build_status_report(conn, config, policy)
    if args.as_json:
        print(json.dumps(report, indent=2, ensure_ascii=False))
        return 0
    q = report["qualifying"]
    print(
        f"Qualifying alphas: {q['qualifying_alphas_found']}/"
        f"{q['target']} (remaining {q['remaining']}) "
        f"target_reached={q['target_reached']}"
    )
    print(
        f"Criteria: Sharpe > {q['target_sharpe']} and "
        f"Fitness > {q['target_fitness']}"
    )
    print("Run state:", report["run_state"])
    health = report["health"]
    print(
        "Health: lock_held={} heartbeat_age={}s stale={} errors={}".format(
            health["lock"].get("held"),
            None if health["heartbeat_age_seconds"] is None
            else round(health["heartbeat_age_seconds"], 1),
            health["heartbeat_stale"],
            health.get("consecutive_errors", 0),
        )
    )
    if health.get("last_error"):
        print("Last error:", health["last_error"])
    counts = report["counts"]
    print(
        "Ledger: experiments={} jobs={} results={} by_status={}".format(
            counts["experiments"],
            counts["simulation_jobs"],
            counts["simulation_results"],
            counts["jobs_by_status"],
        )
    )
    print(
        "Queue paused={} reason={}".format(
            report["queue"]["paused"], report["queue"]["pause_reason"]
        )
    )
    print(
        "Usage: submissions_today={} active={} daily_cap={}".format(
            report["usage"]["submissions_today"],
            report["usage"]["active_jobs"],
            report["usage"]["max_submissions_per_day"],
        )
    )
    print(
        "Verified regions:",
        ", ".join(report["regions"]["verified_regions"]),
    )
    if q["alphas"]:
        print("Qualifying alpha records:")
        for alpha in q["alphas"]:
            print(
                f"  sim={alpha.get('simulation_id')} "
                f"alpha={alpha.get('alpha_id')} "
                f"sharpe={alpha.get('sharpe')} "
                f"fitness={alpha.get('fitness')} "
                f"{alpha.get('region')}/{alpha.get('universe')}"
            )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
