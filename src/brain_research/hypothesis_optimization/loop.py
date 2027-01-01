"""Connects hypothesis optimization to the autonomous loop.

Each loop cycle calls :func:`run_hypothesis_step`. It learns from finished
simulations, then fills its share of the local queue with, in order: repairs
of promising alphas, tests of qualifying alphas in other regions, further
expressions of open hypotheses, and new hypotheses.

Nothing here talks to BRAIN. Candidates pass the same validation and limits as
every other queued job. Diagnosis, repairs and variations use in-sample results
only; the test period just decides whether an alpha qualifies.
"""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass
from typing import Any

from brain_research.hypothesis_optimization.cross_region import classify_generalization
from brain_research.hypothesis_optimization.optimization_engine import OptimizationEngine
from brain_research.hypothesis_optimization.variation_engine import (
    supported_neutralizations,
)
from brain_research.ledger import get_experiment
from brain_research.simulation.checks import alphas_awaiting_checks
from brain_research.simulation.qualification import (
    evaluate_result_qualification,
    with_submission_checks,
)
from brain_research.simulation.results import list_simulation_results
from brain_research.synchronization.multi_region import build_sync_plan

OPEN_STATUSES = ("NEW", "EXPLORING", "OPTIMIZING", "PROMISING")
READY = "SUBMISSION_READY"  # only regional tests are left
QUALIFIED = "qualified"
# Expressions queued per hypothesis at a time, so one cannot fill the queue.
EXPRESSIONS_PER_TURN = 2


@dataclass(frozen=True)
class HypothesisOptions:
    enabled: bool = False
    max_open_candidates: int = 4
    min_sharpe_to_continue: float = 1.0
    max_variations: int = 24
    max_repairs: int = 12
    max_cross_region: int = 6
    cross_region: bool = True
    region_agnostic: bool = True


def options_from_config(config: dict) -> HypothesisOptions:
    raw = config.get("hypothesis_optimization") or {}
    defaults = HypothesisOptions()
    return HypothesisOptions(
        enabled=bool(raw.get("enabled", defaults.enabled)),
        max_open_candidates=int(
            raw.get("max_open_candidates", defaults.max_open_candidates)
        ),
        min_sharpe_to_continue=float(
            raw.get("min_sharpe_to_continue", defaults.min_sharpe_to_continue)
        ),
        max_variations=int(
            raw.get("max_variations_per_hypothesis", defaults.max_variations)
        ),
        max_repairs=int(
            raw.get("max_repairs_per_hypothesis", defaults.max_repairs)
        ),
        max_cross_region=int(
            raw.get("max_cross_region_targets", defaults.max_cross_region)
        ),
        cross_region=bool(raw.get("enable_cross_region_validation", True)),
        region_agnostic=bool(raw.get("enable_region_agnostic_validation", True)),
    )


def run_hypothesis_step(
    conn,
    policy,
    options: HypothesisOptions,
    *,
    field_catalogue: dict,
    operator_index: Any,
    regional_report: dict,
    slots: int,
) -> dict[str, Any]:
    """Process finished results and queue up to ``slots`` candidates."""
    engine = OptimizationEngine(
        conn,
        policy,
        field_catalogue,
        operator_index,
        regional_report,
        max_variations=options.max_variations,
        max_repairs=options.max_repairs,
        max_operators=policy.max_operators,
    )
    processed = _process_finished_results(engine)
    open_jobs = _open_jobs(engine)
    free = min(slots, options.max_open_candidates - sum(open_jobs.values()))
    queued = _fill_queue(engine, options, free) if free > 0 else []
    return {
        "results_processed": processed,
        "open_candidates": sum(open_jobs.values()) + len(queued),
        "candidates_enqueued": len(queued),
        "queued": [
            {
                "job_id": item["job_id"],
                "hypothesis_id": item["candidate"]["hypothesis_id"],
                "stage": item["candidate"]["stage"],
            }
            for item in queued
        ],
        "hypotheses_by_status": dict(
            Counter(h["status"] for h in engine.registry.list_hypotheses())
        ),
    }


