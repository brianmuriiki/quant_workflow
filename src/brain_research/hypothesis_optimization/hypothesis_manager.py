"""Hypothesis lifecycle manager, completion rules, and dashboard summary."""

from __future__ import annotations

from typing import Any

from brain_research.hypothesis_optimization.cross_region import classify_generalization
from brain_research.hypothesis_optimization.hypothesis_registry import HypothesisRegistry
from brain_research.hypothesis_optimization.variation_engine import build_experiment_matrix


class HypothesisManager:
    """Drives state transitions, completion rules, and progress dashboards."""

    def __init__(
        self,
        registry: HypothesisRegistry,
        *,
        max_variations: int = 24,
        max_repairs: int = 12,
        target_qualifying_alphas: int = 10,
    ):
        self.registry = registry
        self.max_variations = int(max_variations)
        self.max_repairs = int(max_repairs)
        self.target_qualifying_alphas = int(target_qualifying_alphas)

    def advance_status(self, hypothesis_id: str, new_status: str, *, reason: str | None = None) -> dict | None:
        updates: dict[str, Any] = {"status": new_status}
        if reason is not None:
            updates["exhaustion_reason"] = reason
        return self.registry.update_hypothesis(hypothesis_id, **updates)

    def record_outcome_and_transition(
        self,
        hypothesis_id: str,
        exp_record: dict,
        readiness: dict,
        diagnoses: list[dict],
    ) -> dict | None:
        """Update best metrics, store failures, and transition lifecycle state."""
        hyp = self.registry.get_hypothesis(hypothesis_id)
        if hyp is None:
            return None

        metrics = exp_record.get("metrics") or {}
        sharpe = metrics.get("sharpe")
        fitness = metrics.get("fitness")

        best_s = hyp.get("best_sharpe")
        best_f = hyp.get("best_fitness")
        is_better = False
        if isinstance(sharpe, (int, float)) and isinstance(fitness, (int, float)):
            if best_s is None or best_f is None:
                is_better = True
            elif (float(sharpe) + 0.5 * float(fitness)) > (float(best_s) + 0.5 * float(best_f)):
                is_better = True

        updates: dict[str, Any] = {
            "submission_eligibility": readiness["state"],
        }
        if is_better:
            updates.update({
                "best_expression": exp_record["expression"],
                "best_experiment_id": exp_record.get("experiment_id"),
                "best_simulation_id": exp_record.get("simulation_id"),
                "best_alpha_id": exp_record.get("alpha_id"),
                "best_sharpe": float(sharpe),
                "best_fitness": float(fitness),
                "best_metrics_json": metrics,
            })

        for diag in diagnoses:
            self.registry.record_failure(
                hypothesis_id=hypothesis_id,
                experiment_id=exp_record.get("experiment_id"),
                simulation_id=exp_record.get("simulation_id"),
                category=diag["category"],
                subcategory=diag["subcategory"],
                severity=diag.get("severity", "error"),
                repairable=bool(diag.get("repairable")),
                original_message=diag.get("original_message"),
                evidence=diag.get("evidence"),
            )

        all_exps = self.registry.list_experiments(hypothesis_id)
        all_repairs = self.registry.list_repairs(hypothesis_id)
        xr_rows = self.registry.list_cross_region(hypothesis_id)
        if xr_rows:
            updates["cross_region_classification"] = classify_generalization(xr_rows)

        if (
            readiness["state"] in ("SUBMISSION_ELIGIBLE", "SUBMITTED")
            # A later regional test does not undo an alpha that is ready.
            or hyp["status"] == "SUBMISSION_READY"
        ):
            updates["status"] = "SUBMISSION_READY"
        elif readiness["state"] in ("PERFORMANCE_QUALIFIED", "BRAIN_CHECKS_PASSED"):
            if len(all_repairs) < self.max_repairs and any(d.get("repairable") for d in diagnoses):
                updates["status"] = "OPTIMIZING"
            else:
                updates["status"] = "PROMISING"
        elif len(all_exps) >= self.max_variations and len(all_repairs) >= self.max_repairs:
            updates["status"] = "EXHAUSTED"
            updates["exhaustion_reason"] = (
                f"Budget exhausted: {len(all_exps)}/{self.max_variations} variations, "
                f"{len(all_repairs)}/{self.max_repairs} repairs."
            )
        elif any(d.get("repairable") for d in diagnoses) and (best_s or 0.0) > 0.5:
            updates["status"] = "OPTIMIZING"
        else:
            updates["status"] = "EXPLORING"

        return self.registry.update_hypothesis(hypothesis_id, **updates)

    def dashboard(self) -> dict[str, Any]:
        """Build hypothesis-level progress & qualifying count dashboard."""
        hyps = self.registry.list_hypotheses()
        by_status: dict[str, int] = {}
        seen_eligible_fps: set[str] = set()
        submission_ready: list[dict] = []
        awaiting_repair = 0
        for h in hyps:
            st = h["status"]
            by_status[st] = by_status.get(st, 0) + 1
            if st == "OPTIMIZING":
                awaiting_repair += 1
            if st in ("SUBMISSION_READY", "COMPLETED"):
                best_expr = h.get("best_expression") or ""
                if best_expr and best_expr not in seen_eligible_fps:
                    seen_eligible_fps.add(best_expr)
                    submission_ready.append({
                        "hypothesis_id": h["hypothesis_id"],
                        "alpha_id": h.get("best_alpha_id"),
                        "simulation_id": h.get("best_simulation_id"),
                        "sharpe": h.get("best_sharpe"),
                        "fitness": h.get("best_fitness"),
                        "region": h.get("region"),
                        "submission_eligibility": h.get("submission_eligibility"),
                    })
        return {
            "total_hypotheses": len(hyps),
            "by_status": dict(sorted(by_status.items())),
            "active_hypotheses": sum(
                v for k, v in by_status.items()
                if k not in ("COMPLETED", "EXHAUSTED", "BLOCKED")
            ),
            "optimizing_count": by_status.get("OPTIMIZING", 0),
            "promising_count": by_status.get("PROMISING", 0),
            "awaiting_repair_count": awaiting_repair,
            "cross_region_count": by_status.get("CROSS_REGION_TESTING", 0),
            "raa_count": by_status.get("REGION_AGNOSTIC_TESTING", 0),
            "submission_ready_count": len(submission_ready),
            "submission_ready": submission_ready,
            "qualifying_alphas_found": len(submission_ready),
            "target_qualifying_alphas": self.target_qualifying_alphas,
            "target_reached": len(submission_ready) >= self.target_qualifying_alphas,
            "experiment_matrices": [
                build_experiment_matrix(h, self.registry.list_experiments(h["hypothesis_id"]))
                for h in hyps
            ],
        }
