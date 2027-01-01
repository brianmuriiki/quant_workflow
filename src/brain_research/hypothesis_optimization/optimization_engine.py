"""End-to-end hypothesis-driven optimization engine.

Coordinates:
1. Hypothesis registration (independent of single expressions).
2. Distinct initial expression generation (2/3 fields, <=8 ops).
3. Variation generation with novelty & canonical-AST duplicate prevention.
4. Enqueueing into the single global 4-slot simulation queue.
5. Failure diagnosis & targeted repair loop linked to parent hypotheses.
6. Cross-region validation & RAA eligibility tracking.
7. Strict submission-readiness evaluation & 10-alpha target tracking.
"""

from __future__ import annotations

from typing import Any

from brain_research.expression_intelligence.validator import validate_expression
from brain_research.fingerprint import simulation_fingerprint
from brain_research.hypothesis_optimization.cross_region import (
    build_cross_region_candidates,
)
from brain_research.hypothesis_optimization.experiment_selector import (
    select_next_experiments,
)
from brain_research.hypothesis_optimization.expression_generator import (
    generate_initial_expressions,
)
from brain_research.hypothesis_optimization.failure_diagnosis import (
    diagnose_simulation_result,
    diagnose_validation_errors,
)
from brain_research.hypothesis_optimization.hypothesis_generator import (
    generate_hypotheses,
)
from brain_research.hypothesis_optimization.hypothesis_manager import (
    HypothesisManager,
)
from brain_research.hypothesis_optimization.hypothesis_registry import (
    HypothesisRegistry,
)
from brain_research.hypothesis_optimization.region_agnostic import (
    check_raa_eligibility,
)
from brain_research.hypothesis_optimization.repair_engine import (
    compare_parent_and_repair,
    propose_repairs,
)
from brain_research.hypothesis_optimization.submission_readiness import (
    evaluate_submission_readiness,
)
from brain_research.hypothesis_optimization.variation_engine import (
    compute_novelty_score,
    generate_variations,
)
from brain_research.ledger import add_experiment
from brain_research.simulation.exceptions import DuplicateCandidateError, QueueRejectionError
from brain_research.simulation.queue import enqueue_experiment


# Structurally distinct expressions tried before varying a hypothesis.
INITIAL_EXPRESSIONS = 4