def _open_jobs(engine) -> Counter:
    """Count queued and running jobs per hypothesis."""
    return Counter({
        row["hypothesis_id"]: row["jobs"]
        for row in engine.conn.execute(
            "SELECT e.hypothesis_id, COUNT(*) AS jobs "
            "FROM hypothesis_experiments e "
            "JOIN simulation_jobs j ON j.id = e.job_id "
            "WHERE j.status NOT IN ('completed', 'failed') "
            "GROUP BY e.hypothesis_id"
        )
    })


# --- Learning from finished simulations -------------------------------------

def _unprocessed(engine) -> list[tuple[dict, dict]]:
    results = {r["job_id"]: r for r in list_simulation_results(engine.conn)}
    return [
        (record, results[record["job_id"]])
        for record in engine.registry.list_experiments()
        if record["readiness_state"] is None and record["job_id"] in results
    ]


def _process_finished_results(engine) -> int:
    pending = _unprocessed(engine)
    if not pending:
        return 0
    # A correlation check still being computed can change the diagnosis.
    waiting = set(alphas_awaiting_checks(engine.conn, engine.policy))
    processed = 0
    for record, result in pending:
        if result["alpha_id"] in waiting:
            continue
        result = with_submission_checks(result)
        was_ready = (
            engine.registry.get_hypothesis(record["hypothesis_id"])["status"] == READY
        )
        learned = engine.process_completed_result(
            record["hypothesis_id"], record["id"], result
        )
        qualifies = evaluate_result_qualification(
            result,
            engine.policy,
            get_experiment(engine.conn, record["experiment_id"]),
        )["qualifies"]
        if qualifies:
            engine.registry.update_experiment_result(
                record["id"],
                failed_checks=[],
                pending_checks=_pending(result),
                outcome=QUALIFIED,
            )
        elif learned["readiness"]["submission_eligible"]:
            # In-sample results and checks pass, but the loop's own rules
            # (such as the test period) do not.
            engine.registry.update_experiment_result(
                record["id"],
                readiness_state="BRAIN_CHECKS_PASSED",
                outcome="needs_work",
            )
            if not was_ready:
                engine.registry.update_hypothesis(
                    record["hypothesis_id"],
                    status="PROMISING",
                    submission_eligibility="BRAIN_CHECKS_PASSED",
                )
        _record_stage_result(engine, record, result, qualifies)
        processed += 1
    return processed


def _pending(result: dict) -> list[str]:
    return [
        str(check.get("name"))
        for check in result["raw_alpha"]["is"]["checks"]
        if str(check.get("result") or "").upper() == "PENDING"
    ]


def _record_stage_result(engine, record: dict, result: dict, qualifies: bool) -> None:
    """Store the outcome where the repair or regional test was planned."""
    registry = engine.registry
    hypothesis_id = record["hypothesis_id"]
    metrics = result["metrics"]
    evidence = {
        "status": "PASSED" if qualifies else "FAILED",
        "experiment_id": record["experiment_id"],
        "simulation_id": result.get("simulation_id"),
        "alpha_id": result.get("alpha_id"),
        "sharpe": metrics.get("sharpe"),
        "fitness": metrics.get("fitness"),
        "metrics": metrics,
    }
    if record["stage"] == "repair":
        for repair in registry.list_repairs(hypothesis_id):
            if repair["repaired_experiment_id"] == record["experiment_id"]:
                engine.record_repair_comparison(
                    repair["id"],
                    {
                        "sharpe": repair["parent_sharpe"],
                        "fitness": repair["parent_fitness"],
                    },
                    metrics,
                )
    elif record["stage"] == "cross_region":
        for row in registry.list_cross_region(hypothesis_id):
            if row["experiment_id"] == record["experiment_id"]:
                _update_cross_region(registry, row, **evidence)
        registry.update_hypothesis(
            hypothesis_id,
            cross_region_classification=classify_generalization(
                registry.list_cross_region(hypothesis_id)
            ),
        )
    elif record["stage"] == "raa":
        _update_raa(registry, registry.get_raa(hypothesis_id), **evidence)


