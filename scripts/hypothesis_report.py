"""Generate all 7 hypothesis-optimization reports and dashboard summary.

Reads strictly from local SQLite state (zero network calls).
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
from brain_research.hypothesis_optimization.hypothesis_manager import HypothesisManager
from brain_research.hypothesis_optimization.hypothesis_registry import HypothesisRegistry
from brain_research.ledger import connect, utc_now
from brain_research.simulation.policy import policy_from_config
from brain_research.simulation.queue import concurrency_evidence

DB_PATH = ROOT / "experiments/brain_research.db"
REPORTS_DIR = ROOT / "reports"


def _changed_settings(repair):
    """Describe how a repair's settings differ from its parent's."""
    before, after = repair["parent_settings"], repair["repaired_settings"]
    if before is None or after is None:
        return "not recorded"
    return ", ".join(
        f"{key} {before.get(key)} → {after.get(key)}"
        for key in sorted(before.keys() | after.keys())
        if before.get(key) != after.get(key)
    ) or "-"


def generate_all_reports(conn, config, output_dir: Path = REPORTS_DIR) -> dict:
    policy = policy_from_config(config)
    registry = HypothesisRegistry(conn)
    manager = HypothesisManager(
        registry,
        target_qualifying_alphas=int(policy.max_qualifying_alphas),
    )
    dash = manager.dashboard()
    conc = concurrency_evidence(conn, policy)
    hyps = registry.list_hypotheses()
    exps = registry.list_experiments()
    fails = registry.list_failures()
    repairs = registry.list_repairs()
    xr_rows = registry.list_cross_region()
    raa_rows = registry.list_raa()
    now = utc_now()
    output_dir.mkdir(parents=True, exist_ok=True)

    # 1. Hypothesis Optimization Report
    lines = [
        "# Hypothesis Optimization Report",
        "",
        f"Generated: {now}",
        f"- Active hypotheses: {dash['active_hypotheses']} / {dash['total_hypotheses']}",
        f"- Optimizing: {dash['optimizing_count']} | Promising: {dash['promising_count']} | Awaiting repair: {dash['awaiting_repair_count']}",
        f"- Active simulations: {conc['active_job_count']} / {conc['configured_max_concurrent_simulations']}",
        f"- Qualifying submission-ready alphas: **{dash['qualifying_alphas_found']} / {dash['target_qualifying_alphas']}**",
        f"- Complexity limits: distinct fields `[2, 3]`, max BRAIN operators `{policy.max_operators}`",
        "",
    ]
    if not hyps:
        lines.append("No hypotheses registered in hypothesis_registry yet.")
    for h in hyps:
        hexps = registry.list_experiments(h["hypothesis_id"])
        hfails = registry.list_failures(h["hypothesis_id"])
        hreps = registry.list_repairs(h["hypothesis_id"])
        hxr = registry.list_cross_region(h["hypothesis_id"])
        lines += [
            f"## {h['hypothesis_id']} — {h['title']}",
            f"- Status: `{h['status']}` | Readiness: `{h['submission_eligibility']}` | RAA: `{h['raa_status']}`",
            f"- Region/Universe/Delay: `{h['region']}/{h['universe']}/D{h['delay']}` | Fields ({h['field_count']}): `{h['required_fields']}` | Pattern: `{h.get('field_mix_pattern')}`",
            f"- Rationale: {h['economic_rationale']}",
            f"- Variations tried: {len(hexps)} | Failures: {len(hfails)} | Repairs: {len(hreps)} | Cross-region rows: {len(hxr)}",
            f"- Best expression: `{h.get('best_expression') or '-'}` (Sharpe={h.get('best_sharpe')}, Fitness={h.get('best_fitness')})",
            "",
        ]
    (output_dir / "hypothesis_optimization_report.md").write_text("\n".join(lines) + "\n", encoding="utf-8")

    # 2. Expression Diversity Report
    op_counts = Counter(e["operator_count"] for e in exps)
    field_counts = Counter(e["distinct_field_count"] for e in exps)
    unique_fps = len({e["expression_fingerprint"] for e in exps})
    unique_ast = len({e["canonical_ast_fingerprint"] for e in exps})
    valid_cnt = sum(1 for e in exps if e["validation_result"] == "valid")
    div_lines = [
        "# Expression Diversity Report",
        "",
        f"Generated: {now}",
        f"- Total candidate records: {len(exps)} (valid: {valid_cnt}, rejected: {len(exps) - valid_cnt})",
        f"- Unique exact fingerprints: {unique_fps}",
        f"- Unique canonical AST fingerprints: {unique_ast}",
        f"- Operator count distribution (max {policy.max_operators}): `{dict(sorted(op_counts.items()))}`",
        f"- Distinct field count distribution (rule [2, 3]): `{dict(sorted(field_counts.items()))}`",
        "",
    ]
    (output_dir / "expression_diversity_report.md").write_text("\n".join(div_lines) + "\n", encoding="utf-8")

    # 3. Error Diagnosis Report
    fail_by_cat = Counter(f["category"] for f in fails)
    fail_by_sub = Counter(f["subcategory"] for f in fails)
    err_lines = [
        "# Error Diagnosis Report",
        "",
        f"Generated: {now}",
        f"- Total recorded failures: {len(fails)}",
        f"- By category: `{dict(sorted(fail_by_cat.items()))}`",
        f"- By subcategory: `{dict(sorted(fail_by_sub.items()))}`",
        "",
    ]
    for f in fails[-50:]:
        err_lines.append(
            f"- [{f['category']}/{f['subcategory']}] repairable={f['repairable']} hyp={f['hypothesis_id']}: {f['original_message']}"
        )
    (output_dir / "error_diagnosis_report.md").write_text("\n".join(err_lines) + "\n", encoding="utf-8")

    # 4. Automatic Repair Report
    improved_cnt = sum(1 for r in repairs if r.get("improved") is True)
    rep_lines = [
        "# Automatic Repair Report",
        "",
        f"Generated: {now}",
        f"- Total repair attempts: {len(repairs)} | Confirmed improvements: {improved_cnt}",
        "",
        "| Hypothesis | Strategy | Changed settings | Failure | Ops | Fields | Valid | Parent Sh/Fit | Repaired Sh/Fit | Improved |",
        "|---|---|---|---|---:|---:|---|---|---|---|",
    ]
    for r in repairs:
        rep_lines.append(
            f"| {r['hypothesis_id']} | {r['repair_strategy']} | {_changed_settings(r)} | {r['failure_subcategory']} | "
            f"{r['operator_count']} | {r['distinct_field_count']} | {r['validation_result']} | "
            f"{r.get('parent_sharpe')}/{r.get('parent_fitness')} | "
            f"{r.get('repaired_sharpe')}/{r.get('repaired_fitness')} | {r.get('improved')} |"
        )
    (output_dir / "automatic_repair_report.md").write_text("\n".join(rep_lines) + "\n", encoding="utf-8")

    # 5. Cross-Region Comparison Report
    xr_lines = [
        "# Cross-Region Comparison Report",
        "",
        f"Generated: {now}",
        f"- Total cross-region entries: {len(xr_rows)}",
        "",
        "| Hypothesis | Region | Universe | Delay | Status | Sharpe | Fitness | Failed Checks |",
        "|---|---|---|---:|---|---:|---:|---|",
    ]
    for row in xr_rows:
        xr_lines.append(
            f"| {row['hypothesis_id']} | {row['region']} | {row.get('universe')} | "
            f"{row.get('delay')} | {row['status']} | {row.get('sharpe')} | "
            f"{row.get('fitness')} | {', '.join(row.get('failed_checks') or []) or '-'} |"
        )
    (output_dir / "cross_region_comparison_report.md").write_text("\n".join(xr_lines) + "\n", encoding="utf-8")

    # 6. Region-Agnostic Report
    raa_lines = [
        "# Region-Agnostic Alpha (RAA) Report",
        "",
        f"Generated: {now}",
        f"- Total evaluated hypotheses: {len(raa_rows)}",
        "",
        "| Hypothesis | Status | Eligible | Supported Regions | Limitation |",
        "|---|---|---|---|---|",
    ]
    for row in raa_rows:
        raa_lines.append(
            f"| {row['hypothesis_id']} | {row['status']} | {row['eligible']} | "
            f"{', '.join(row.get('supported_regions') or []) or '-'} | "
            f"{row.get('limitation_reason') or '-'} |"
        )
    (output_dir / "region_agnostic_report.md").write_text("\n".join(raa_lines) + "\n", encoding="utf-8")

    # 7. Submission-Readiness Report
    ready_counts = Counter(h["submission_eligibility"] for h in hyps)
    sr_lines = [
        "# Submission Readiness Report",
        "",
        f"Generated: {now}",
        f"- Submission-eligible / target: **{dash['qualifying_alphas_found']} / {dash['target_qualifying_alphas']}**",
        f"- By readiness state: `{dict(sorted(ready_counts.items()))}`",
        "",
        "Only candidates passing validation (2/3 fields, <=8 ops), Sharpe > 2.2, Fitness > 1.0, "
        "0 failed checks, 0 pending checks, and non-null self/prod correlations are marked SUBMISSION_ELIGIBLE.",
        "",
    ]
    for item in dash["submission_ready"]:
        sr_lines.append(
            f"- {item['hypothesis_id']} | alpha={item.get('alpha_id')} | sim={item.get('simulation_id')} | "
            f"Sharpe={item.get('sharpe')} | Fitness={item.get('fitness')} | state={item['submission_eligibility']}"
        )
    (output_dir / "submission_readiness_report.md").write_text("\n".join(sr_lines) + "\n", encoding="utf-8")

    return {"dashboard": dash, "concurrency": conc, "reports_written": 7}


def main(argv=None):
    parser = argparse.ArgumentParser(description="Generate all 7 hypothesis optimization reports.")
    parser.add_argument("--config", type=Path, default=None)
    parser.add_argument("--db", type=Path, default=DB_PATH)
    parser.add_argument("--output-dir", type=Path, default=REPORTS_DIR)
    parser.add_argument("--json", action="store_true", dest="as_json")
    args = parser.parse_args(argv)
    config = load_config(args.config)
    conn = connect(args.db)
    summary = generate_all_reports(conn, config, output_dir=args.output_dir)
    if args.as_json:
        print(json.dumps(summary, indent=2, ensure_ascii=False))
    else:
        print(f"Wrote {summary['reports_written']} hypothesis reports to {args.output_dir}")
        d = summary["dashboard"]
        print(f"Hypotheses: {d['total_hypotheses']} | Submission-ready: {d['qualifying_alphas_found']}/{d['target_qualifying_alphas']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