class OptimizationEngine:
    """Orchestrates hypothesis-first research on top of the existing ledger."""

    def __init__(
        self,
        conn,
        policy,
        field_catalogue: dict,
        operator_index: Any,
        regional_report: dict,
        *,
        max_variations: int = 24,
        max_repairs: int = 12,
        max_operators: int = 8,
    ):
        self.conn = conn
        self.policy = policy
        self.field_catalogue = field_catalogue
        self.operator_index = operator_index
        self.regional_report = regional_report
        self.max_operators = int(max_operators)
        self.registry = HypothesisRegistry(conn)
        self.manager = HypothesisManager(
            self.registry,
            max_variations=max_variations,
            max_repairs=max_repairs,
            target_qualifying_alphas=int(getattr(policy, "max_qualifying_alphas", 10)),
        )

    def _enqueue_candidate(self, hyp: dict, expr: str, settings: dict, stage: str, novelty: float, lookbacks: list[int] | None = None) -> dict:
        validation = validate_expression(
            expr,
            self.field_catalogue,
            self.operator_index,
            field_count_rule="2_or_3",
            max_operators=self.max_operators,
        )
        rec = self.registry.record_experiment(
            hypothesis_id=hyp["hypothesis_id"],
            expression=expr,
            expression_fingerprint=validation["fingerprint"],
            canonical_ast_fingerprint=validation["canonical_ast_fingerprint"],
            operator_count=validation["operator_count"],
            distinct_field_count=validation["distinct_field_count"],
            field_ids=validation["fields"],
            operators=validation["function_operators"],
            lookbacks=lookbacks or [],
            region=settings["region"],
            universe=settings["universe"],
            delay=int(settings["delay"]),
            decay=settings.get("decay"),
            neutralization=settings.get("neutralization"),
            truncation=settings.get("truncation"),
            settings=settings,
            novelty_score=novelty,
            validation_result=validation["validation_result"],
            rejection_reason=validation["rejection_reason"],
            stage=stage,
        )
        if not validation["valid"]:
            for diag in diagnose_validation_errors(validation["errors"]):
                self.registry.record_failure(
                    hypothesis_id=hyp["hypothesis_id"],
                    category=diag["category"],
                    subcategory=diag["subcategory"],
                    repairable=diag["repairable"],
                    original_message=diag["original_message"],
                    evidence=diag["evidence"],
                )
            return {"queued": False, "record": rec, "validation": validation}

        fp = simulation_fingerprint(expr, settings)
        exp_id = add_experiment(
            self.conn,
            fp,
            expr,
            hyp["title"],
            settings["region"],
            settings,
            status="validated",
            hypothesis_id=hyp["hypothesis_id"],
            universe=settings["universe"],
            delay=int(settings["delay"]),
            decay=settings.get("decay"),
            neutralization=settings.get("neutralization"),
            expression_fingerprint=validation["fingerprint"],
            dataset_ids=hyp.get("dataset_ids", []),
            field_ids=validation["fields"],
            operator_ids=validation["function_operators"],
            validation_status="valid",
            simulation_status="not_submitted",
            research_rationale=hyp.get("economic_rationale"),
            notes=f"family hypothesis_optimization; stage={stage}; op_count={validation['operator_count']}",
        )
        try:
            job = enqueue_experiment(
                self.conn,
                exp_id,
                self.policy,
                self.field_catalogue,
                self.operator_index,
                regional_report=self.regional_report,
            )
            self.conn.execute(
                "UPDATE hypothesis_experiments SET experiment_id = ?, job_id = ? WHERE id = ?",
                (exp_id, job["id"], rec["id"]),
            )
            self.conn.commit()
            return {"queued": True, "job_id": job["id"], "experiment_id": exp_id, "record": rec, "validation": validation}
        except (QueueRejectionError, DuplicateCandidateError) as exc:
            self.conn.execute(
                "UPDATE hypothesis_experiments SET experiment_id = ?, rejection_reason = ? WHERE id = ?",
                (exp_id, str(exc), rec["id"]),
            )
            self.conn.commit()
            return {"queued": False, "experiment_id": exp_id, "reason": str(exc), "record": rec, "validation": validation}

    def seed_hypotheses(self, region: str, universe: str, delay: int = 1, limit: int = 4) -> list[dict]:
        existing = {
            tuple(sorted(h["required_fields"]))
            for h in self.registry.list_hypotheses(region=region)
        }
        generated = generate_hypotheses(
            self.field_catalogue,
            region,
            universe,
            delay,
            limit=limit,
            offset=len(existing),
            existing_field_sets=existing,
        )
        registered = []
        for item in generated:
            payload = {k: v for k, v in item.items() if k != "field_count"}
            registered.append(self.registry.register_hypothesis(**payload))
        return registered

    def expand_hypothesis(
        self,
        hypothesis_id: str,
        *,
        max_variants: int = 6,
        allow_variations: bool = True,
    ) -> dict:
        """Propose untried initial expressions first, then variations of them."""
        hyp = self.registry.get_hypothesis(hypothesis_id)
        if hyp is None:
            raise ValueError(f"Unknown hypothesis: {hypothesis_id}")
        existing = self.registry.list_experiments(hypothesis_id)
        tried = {e["expression_fingerprint"] for e in existing}
        initials = [
            cand
            for cand in generate_initial_expressions(
                hyp,
                self.field_catalogue,
                self.operator_index,
                max_operators=self.max_operators,
                max_candidates=INITIAL_EXPRESSIONS,
            )
            if cand["valid"] and cand["expression_fingerprint"] not in tried
        ][:max_variants]
        variants = []
        if initials:
            for cand in initials:
                if not hyp.get("original_expression"):
                    self.registry.update_hypothesis(hypothesis_id, original_expression=cand["expression"])
                    hyp = self.registry.get_hypothesis(hypothesis_id) or hyp
            for cand in initials:
                novelty, _ = compute_novelty_score(cand["expression"], hyp["settings"], existing)
                variants.append({
                    "hypothesis_id": hypothesis_id,
                    "stage": "initial",
                    "expression": cand["expression"],
                    "settings": dict(hyp["settings"]),
                    "novelty_score": novelty,
                    "lookbacks": cand["lookbacks"],
                    "expression_fingerprint": cand["expression_fingerprint"],
                    "operator_count": cand["operator_count"],
                    "distinct_field_count": cand["distinct_field_count"],
                    "validation_result": cand["validation_result"],
                })
        elif allow_variations:
            variants = generate_variations(
                hyp,
                self.field_catalogue,
                self.operator_index,
                existing,
                regional_report=self.regional_report,
                max_variants=max_variants,
                max_operators=self.max_operators,
            )
        if hyp["status"] == "NEW" and variants:
            self.manager.advance_status(hypothesis_id, "EXPLORING")
        return {"hypothesis_id": hypothesis_id, "candidates": variants}

    def process_completed_result(self, hypothesis_id: str, exp_record_id: int, result: dict) -> dict:
        """Diagnose result, evaluate readiness, update state, propose repairs."""
        hyp = self.registry.get_hypothesis(hypothesis_id)
        if hyp is None:
            raise ValueError(f"Unknown hypothesis: {hypothesis_id}")
        exps = [e for e in self.registry.list_experiments(hypothesis_id) if e["id"] == exp_record_id]
        if not exps:
            raise ValueError(f"Unknown hypothesis experiment: {exp_record_id}")
        exp = exps[0]

        readiness = evaluate_submission_readiness(
            result,
            exp["expression"],
            exp["settings"],
            self.field_catalogue,
            self.operator_index,
            target_sharpe=float(getattr(self.policy, "target_sharpe", 2.2)),
            target_fitness=float(getattr(self.policy, "target_fitness", 1.0)),
            max_operators=self.max_operators,
        )
        diagnoses = diagnose_simulation_result(
            result,
            target_sharpe=float(getattr(self.policy, "target_sharpe", 2.2)),
            target_fitness=float(getattr(self.policy, "target_fitness", 1.0)),
        )
        self.registry.update_experiment_result(
            exp_record_id,
            simulation_id=result.get("simulation_id"),
            alpha_id=result.get("alpha_id"),
            metrics=result.get("metrics"),
            failed_checks=readiness["failed_checks"],
            pending_checks=readiness["pending_checks"],
            readiness_state=readiness["state"],
            outcome="eligible" if readiness["submission_eligible"] else "needs_work",
        )
        updated_exp = [e for e in self.registry.list_experiments(hypothesis_id) if e["id"] == exp_record_id][0]
        updated_hyp = self.manager.record_outcome_and_transition(hypothesis_id, updated_exp, readiness, diagnoses)

        repairs = []
        if not readiness["submission_eligible"] and any(d.get("repairable") for d in diagnoses):
            repairs = propose_repairs(
                exp["expression"],
                exp["settings"],
                diagnoses,
                self.field_catalogue,
                self.operator_index,
                required_fields=hyp["required_fields"],
                max_operators=self.max_operators,
            )
            for rep in repairs:
                if not rep["valid"]:
                    continue
                self.registry.record_repair(
                    hypothesis_id=hypothesis_id,
                    parent_experiment_id=exp.get("experiment_id"),
                    parent_expression=exp["expression"],
                    repaired_expression=rep["repaired_expression"],
                    parent_settings=rep["parent_settings"],
                    repaired_settings=rep["settings"],
                    failure_category=rep["failure_category"],
                    failure_subcategory=rep["failure_subcategory"],
                    repair_strategy=rep["repair_strategy"],
                    operator_count=rep["operator_count"],
                    distinct_field_count=rep["distinct_field_count"],
                    validation_result=rep["validation_result"],
                    rejection_reason=rep["rejection_reason"],
                    parent_sharpe=readiness.get("sharpe"),
                    parent_fitness=readiness.get("fitness"),
                    notes=rep["notes"],
                )

        # Evaluate cross-region & RAA opportunities for promising hypotheses.
        xr_plan = None
        raa_check = None
        if readiness["performance_qualified"]:
            # Test elsewhere with the settings that worked, not the defaults.
            tested = {**hyp, "settings": exp["settings"]}
            xr_plan = build_cross_region_candidates(
                tested,
                exp["expression"],
                self.field_catalogue,
                self.operator_index,
                self.regional_report,
                max_operators=self.max_operators,
            )
            known = {
                (row["region"], row["universe"], row["delay"])
                for row in self.registry.list_cross_region(hypothesis_id)
            } | {(exp["region"], exp["universe"], exp["delay"])}
            for t in xr_plan["targets"]:
                if (t["region"], t["universe"], t["delay"]) in known:
                    continue  # keep earlier tests and their results
                self.registry.upsert_cross_region(
                    hypothesis_id=hypothesis_id,
                    region=t["region"],
                    universe=t["universe"],
                    delay=t["delay"],
                    status="ELIGIBLE",
                    field_mapping=t["field_mapping"],
                    expression=t["expression"],
                )
            raa_check = check_raa_eligibility(
                tested,
                exp["expression"],
                self.field_catalogue,
                self.operator_index,
                self.regional_report,
                max_operators=self.max_operators,
            )
            if (self.registry.get_raa(hypothesis_id) or {}).get("experiment_id") is None:
                self.registry.upsert_raa(
                    hypothesis_id=hypothesis_id,
                    status=raa_check["status"],
                    eligible=raa_check["eligible"],
                    supported_regions=raa_check["supported_regions"],
                    required_min_regions=raa_check["required_min_regions"],
                    config=raa_check["config"],
                    expression=exp["expression"],
                    limitation_reason=raa_check["limitation_reason"],
                )
                self.registry.update_hypothesis(hypothesis_id, raa_status=raa_check["status"])

        return {
            "hypothesis": updated_hyp,
            "readiness": readiness,
            "diagnoses": diagnoses,
            "repairs": repairs,
            "cross_region": xr_plan,
            "raa": raa_check,
        }

    def schedule_slots(self, candidate_pool: list[dict], available_slots: int) -> list[dict]:
        """Select and enqueue candidates using the single global 4-slot queue."""
        chosen = select_next_experiments(candidate_pool, available_slots=available_slots)
        outcomes = []
        for item in chosen:
            hyp = self.registry.get_hypothesis(item["hypothesis_id"])
            if hyp is None:
                continue
            outcome = self._enqueue_candidate(
                hyp,
                item["expression"],
                item["settings"],
                stage=item.get("stage", "initial"),
                novelty=float(item.get("novelty_score") or 0.5),
                lookbacks=item.get("lookbacks"),
            )
            outcomes.append({**outcome, "candidate": item})
        return outcomes

    def record_repair_comparison(self, repair_id: int, parent_metrics: dict, repaired_metrics: dict) -> bool | None:
        improved = compare_parent_and_repair(parent_metrics, repaired_metrics)
        self.conn.execute(
            "UPDATE hypothesis_repairs SET repaired_sharpe = ?, repaired_fitness = ?, improved = ? WHERE id = ?",
            (
                repaired_metrics.get("sharpe"),
                repaired_metrics.get("fitness"),
                None if improved is None else int(bool(improved)),
                repair_id,
            ),
        )
        self.conn.commit()
        return improved