def _update_cross_region(registry, row: dict, **changes: Any) -> None:
    registry.upsert_cross_region(
        hypothesis_id=row["hypothesis_id"],
        region=row["region"],
        universe=row["universe"],
        delay=row["delay"],
        field_mapping=row["field_mapping"],
        **changes,
    )


def _update_raa(registry, row: dict, *, status: str, **changes: Any) -> None:
    registry.upsert_raa(
        hypothesis_id=row["hypothesis_id"],
        status=status,
        eligible=row["eligible"],
        supported_regions=row["supported_regions"],
        required_min_regions=row["required_min_regions"],
        config=row["config"],
        **changes,
    )
    registry.update_hypothesis(row["hypothesis_id"], raa_status=status)


# --- Filling the queue ------------------------------------------------------

def _fill_queue(engine, options: HypothesisOptions, slots: int) -> list[dict]:
    registry = engine.registry
    every = registry.list_hypotheses()
    hypotheses = [h for h in every if h["status"] in OPEN_STATUSES]
    hypotheses.sort(key=lambda h: -(h["best_sharpe"] or 0.0))

    planned = [
        c for h in every if h["status"] in (*OPEN_STATUSES, READY)
        for c in _planned_tests(engine, options, h)
    ]
    with_plans = {c["hypothesis_id"] for c in planned}
    queued = _enqueue(engine, planned, slots)

    busy = {record["hypothesis_id"] for record, _ in _unprocessed(engine)}
    for hypothesis in hypotheses:
        if len(queued) >= slots:
            return queued
        candidates = _next_expressions(
            engine, options, hypothesis, slots - len(queued)
        )
        queued += _enqueue(engine, candidates, slots - len(queued))
        hypothesis_id = hypothesis["hypothesis_id"]
        if (
            not candidates
            and hypothesis_id not in with_plans | busy
            and not _open_jobs(engine)[hypothesis_id]
        ):
            _retire(engine, options, hypothesis)

    for _ in range(slots):
        if len(queued) >= slots:
            break
        hypothesis = _seed(engine)
        if hypothesis is None:
            break
        candidates = _next_expressions(
            engine, options, hypothesis, slots - len(queued)
        )
        queued += _enqueue(engine, candidates, slots - len(queued))
    return queued


def _planned_tests(engine, options: HypothesisOptions, hypothesis: dict) -> list[dict]:
    """Return untested repairs and regional tests worth a simulation."""
    registry = engine.registry
    hypothesis_id = hypothesis["hypothesis_id"]
    records = registry.list_experiments(hypothesis_id)
    by_experiment = {r["experiment_id"]: r for r in records if r["job_id"]}
    qualified = {r["expression"]: r for r in records if r["outcome"] == QUALIFIED}

    def candidate(stage, source, expression, settings, counts):
        return {
            "hypothesis_id": hypothesis_id,
            "stage": stage,
            "source": source,
            "expression": expression,
            "settings": settings,
            "operator_count": counts["operator_count"],
            "distinct_field_count": counts["distinct_field_count"],
            "max_operators": engine.max_operators,
            "novelty_score": 0.5,
        }

    repairs = registry.list_repairs(hypothesis_id)
    budget = options.max_repairs - sum(
        1 for r in repairs if r["repaired_experiment_id"]
    )
    repair_candidates = []
    for repair in repairs:
        parent = by_experiment.get(repair["parent_experiment_id"])
        if (
            not qualified
            and repair["repaired_experiment_id"] is None
            and repair["rejection_reason"] is None
            and repair["repaired_settings"] is not None
            and parent is not None
            and (repair["parent_sharpe"] or 0.0) >= options.min_sharpe_to_continue
        ):
            repair_candidates.append(candidate(
                "repair", repair, repair["repaired_expression"],
                repair["repaired_settings"], repair,
            ))
    planned = repair_candidates[:max(0, budget)]

    if options.cross_region:
        rows = registry.list_cross_region(hypothesis_id)
        remaining = options.max_cross_region - sum(
            1 for row in rows if row["experiment_id"]
        )
        for row in rows:
            source = qualified.get(row["expression"])
            if row["status"] == "ELIGIBLE" and source and remaining > 0:
                remaining -= 1
                planned.append(candidate(
                    "cross_region", row, row["expression"],
                    {
                        **source["settings"],
                        "region": row["region"],
                        "universe": row["universe"],
                        "delay": row["delay"],
                    },
                    source,
                ))
    raa = registry.get_raa(hypothesis_id) if options.region_agnostic else None
    if raa and raa["status"] == "ELIGIBLE" and qualified.get(raa["expression"]):
        planned.append(candidate(
            "raa", raa, raa["expression"], raa["config"],
            qualified[raa["expression"]],
        ))
    return [c for c in planned if _neutralization_supported(engine, c)]


