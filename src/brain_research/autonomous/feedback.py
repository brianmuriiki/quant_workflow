"""Automatic research feedback from actual stored simulation results."""

from __future__ import annotations

import json
import re
from collections import Counter, defaultdict
from pathlib import Path

from brain_research.ledger import get_experiment, utc_now
from brain_research.simulation.qualification import (
    evaluate_result_qualification,
)
from brain_research.simulation.results import list_simulation_results


def _atomic_json(path, data):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(
        json.dumps(data, indent=2, ensure_ascii=False, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    tmp.replace(path)
    return path


def _field_ids(experiment):
    if not isinstance(experiment, dict):
        return []
    values = experiment.get("field_ids")
    if isinstance(values, list):
        return [str(item) for item in values if item]
    raw = experiment.get("field_ids_json")
    if isinstance(raw, str) and raw:
        try:
            parsed = json.loads(raw)
        except (TypeError, ValueError):
            return []
        if isinstance(parsed, list):
            return [str(item) for item in parsed if item]
    return []


def _metrics(result):
    metrics = result.get("metrics")
    if isinstance(metrics, dict):
        return metrics
    raw = result.get("metrics_json")
    if isinstance(raw, str) and raw:
        try:
            parsed = json.loads(raw)
        except (TypeError, ValueError):
            return {}
        return parsed if isinstance(parsed, dict) else {}
    return {}


def _number(value):
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    return float(value)


def _operator_ids(experiment):
    if not isinstance(experiment, dict):
        return []
    values = experiment.get("operator_ids")
    if isinstance(values, list):
        return [str(item) for item in values if item]
    raw = experiment.get("operator_ids_json")
    if isinstance(raw, str) and raw:
        try:
            parsed = json.loads(raw)
        except (TypeError, ValueError):
            return []
        if isinstance(parsed, list):
            return [str(item) for item in parsed if item]
    return []


def experiment_family(experiment):
    """Return the idea family recorded in an experiment's notes."""
    notes = str((experiment or {}).get("notes") or "")
    match = re.search(r"family\s+([a-z0-9_]+)", notes, re.I)
    return match.group(1).lower() if match else "unknown"


def compute_research_feedback(conn, policy):
    """Compute evidence-based research statistics from stored results only."""
    results = list_simulation_results(conn)
    total = len(results)
    by_region = {}
    by_universe = {}
    by_configuration = {}
    by_field_count = {}
    by_decay = {}
    by_neutralization = {}
    by_family = {}
    by_operator_combo = {}
    by_classification = Counter()
    field_set_stats = defaultdict(lambda: {
        "attempts": 0,
        "qualifying": 0,
        "sharpe_sum": 0.0,
        "fitness_sum": 0.0,
        "sharpe_count": 0,
        "fitness_count": 0,
        "best_sharpe": None,
        "best_fitness": None,
        "regions": set(),
    })

    def bump(bucket, key, sharpe, fitness, qualifying):
        entry = bucket.setdefault(
            str(key) if key is not None else "unknown",
            {
                "attempts": 0,
                "qualifying": 0,
                "sharpe_sum": 0.0,
                "fitness_sum": 0.0,
                "sharpe_count": 0,
                "fitness_count": 0,
            },
        )
        entry["attempts"] += 1
        entry["qualifying"] += int(bool(qualifying))
        if sharpe is not None:
            entry["sharpe_sum"] += sharpe
            entry["sharpe_count"] += 1
        if fitness is not None:
            entry["fitness_sum"] += fitness
            entry["fitness_count"] += 1

    for result in results:
        experiment = get_experiment(conn, result.get("experiment_id"))
        evaluation = evaluate_result_qualification(
            result, policy, experiment
        )
        metrics = _metrics(result)
        sharpe = _number(metrics.get("sharpe"))
        fitness = _number(metrics.get("fitness"))
        qualifying = bool(evaluation.get("qualifies"))
        by_classification[str(result.get("classification") or "UNKNOWN")] += 1
        region = result.get("region") or (
            experiment or {}
        ).get("region")
        universe = result.get("universe") or (
            experiment or {}
        ).get("universe")
        delay = result.get("delay")
        decay = result.get("decay")
        neutralization = result.get("neutralization")
        bump(by_region, region, sharpe, fitness, qualifying)
        bump(by_universe, universe, sharpe, fitness, qualifying)
        bump(
            by_configuration,
            f"{region}/{universe}/D{delay}",
            sharpe,
            fitness,
            qualifying,
        )
        fields = _field_ids(experiment)
        bump(
            by_field_count,
            len(set(fields)),
            sharpe,
            fitness,
            qualifying,
        )
        bump(by_decay, decay, sharpe, fitness, qualifying)
        bump(
            by_neutralization,
            neutralization,
            sharpe,
            fitness,
            qualifying,
        )
        family_key = experiment_family(experiment)
        bump(by_family, family_key, sharpe, fitness, qualifying)
        ops = sorted(set(_operator_ids(experiment)))
        if ops:
            bump(by_operator_combo, "+".join(ops), sharpe, fitness, qualifying)

        if fields:
            key = "|".join(sorted(set(fields)))
            stats = field_set_stats[key]
            stats["attempts"] += 1
            stats["qualifying"] += int(qualifying)
            stats["regions"].add(str(region))
            if sharpe is not None:
                stats["sharpe_sum"] += sharpe
                stats["sharpe_count"] += 1
                stats["best_sharpe"] = (
                    sharpe
                    if stats["best_sharpe"] is None
                    else max(stats["best_sharpe"], sharpe)
                )
            if fitness is not None:
                stats["fitness_sum"] += fitness
                stats["fitness_count"] += 1
                stats["best_fitness"] = (
                    fitness
                    if stats["best_fitness"] is None
                    else max(stats["best_fitness"], fitness)
                )

    def finalize_bucket(bucket):
        output = {}
        for key, entry in sorted(bucket.items()):
            item = dict(entry)
            item["avg_sharpe"] = (
                round(entry["sharpe_sum"] / entry["sharpe_count"], 6)
                if entry["sharpe_count"] else None
            )
            item["avg_fitness"] = (
                round(entry["fitness_sum"] / entry["fitness_count"], 6)
                if entry["fitness_count"] else None
            )
            output[key] = item
        return output

    field_sets = {}
    failed_field_sets = []
    for key, stats in sorted(field_set_stats.items()):
        item = {
            "field_set": key.split("|") if key else [],
            "attempts": stats["attempts"],
            "qualifying": stats["qualifying"],
            "avg_sharpe": (
                round(stats["sharpe_sum"] / stats["sharpe_count"], 6)
                if stats["sharpe_count"] else None
            ),
            "avg_fitness": (
                round(stats["fitness_sum"] / stats["fitness_count"], 6)
                if stats["fitness_count"] else None
            ),
            "best_sharpe": stats["best_sharpe"],
            "best_fitness": stats["best_fitness"],
            "regions": sorted(stats["regions"]),
        }
        field_sets[key] = item
        if stats["qualifying"] == 0:
            failed_field_sets.append(key)

    qualifying_count = 0
    for result in results:
        experiment = get_experiment(conn, result.get("experiment_id"))
        if evaluate_result_qualification(result, policy, experiment)[
            "qualifies"
        ]:
            qualifying_count += 1

    feedback = {
        "generated_at": utc_now(),
        "total_results": total,
        "qualifying_results": qualifying_count,
        "by_region": finalize_bucket(by_region),
        "by_universe": finalize_bucket(by_universe),
        "by_configuration": finalize_bucket(by_configuration),
        "by_field_count": finalize_bucket(by_field_count),
        "by_decay": finalize_bucket(by_decay),
        "by_neutralization": finalize_bucket(by_neutralization),
        "by_family": finalize_bucket(by_family),
        "by_operator_combo": finalize_bucket(by_operator_combo),
        "by_classification": dict(sorted(by_classification.items())),
        "field_sets": field_sets,
        "failed_field_sets": sorted(failed_field_sets),
        "evidence_basis": (
            "stored simulation_results only; unavailable metrics remain null "
            "and are not imputed"
        ),
    }
    return feedback


def save_feedback(feedback, path):
    return _atomic_json(path, feedback)


def candidate_priority_from_feedback(
    feedback,
    region,
    field_count,
    decay,
    neutralization=None,
    family_key=None,
    operator_combo=None,
):
    """Small evidence-based priority nudge; never a performance claim."""
    score = 0.5
    lookups = [
        ("by_region", region),
        ("by_field_count", str(field_count)),
        ("by_decay", str(decay)),
    ]
    if neutralization is not None:
        lookups.append(("by_neutralization", str(neutralization)))
    if family_key is not None:
        lookups.append(("by_family", str(family_key)))
    if operator_combo is not None:
        lookups.append(("by_operator_combo", str(operator_combo)))
    for bucket, key in lookups:
        entry = (feedback or {}).get(bucket, {}).get(str(key))
        if not entry:
            continue
        avg_sharpe = entry.get("avg_sharpe")
        avg_fitness = entry.get("avg_fitness")
        if avg_sharpe is not None:
            score += 0.05 * max(-2.0, min(2.0, avg_sharpe / 2.0))
        if avg_fitness is not None:
            score += 0.03 * max(-2.0, min(2.0, avg_fitness))
        if entry.get("qualifying"):
            score += 0.05
    return max(0.05, min(0.95, round(score, 4)))


def rank_generation_options(feedback, options, bucket):
    """Order candidate parameter options by observed Sharpe/Fitness evidence."""
    table = (feedback or {}).get(bucket) or {}

    def key(option):
        entry = table.get(str(option)) or {}
        attempts = int(entry.get("attempts") or 0)
        avg_sharpe = entry.get("avg_sharpe")
        avg_fitness = entry.get("avg_fitness")
        qualifying = int(entry.get("qualifying") or 0)
        # Mild exploration bonus for untried options so search never collapses.
        if attempts == 0:
            score = 0.15
        else:
            score = (
                (float(avg_sharpe) if avg_sharpe is not None else 0.0)
                + 0.5 * (float(avg_fitness) if avg_fitness is not None else 0.0)
                + 1.0 * qualifying
            )
        return (-score, attempts, str(option))

    return sorted(options, key=key)
