"""Evidence-based research feedback from recorded simulation results.

All statements are derived from stored results only. Missing metrics are
reported as missing; no values or performance conclusions are invented.
"""

from __future__ import annotations

from collections import Counter, defaultdict

from brain_research.analytics.metrics import summarize_by_dimension
from brain_research.ledger import get_experiment
from brain_research.simulation.results import (
    ALL_METRIC_KEYS,
    RESULT_CLASSIFICATIONS,
    evaluate_performance,
    list_simulation_results,
)


def _aggregate_metric(results, key):
    values = [
        float(result["metrics"][key])
        for result in results
        if isinstance(result.get("metrics"), dict)
        and isinstance(result["metrics"].get(key), (int, float))
        and not isinstance(result["metrics"].get(key), bool)
    ]
    if not values:
        return {
            "metric": key,
            "count": 0,
            "mean": None,
            "min": None,
            "max": None,
        }
    return {
        "metric": key,
        "count": len(values),
        "mean": sum(values) / len(values),
        "min": min(values),
        "max": max(values),
    }


def summarize_simulation_results(conn, filters=None):
    results = list_simulation_results(conn)
    classification_counts = {
        name: 0 for name in sorted(RESULT_CLASSIFICATIONS)
    }
    for result in results:
        classification_counts[result["classification"]] = (
            classification_counts.get(result["classification"], 0) + 1
        )

    metric_summary = {
        key: _aggregate_metric(results, key) for key in ALL_METRIC_KEYS
    }

    missing_counts = Counter()
    for result in results:
        for key in result.get("missing_metrics") or []:
            missing_counts[key] += 1

    failed_target_counts = Counter()
    passed_target_counts = Counter()
    error_reasons = Counter()
    by_hypothesis = defaultdict(lambda: defaultdict(int))

    for result in results:
        experiment = get_experiment(conn, result["experiment_id"])
        hypothesis_id = (
            experiment.get("hypothesis_id") if experiment else None
        ) or "unknown"
        by_hypothesis[hypothesis_id][result["classification"]] += 1

        if result["classification"] == "ERROR":
            reason = result.get("error_message") or "unspecified error"
            error_reasons[reason] += 1
            continue

        evaluation = evaluate_performance(result.get("metrics") or {}, filters)
        for name in evaluation["failed_targets"]:
            failed_target_counts[name] += 1
        for name in evaluation["passed_targets"]:
            passed_target_counts[name] += 1

    return {
        "total_results": len(results),
        "classification_counts": classification_counts,
        "metric_summary": metric_summary,
        "missing_metric_counts": dict(sorted(missing_counts.items())),
        "failed_target_counts": dict(sorted(failed_target_counts.items())),
        "passed_target_counts": dict(sorted(passed_target_counts.items())),
        "error_reason_counts": dict(sorted(error_reasons.items())),
        "by_region": summarize_by_dimension(results, "region"),
        "by_universe": summarize_by_dimension(results, "universe"),
        "by_configuration": summarize_by_dimension(
            records=[
                {
                    **item,
                    "configuration": (
                        f"{item.get('region') or 'unknown'}_"
                        f"{item.get('universe') or 'unknown'}_"
                        f"D{item.get('delay') if item.get('delay') is not None else '?'}"
                    ),
                }
                for item in results
            ],
            dimension="configuration",
        ),
        "by_hypothesis": {
            hypothesis: dict(sorted(counts.items()))
            for hypothesis, counts in sorted(by_hypothesis.items())
        },
        "results": [
            {
                "result_id": result["id"],
                "job_id": result["job_id"],
                "experiment_id": result["experiment_id"],
                "alpha_id": result.get("alpha_id"),
                "classification": result["classification"],
                "available_metrics": result.get("available_metrics") or [],
                "missing_metrics": result.get("missing_metrics") or [],
                "error_message": result.get("error_message"),
            }
            for result in results
        ],
    }