def _next_expressions(
    engine, options: HypothesisOptions, hypothesis: dict, slots: int
) -> list[dict]:
    """Return initial expressions, then variations if the results justify them.

    Once an alpha qualifies, more expressions would only be close relatives.
    """
    hypothesis_id = hypothesis["hypothesis_id"]
    records = engine.registry.list_experiments(hypothesis_id)
    if any(record["outcome"] == QUALIFIED for record in records):
        return []
    explored = sum(
        1 for record in records if record["stage"] in ("initial", "variation")
    )
    limit = min(slots, EXPRESSIONS_PER_TURN, options.max_variations - explored)
    if limit <= 0:
        return []
    candidates = engine.expand_hypothesis(
        hypothesis_id,
        max_variants=limit,
        allow_variations=(
            (hypothesis["best_sharpe"] or 0.0) >= options.min_sharpe_to_continue
        ),
    )["candidates"]
    return [c for c in candidates if _neutralization_supported(engine, c)]


def _neutralization_supported(engine, candidate: dict) -> bool:
    settings = candidate["settings"]
    return str(settings.get("neutralization")).upper() in supported_neutralizations(
        engine.regional_report, settings["region"]
    )


def _enqueue(engine, candidates: list[dict], slots: int) -> list[dict]:
    """Queue candidates and link them to the plan they came from."""
    queued = []
    for outcome in engine.schedule_slots(candidates, slots):
        item = outcome["candidate"]
        experiment_id = outcome.get("experiment_id") if outcome["queued"] else None
        reason = None if outcome["queued"] else (
            outcome.get("reason") or "Candidate validation failed."
        )
        status = "QUEUED" if outcome["queued"] else "REJECTED"
        if item["stage"] == "repair":
            engine.registry.link_repair(item["source"]["id"], experiment_id, reason)
        elif item["stage"] == "cross_region":
            _update_cross_region(
                engine.registry, item["source"], status=status,
                experiment_id=experiment_id, notes=reason,
            )
        elif item["stage"] == "raa":
            _update_raa(
                engine.registry, item["source"], status=status,
                experiment_id=experiment_id, limitation_reason=reason,
            )
        if outcome["queued"]:
            queued.append(outcome)
    return queued


def _retire(engine, options: HypothesisOptions, hypothesis: dict) -> None:
    """Close a hypothesis that has nothing left to test."""
    records = engine.registry.list_experiments(hypothesis["hypothesis_id"])
    if any(record["outcome"] == QUALIFIED for record in records):
        # Not COMPLETED: reports count that as ready to submit.
        reason = "Qualifying alpha found; no tests left."
    else:
        best = hypothesis["best_sharpe"]
        reason = (
            f"{len(records)} experiments without a qualifying alpha "
            f"(best Sharpe {best}, minimum to continue "
            f"{options.min_sharpe_to_continue})."
        )
    engine.manager.advance_status(
        hypothesis["hypothesis_id"], "EXHAUSTED", reason=reason
    )


def _seed(engine) -> dict | None:
    """Register one new hypothesis in the least explored configuration."""
    explored = Counter(
        (h["region"], h["universe"], h["delay"])
        for h in engine.registry.list_hypotheses()
    )
    targets = sorted(
        (item["region"], item["universe"], item["delay"])
        for item in build_sync_plan(engine.regional_report)
    )
    for target in sorted(targets, key=lambda item: explored[item]):
        seeded = engine.seed_hypotheses(*target, limit=1)
        if seeded:
            return seeded[0]
    return None