def generate_research_feedback(conn, filters=None):
    """Produce deterministic, evidence-linked feedback and next actions."""
    summary = summarize_simulation_results(conn, filters)
    results = list_simulation_results(conn)
    by_classification = defaultdict(list)
    for result in results:
        by_classification[result["classification"]].append(result)

    recommendations = []

    if summary["total_results"] == 0:
        recommendations.append({
            "code": "no_simulation_evidence",
            "message": (
                "No simulation results are recorded. Evidence-based research "
                "feedback requires completed simulations; nothing is inferred "
                "from metadata scores alone."
            ),
            "evidence_result_ids": [],
            "evidence_experiment_ids": [],
        })
    else:
        promising = by_classification.get("PROMISING", [])
        if promising:
            recommendations.append({
                "code": "promising_candidates_require_robustness_review",
                "message": (
                    f"{len(promising)} result(s) met all currently available "
                    "research targets. Review out-of-sample and robustness "
                    "evidence before any further action; do not select on "
                    "in-sample metrics alone."
                ),
                "evidence_result_ids": [item["id"] for item in promising],
                "evidence_experiment_ids": sorted({
                    item["experiment_id"] for item in promising
                }),
                "available_metrics_by_result": {
                    str(item["id"]): item.get("available_metrics") or []
                    for item in promising
                },
            })

        needs_improvement = by_classification.get("NEEDS_IMPROVEMENT", [])
        if needs_improvement:
            failed_counts = summary["failed_target_counts"]
            failed_text = ", ".join(
                f"{name} ({count})"
                for name, count in sorted(failed_counts.items())
            )
            recommendations.append({
                "code": "targeted_expression_refinement",
                "message": (
                    f"{len(needs_improvement)} result(s) failed at least one "
                    f"available research target: {failed_text or 'see results'}. "
                    "Preserve the economic hypothesis and refine structurally "
                    "rather than cosmetically."
                ),
                "evidence_result_ids": [
                    item["id"] for item in needs_improvement
                ],
                "evidence_experiment_ids": sorted({
                    item["experiment_id"] for item in needs_improvement
                }),
                "failed_target_counts": failed_counts,
            })

        rejected = by_classification.get("REJECTED", [])
        if rejected:
            recommendations.append({
                "code": "negative_evidence_hypothesis_review",
                "message": (
                    f"{len(rejected)} result(s) were classified REJECTED due "
                    "to non-positive Sharpe evidence. Re-examine the original "
                    "economic hypothesis before reusing the same structure."
                ),
                "evidence_result_ids": [item["id"] for item in rejected],
                "evidence_experiment_ids": sorted({
                    item["experiment_id"] for item in rejected
                }),
            })

        errors = by_classification.get("ERROR", [])
        if errors:
            recommendations.append({
                "code": "resolve_simulation_errors",
                "message": (
                    f"{len(errors)} simulation result(s) ended in ERROR. "
                    "Resolve platform/expression error causes before drawing "
                    "performance conclusions."
                ),
                "evidence_result_ids": [item["id"] for item in errors],
                "evidence_experiment_ids": sorted({
                    item["experiment_id"] for item in errors
                }),
                "error_reason_counts": summary["error_reason_counts"],
            })

        missing_counts = summary["missing_metric_counts"]
        if missing_counts:
            detail = ", ".join(
                f"{key} ({count})"
                for key, count in sorted(missing_counts.items())
            )
            recommendations.append({
                "code": "metric_coverage_gap",
                "message": (
                    "Some metrics were not supplied by the API and remain "
                    f"unavailable: {detail}. They were recorded as missing, "
                    "not estimated."
                ),
                "evidence_result_ids": [
                    item["id"]
                    for item in results
                    if item.get("missing_metrics")
                ],
            })

    if results:
        region_counts = {
            region: data["count"]
            for region, data in summary["by_region"].items()
        }
        universe_counts = {
            universe: data["count"]
            for universe, data in summary["by_universe"].items()
        }
        recommendations.append({
            "code": "regional_universe_coverage",
            "message": (
                "Observed evidence covers regions "
                f"{region_counts} and universes {universe_counts}. "
                "Unobserved regions/universes remain unverified and require "
                "explicit evidence before simulation claims are made."
            ),
            "evidence_result_ids": [item["id"] for item in results],
            "by_region": region_counts,
            "by_universe": universe_counts,
        })
    return {
        "summary": summary,
        "recommendations": recommendations,
        "evidence_basis": "stored simulation_results only",
    }
