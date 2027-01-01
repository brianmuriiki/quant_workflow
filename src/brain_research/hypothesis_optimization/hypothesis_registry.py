"""Persistent SQLite-backed hypothesis registry.

A hypothesis exists independently of any single expression and retains its
complete variation, simulation, failure, repair, cross-region, RAA, and
submission-readiness history. Schema creation is migration-safe and never
deletes or alters existing ledger tables.
"""

from __future__ import annotations

import json
import sqlite3
from typing import Any

from brain_research.ledger import utc_now

HYPOTHESIS_STATUSES = (
    "NEW",
    "EXPLORING",
    "PROMISING",
    "OPTIMIZING",
    "CROSS_REGION_TESTING",
    "REGION_AGNOSTIC_TESTING",
    "SUBMISSION_READY",
    "COMPLETED",
    "EXHAUSTED",
    "BLOCKED",
)

_ALLOWED_STATUS_SET = set(HYPOTHESIS_STATUSES)

HYPOTHESIS_SCHEMA = """
CREATE TABLE IF NOT EXISTS hypotheses (
    hypothesis_id TEXT PRIMARY KEY,
    title TEXT NOT NULL,
    economic_rationale TEXT NOT NULL,
    expected_relationship TEXT NOT NULL,
    data_categories_json TEXT NOT NULL DEFAULT '[]',
    dataset_ids_json TEXT NOT NULL DEFAULT '[]',
    required_fields_json TEXT NOT NULL DEFAULT '[]',
    field_count INTEGER NOT NULL,
    field_mix_pattern TEXT,
    underutilised_fields_json TEXT NOT NULL DEFAULT '[]',
    original_expression TEXT,
    region TEXT NOT NULL,
    universe TEXT NOT NULL,
    delay INTEGER NOT NULL,
    settings_json TEXT NOT NULL DEFAULT '{}',
    best_expression TEXT,
    best_experiment_id INTEGER,
    best_simulation_id TEXT,
    best_alpha_id TEXT,
    best_sharpe REAL,
    best_fitness REAL,
    best_metrics_json TEXT,
    status TEXT NOT NULL DEFAULT 'NEW',
    submission_eligibility TEXT NOT NULL DEFAULT 'NOT_EVALUATED',
    cross_region_classification TEXT,
    raa_status TEXT NOT NULL DEFAULT 'NOT_TESTED',
    exhaustion_reason TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS hypothesis_experiments (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    hypothesis_id TEXT NOT NULL,
    experiment_id INTEGER,
    job_id INTEGER,
    simulation_id TEXT,
    alpha_id TEXT,
    stage TEXT NOT NULL DEFAULT 'initial',
    expression TEXT NOT NULL,
    expression_fingerprint TEXT NOT NULL,
    canonical_ast_fingerprint TEXT NOT NULL,
    structural_signature TEXT,
    operator_count INTEGER NOT NULL,
    distinct_field_count INTEGER NOT NULL,
    field_ids_json TEXT NOT NULL DEFAULT '[]',
    operators_json TEXT NOT NULL DEFAULT '[]',
    lookbacks_json TEXT NOT NULL DEFAULT '[]',
    region TEXT NOT NULL,
    universe TEXT NOT NULL,
    delay INTEGER NOT NULL,
    decay INTEGER,
    neutralization TEXT,
    truncation REAL,
    settings_json TEXT NOT NULL DEFAULT '{}',
    novelty_score REAL,
    validation_result TEXT NOT NULL,
    rejection_reason TEXT,
    metrics_json TEXT,
    failed_checks_json TEXT NOT NULL DEFAULT '[]',
    pending_checks_json TEXT NOT NULL DEFAULT '[]',
    readiness_state TEXT,
    outcome TEXT,
    created_at TEXT NOT NULL,
    FOREIGN KEY (hypothesis_id) REFERENCES hypotheses(hypothesis_id)
);

CREATE TABLE IF NOT EXISTS hypothesis_failures (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    hypothesis_id TEXT NOT NULL,
    experiment_id INTEGER,
    simulation_id TEXT,
    category TEXT NOT NULL,
    subcategory TEXT NOT NULL,
    severity TEXT NOT NULL DEFAULT 'error',
    repairable INTEGER NOT NULL DEFAULT 0,
    original_message TEXT,
    evidence_json TEXT NOT NULL DEFAULT '{}',
    created_at TEXT NOT NULL,
    FOREIGN KEY (hypothesis_id) REFERENCES hypotheses(hypothesis_id)
);

CREATE TABLE IF NOT EXISTS hypothesis_repairs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    hypothesis_id TEXT NOT NULL,
    parent_experiment_id INTEGER,
    parent_expression TEXT NOT NULL,
    repaired_experiment_id INTEGER,
    repaired_expression TEXT NOT NULL,
    failure_category TEXT NOT NULL,
    failure_subcategory TEXT NOT NULL,
    repair_strategy TEXT NOT NULL,
    operator_count INTEGER NOT NULL,
    distinct_field_count INTEGER NOT NULL,
    validation_result TEXT NOT NULL,
    rejection_reason TEXT,
    parent_sharpe REAL,
    parent_fitness REAL,
    repaired_sharpe REAL,
    repaired_fitness REAL,
    improved INTEGER,
    parent_settings_json TEXT,
    repaired_settings_json TEXT,
    notes TEXT,
    created_at TEXT NOT NULL,
    FOREIGN KEY (hypothesis_id) REFERENCES hypotheses(hypothesis_id)
);

CREATE TABLE IF NOT EXISTS hypothesis_cross_region (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    hypothesis_id TEXT NOT NULL,
    region TEXT NOT NULL,
    universe TEXT,
    delay INTEGER,
    status TEXT NOT NULL,
    field_mapping_json TEXT NOT NULL DEFAULT '{}',
    expression TEXT,
    experiment_id INTEGER,
    simulation_id TEXT,
    alpha_id TEXT,
    sharpe REAL,
    fitness REAL,
    metrics_json TEXT,
    failed_checks_json TEXT NOT NULL DEFAULT '[]',
    notes TEXT,
    updated_at TEXT NOT NULL,
    UNIQUE (hypothesis_id, region, universe, delay),
    FOREIGN KEY (hypothesis_id) REFERENCES hypotheses(hypothesis_id)
);

CREATE TABLE IF NOT EXISTS hypothesis_raa (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    hypothesis_id TEXT NOT NULL UNIQUE,
    status TEXT NOT NULL,
    eligible INTEGER NOT NULL DEFAULT 0,
    supported_regions_json TEXT NOT NULL DEFAULT '[]',
    required_min_regions INTEGER NOT NULL DEFAULT 2,
    config_json TEXT NOT NULL DEFAULT '{}',
    expression TEXT,
    experiment_id INTEGER,
    simulation_id TEXT,
    alpha_id TEXT,
    sharpe REAL,
    fitness REAL,
    metrics_json TEXT,
    limitation_reason TEXT,
    updated_at TEXT NOT NULL,
    FOREIGN KEY (hypothesis_id) REFERENCES hypotheses(hypothesis_id)
);

CREATE INDEX IF NOT EXISTS idx_hyp_status ON hypotheses(status);
CREATE INDEX IF NOT EXISTS idx_hyp_exp_hyp ON hypothesis_experiments(hypothesis_id);
CREATE INDEX IF NOT EXISTS idx_hyp_exp_fp ON hypothesis_experiments(expression_fingerprint);
CREATE INDEX IF NOT EXISTS idx_hyp_exp_ast ON hypothesis_experiments(canonical_ast_fingerprint);
CREATE INDEX IF NOT EXISTS idx_hyp_fail_hyp ON hypothesis_failures(hypothesis_id);
CREATE INDEX IF NOT EXISTS idx_hyp_repair_hyp ON hypothesis_repairs(hypothesis_id);
CREATE INDEX IF NOT EXISTS idx_hyp_xr_hyp ON hypothesis_cross_region(hypothesis_id);
"""


def _dumps(value: Any) -> str:
    return json.dumps(value, sort_keys=True, ensure_ascii=False)


def _loads(raw: Any, fallback: Any) -> Any:
    if raw is None or raw == "":
        return fallback
    if isinstance(raw, (dict, list)):
        return raw
    try:
        return json.loads(raw)
    except (TypeError, ValueError):
        return fallback


def _decode_hypothesis(row: sqlite3.Row | None) -> dict | None:
    if row is None:
        return None
    item = dict(row)
    for src, dst, fb in (
        ("data_categories_json", "data_categories", []),
        ("dataset_ids_json", "dataset_ids", []),
        ("required_fields_json", "required_fields", []),
        ("underutilised_fields_json", "underutilised_fields", []),
        ("settings_json", "settings", {}),
        ("best_metrics_json", "best_metrics", None),
    ):
        item[dst] = _loads(item.get(src), fb)
    return item


def _decode_experiment(row: sqlite3.Row | None) -> dict | None:
    if row is None:
        return None
    item = dict(row)
    for src, dst, fb in (
        ("field_ids_json", "field_ids", []),
        ("operators_json", "operators", []),
        ("lookbacks_json", "lookbacks", []),
        ("settings_json", "settings", {}),
        ("metrics_json", "metrics", None),
        ("failed_checks_json", "failed_checks", []),
        ("pending_checks_json", "pending_checks", []),
    ):
        item[dst] = _loads(item.get(src), fb)
    return item


class HypothesisRegistry:
    """Migration-safe SQLite repository for hypotheses and their history."""

    def __init__(self, conn: sqlite3.Connection):
        self.conn = conn
        self.conn.row_factory = sqlite3.Row
        self.conn.executescript(HYPOTHESIS_SCHEMA)
        self._add_missing_repair_columns()
        self.conn.commit()

    def _add_missing_repair_columns(self) -> None:
        """Upgrade databases created before repairs recorded their settings."""
        existing = {
            row["name"]
            for row in self.conn.execute("PRAGMA table_info(hypothesis_repairs)")
        }
        for column in ("parent_settings_json", "repaired_settings_json"):
            if column not in existing:
                self.conn.execute(
                    f"ALTER TABLE hypothesis_repairs ADD COLUMN {column} TEXT"
                )

    def register_hypothesis(
        self,
        *,
        hypothesis_id: str,
        title: str,
        economic_rationale: str,
        expected_relationship: str,
        required_fields: list[str],
        region: str,
        universe: str,
        delay: int,
        data_categories: list[str] | None = None,
        dataset_ids: list[str] | None = None,
        underutilised_fields: list[str] | None = None,
        field_mix_pattern: str | None = None,
        original_expression: str | None = None,
        settings: dict | None = None,
        status: str = "NEW",
    ) -> dict:
        if status not in _ALLOWED_STATUS_SET:
            raise ValueError(f"Unsupported hypothesis status: {status}")
        unique_fields = list(dict.fromkeys(str(f) for f in required_fields if f))
        if len(unique_fields) not in (2, 3):
            raise ValueError(
                f"Hypothesis must require exactly 2 or 3 distinct fields; got {len(unique_fields)}."
            )
        existing = self.get_hypothesis(hypothesis_id)
        if existing is not None:
            return existing
        now = utc_now()
        self.conn.execute(
            "INSERT INTO hypotheses ("
            "hypothesis_id, title, economic_rationale, expected_relationship, "
            "data_categories_json, dataset_ids_json, required_fields_json, "
            "field_count, field_mix_pattern, underutilised_fields_json, "
            "original_expression, region, universe, delay, settings_json, "
            "status, created_at, updated_at"
            ") VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                hypothesis_id,
                title,
                economic_rationale,
                expected_relationship,
                _dumps(data_categories or []),
                _dumps(dataset_ids or []),
                _dumps(unique_fields),
                len(unique_fields),
                field_mix_pattern,
                _dumps(underutilised_fields or []),
                original_expression,
                str(region).upper(),
                str(universe),
                int(delay),
                _dumps(settings or {}),
                status,
                now,
                now,
            ),
        )
        self.conn.commit()
        return self.get_hypothesis(hypothesis_id)  # type: ignore[return-value]

    def get_hypothesis(self, hypothesis_id: str) -> dict | None:
        row = self.conn.execute(
            "SELECT * FROM hypotheses WHERE hypothesis_id = ?",
            (hypothesis_id,),
        ).fetchone()
        return _decode_hypothesis(row)

    def list_hypotheses(self, status: str | None = None, region: str | None = None) -> list[dict]:
        clauses = []
        args: list[Any] = []
        if status:
            clauses.append("status = ?")
            args.append(status)
        if region:
            clauses.append("region = ?")
            args.append(str(region).upper())
        where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
        rows = self.conn.execute(
            f"SELECT * FROM hypotheses {where} ORDER BY created_at, hypothesis_id",
            args,
        ).fetchall()
        return [_decode_hypothesis(row) for row in rows if row is not None]  # type: ignore[misc]

    def update_hypothesis(self, hypothesis_id: str, **fields: Any) -> dict | None:
        allowed = {
            "status",
            "original_expression",
            "best_expression",
            "best_experiment_id",
            "best_simulation_id",
            "best_alpha_id",
            "best_sharpe",
            "best_fitness",
            "best_metrics_json",
            "submission_eligibility",
            "cross_region_classification",
            "raa_status",
            "exhaustion_reason",
            "settings_json",
        }
        unknown = set(fields) - allowed
        if unknown:
            raise ValueError(f"Unsupported hypothesis update field(s): {sorted(unknown)}")
        if "status" in fields and fields["status"] not in _ALLOWED_STATUS_SET:
            raise ValueError(f"Unsupported hypothesis status: {fields['status']}")
        updates = []
        args: list[Any] = []
        for key, value in fields.items():
            if isinstance(value, (dict, list)):
                value = _dumps(value)
            updates.append(f"{key} = ?")
            args.append(value)
        updates.append("updated_at = ?")
        args.append(utc_now())
        args.append(hypothesis_id)
        self.conn.execute(
            f"UPDATE hypotheses SET {', '.join(updates)} WHERE hypothesis_id = ?",
            args,
        )
        self.conn.commit()
        return self.get_hypothesis(hypothesis_id)

    def record_experiment(
        self,
        *,
        hypothesis_id: str,
        expression: str,
        expression_fingerprint: str,
        canonical_ast_fingerprint: str,
        operator_count: int,
        distinct_field_count: int,
        field_ids: list[str],
        operators: list[str],
        region: str,
        universe: str,
        delay: int,
        validation_result: str,
        stage: str = "initial",
        experiment_id: int | None = None,
        job_id: int | None = None,
        simulation_id: str | None = None,
        alpha_id: str | None = None,
        structural_signature: str | None = None,
        lookbacks: list[int] | None = None,
        decay: int | None = None,
        neutralization: str | None = None,
        truncation: float | None = None,
        settings: dict | None = None,
        novelty_score: float | None = None,
        rejection_reason: str | None = None,
        metrics: dict | None = None,
        failed_checks: list[str] | None = None,
        pending_checks: list[str] | None = None,
        readiness_state: str | None = None,
        outcome: str | None = None,
    ) -> dict:
        now = utc_now()
        cursor = self.conn.execute(
            "INSERT INTO hypothesis_experiments ("
            "hypothesis_id, experiment_id, job_id, simulation_id, alpha_id, "
            "stage, expression, expression_fingerprint, canonical_ast_fingerprint, "
            "structural_signature, operator_count, distinct_field_count, "
            "field_ids_json, operators_json, lookbacks_json, region, universe, "
            "delay, decay, neutralization, truncation, settings_json, novelty_score, "
            "validation_result, rejection_reason, metrics_json, failed_checks_json, "
            "pending_checks_json, readiness_state, outcome, created_at"
            ") VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                hypothesis_id,
                experiment_id,
                job_id,
                simulation_id,
                alpha_id,
                stage,
                expression,
                expression_fingerprint,
                canonical_ast_fingerprint,
                structural_signature,
                int(operator_count),
                int(distinct_field_count),
                _dumps(sorted(set(field_ids))),
                _dumps(sorted(set(operators))),
                _dumps(lookbacks or []),
                str(region).upper(),
                str(universe),
                int(delay),
                decay,
                neutralization,
                truncation,
                _dumps(settings or {}),
                novelty_score,
                validation_result,
                rejection_reason,
                _dumps(metrics) if metrics is not None else None,
                _dumps(failed_checks or []),
                _dumps(pending_checks or []),
                readiness_state,
                outcome,
                now,
            ),
        )
        self.conn.commit()
        row = self.conn.execute(
            "SELECT * FROM hypothesis_experiments WHERE id = ?",
            (cursor.lastrowid,),
        ).fetchone()
        return _decode_experiment(row)  # type: ignore[return-value]

    def list_experiments(self, hypothesis_id: str | None = None) -> list[dict]:
        if hypothesis_id:
            rows = self.conn.execute(
                "SELECT * FROM hypothesis_experiments WHERE hypothesis_id = ? ORDER BY id",
                (hypothesis_id,),
            ).fetchall()
        else:
            rows = self.conn.execute(
                "SELECT * FROM hypothesis_experiments ORDER BY id"
            ).fetchall()
        return [_decode_experiment(row) for row in rows if row is not None]  # type: ignore[misc]

    def update_experiment_result(
        self,
        record_id: int,
        *,
        simulation_id: str | None = None,
        alpha_id: str | None = None,
        metrics: dict | None = None,
        failed_checks: list[str] | None = None,
        pending_checks: list[str] | None = None,
        readiness_state: str | None = None,
        outcome: str | None = None,
    ) -> dict | None:
        self.conn.execute(
            "UPDATE hypothesis_experiments SET "
            "simulation_id = COALESCE(?, simulation_id), "
            "alpha_id = COALESCE(?, alpha_id), "
            "metrics_json = COALESCE(?, metrics_json), "
            "failed_checks_json = ?, pending_checks_json = ?, "
            "readiness_state = COALESCE(?, readiness_state), "
            "outcome = COALESCE(?, outcome) WHERE id = ?",
            (
                simulation_id,
                alpha_id,
                _dumps(metrics) if metrics is not None else None,
                _dumps(failed_checks or []),
                _dumps(pending_checks or []),
                readiness_state,
                outcome,
                record_id,
            ),
        )
        self.conn.commit()
        row = self.conn.execute(
            "SELECT * FROM hypothesis_experiments WHERE id = ?", (record_id,)
        ).fetchone()
        return _decode_experiment(row)

    def record_failure(
        self,
        *,
        hypothesis_id: str,
        category: str,
        subcategory: str,
        repairable: bool,
        original_message: str | None,
        evidence: dict | None = None,
        experiment_id: int | None = None,
        simulation_id: str | None = None,
        severity: str = "error",
    ) -> int:
        cursor = self.conn.execute(
            "INSERT INTO hypothesis_failures ("
            "hypothesis_id, experiment_id, simulation_id, category, subcategory, "
            "severity, repairable, original_message, evidence_json, created_at"
            ") VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                hypothesis_id,
                experiment_id,
                simulation_id,
                category,
                subcategory,
                severity,
                int(bool(repairable)),
                original_message,
                _dumps(evidence or {}),
                utc_now(),
            ),
        )
        self.conn.commit()
        return int(cursor.lastrowid)

    def list_failures(self, hypothesis_id: str | None = None) -> list[dict]:
        if hypothesis_id:
            rows = self.conn.execute(
                "SELECT * FROM hypothesis_failures WHERE hypothesis_id = ? ORDER BY id",
                (hypothesis_id,),
            ).fetchall()
        else:
            rows = self.conn.execute(
                "SELECT * FROM hypothesis_failures ORDER BY id"
            ).fetchall()
        out = []
        for row in rows:
            d = dict(row)
            d["repairable"] = bool(d.get("repairable"))
            d["evidence"] = _loads(d.get("evidence_json"), {})
            out.append(d)
        return out

    def record_repair(
        self,
        *,
        hypothesis_id: str,
        parent_expression: str,
        repaired_expression: str,
        failure_category: str,
        failure_subcategory: str,
        repair_strategy: str,
        operator_count: int,
        distinct_field_count: int,
        validation_result: str,
        rejection_reason: str | None = None,
        parent_experiment_id: int | None = None,
        repaired_experiment_id: int | None = None,
        parent_sharpe: float | None = None,
        parent_fitness: float | None = None,
        repaired_sharpe: float | None = None,
        repaired_fitness: float | None = None,
        improved: bool | None = None,
        parent_settings: dict | None = None,
        repaired_settings: dict | None = None,
        notes: str | None = None,
    ) -> int:
        cursor = self.conn.execute(
            "INSERT INTO hypothesis_repairs ("
            "hypothesis_id, parent_experiment_id, parent_expression, "
            "repaired_experiment_id, repaired_expression, failure_category, "
            "failure_subcategory, repair_strategy, operator_count, "
            "distinct_field_count, validation_result, rejection_reason, "
            "parent_sharpe, parent_fitness, repaired_sharpe, repaired_fitness, "
            "improved, parent_settings_json, repaired_settings_json, notes, "
            "created_at"
            ") VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                hypothesis_id,
                parent_experiment_id,
                parent_expression,
                repaired_experiment_id,
                repaired_expression,
                failure_category,
                failure_subcategory,
                repair_strategy,
                int(operator_count),
                int(distinct_field_count),
                validation_result,
                rejection_reason,
                parent_sharpe,
                parent_fitness,
                repaired_sharpe,
                repaired_fitness,
                None if improved is None else int(bool(improved)),
                None if parent_settings is None else _dumps(parent_settings),
                None if repaired_settings is None else _dumps(repaired_settings),
                notes,
                utc_now(),
            ),
        )
        self.conn.commit()
        return int(cursor.lastrowid)

    def link_repair(self, repair_id: int, experiment_id: int | None, rejection_reason: str | None) -> None:
        """Record which experiment tests a repair, or why it was not queued."""
        self.conn.execute(
            "UPDATE hypothesis_repairs SET repaired_experiment_id = ?, "
            "rejection_reason = ? WHERE id = ?",
            (experiment_id, rejection_reason, repair_id),
        )
        self.conn.commit()

    def list_repairs(self, hypothesis_id: str | None = None) -> list[dict]:
        if hypothesis_id:
            rows = self.conn.execute(
                "SELECT * FROM hypothesis_repairs WHERE hypothesis_id = ? ORDER BY id",
                (hypothesis_id,),
            ).fetchall()
        else:
            rows = self.conn.execute(
                "SELECT * FROM hypothesis_repairs ORDER BY id"
            ).fetchall()
        out = []
        for row in rows:
            d = dict(row)
            if d.get("improved") is not None:
                d["improved"] = bool(d["improved"])
            # None for repairs recorded before settings were stored.
            d["parent_settings"] = _loads(d["parent_settings_json"], None)
            d["repaired_settings"] = _loads(d["repaired_settings_json"], None)
            out.append(d)
        return out

    def upsert_cross_region(
        self,
        *,
        hypothesis_id: str,
        region: str,
        universe: str | None,
        delay: int | None,
        status: str,
        field_mapping: dict | None = None,
        expression: str | None = None,
        experiment_id: int | None = None,
        simulation_id: str | None = None,
        alpha_id: str | None = None,
        sharpe: float | None = None,
        fitness: float | None = None,
        metrics: dict | None = None,
        failed_checks: list[str] | None = None,
        notes: str | None = None,
    ) -> None:
        self.conn.execute(
            "INSERT INTO hypothesis_cross_region ("
            "hypothesis_id, region, universe, delay, status, field_mapping_json, "
            "expression, experiment_id, simulation_id, alpha_id, sharpe, fitness, "
            "metrics_json, failed_checks_json, notes, updated_at"
            ") VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?) "
            "ON CONFLICT(hypothesis_id, region, universe, delay) DO UPDATE SET "
            "status = excluded.status, "
            "field_mapping_json = excluded.field_mapping_json, "
            "expression = COALESCE(excluded.expression, expression), "
            "experiment_id = COALESCE(excluded.experiment_id, experiment_id), "
            "simulation_id = COALESCE(excluded.simulation_id, simulation_id), "
            "alpha_id = COALESCE(excluded.alpha_id, alpha_id), "
            "sharpe = COALESCE(excluded.sharpe, sharpe), "
            "fitness = COALESCE(excluded.fitness, fitness), "
            "metrics_json = COALESCE(excluded.metrics_json, metrics_json), "
            "failed_checks_json = excluded.failed_checks_json, "
            "notes = COALESCE(excluded.notes, notes), "
            "updated_at = excluded.updated_at",
            (
                hypothesis_id,
                str(region).upper(),
                universe,
                delay,
                status,
                _dumps(field_mapping or {}),
                expression,
                experiment_id,
                simulation_id,
                alpha_id,
                sharpe,
                fitness,
                _dumps(metrics) if metrics is not None else None,
                _dumps(failed_checks or []),
                notes,
                utc_now(),
            ),
        )
        self.conn.commit()

    def list_cross_region(self, hypothesis_id: str | None = None) -> list[dict]:
        if hypothesis_id:
            rows = self.conn.execute(
                "SELECT * FROM hypothesis_cross_region WHERE hypothesis_id = ? ORDER BY region, universe, delay",
                (hypothesis_id,),
            ).fetchall()
        else:
            rows = self.conn.execute(
                "SELECT * FROM hypothesis_cross_region ORDER BY hypothesis_id, region, universe, delay"
            ).fetchall()
        out = []
        for row in rows:
            d = dict(row)
            d["field_mapping"] = _loads(d.get("field_mapping_json"), {})
            d["metrics"] = _loads(d.get("metrics_json"), None)
            d["failed_checks"] = _loads(d.get("failed_checks_json"), [])
            out.append(d)
        return out

    def upsert_raa(
        self,
        *,
        hypothesis_id: str,
        status: str,
        eligible: bool,
        supported_regions: list[str] | None = None,
        required_min_regions: int = 2,
        config: dict | None = None,
        expression: str | None = None,
        experiment_id: int | None = None,
        simulation_id: str | None = None,
        alpha_id: str | None = None,
        sharpe: float | None = None,
        fitness: float | None = None,
        metrics: dict | None = None,
        limitation_reason: str | None = None,
    ) -> None:
        self.conn.execute(
            "INSERT INTO hypothesis_raa ("
            "hypothesis_id, status, eligible, supported_regions_json, "
            "required_min_regions, config_json, expression, experiment_id, "
            "simulation_id, alpha_id, sharpe, fitness, metrics_json, "
            "limitation_reason, updated_at"
            ") VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?) "
            "ON CONFLICT(hypothesis_id) DO UPDATE SET "
            "status = excluded.status, eligible = excluded.eligible, "
            "supported_regions_json = excluded.supported_regions_json, "
            "required_min_regions = excluded.required_min_regions, "
            "config_json = excluded.config_json, "
            "expression = COALESCE(excluded.expression, expression), "
            "experiment_id = COALESCE(excluded.experiment_id, experiment_id), "
            "simulation_id = COALESCE(excluded.simulation_id, simulation_id), "
            "alpha_id = COALESCE(excluded.alpha_id, alpha_id), "
            "sharpe = COALESCE(excluded.sharpe, sharpe), "
            "fitness = COALESCE(excluded.fitness, fitness), "
            "metrics_json = COALESCE(excluded.metrics_json, metrics_json), "
            "limitation_reason = excluded.limitation_reason, "
            "updated_at = excluded.updated_at",
            (
                hypothesis_id,
                status,
                int(bool(eligible)),
                _dumps(sorted(set(supported_regions or []))),
                int(required_min_regions),
                _dumps(config or {}),
                expression,
                experiment_id,
                simulation_id,
                alpha_id,
                sharpe,
                fitness,
                _dumps(metrics) if metrics is not None else None,
                limitation_reason,
                utc_now(),
            ),
        )
        self.conn.commit()

    def get_raa(self, hypothesis_id: str) -> dict | None:
        row = self.conn.execute(
            "SELECT * FROM hypothesis_raa WHERE hypothesis_id = ?",
            (hypothesis_id,),
        ).fetchone()
        if row is None:
            return None
        d = dict(row)
        d["eligible"] = bool(d.get("eligible"))
        d["supported_regions"] = _loads(d.get("supported_regions_json"), [])
        d["config"] = _loads(d.get("config_json"), {})
        d["metrics"] = _loads(d.get("metrics_json"), None)
        return d

    def list_raa(self) -> list[dict]:
        rows = self.conn.execute(
            "SELECT * FROM hypothesis_raa ORDER BY hypothesis_id"
        ).fetchall()
        out = []
        for row in rows:
            d = dict(row)
            d["eligible"] = bool(d.get("eligible"))
            d["supported_regions"] = _loads(d.get("supported_regions_json"), [])
            d["config"] = _loads(d.get("config_json"), {})
            d["metrics"] = _loads(d.get("metrics_json"), None)
            out.append(d)
        return out

    def has_expression_or_ast(
        self,
        expression_fingerprint: str,
        canonical_ast_fingerprint: str,
        *,
        region: str | None = None,
        universe: str | None = None,
        delay: int | None = None,
    ) -> bool:
        if region and universe and delay is not None:
            row = self.conn.execute(
                "SELECT 1 FROM hypothesis_experiments "
                "WHERE (expression_fingerprint = ? OR canonical_ast_fingerprint = ?) "
                "AND region = ? AND universe = ? AND delay = ? LIMIT 1",
                (
                    expression_fingerprint,
                    canonical_ast_fingerprint,
                    str(region).upper(),
                    str(universe),
                    int(delay),
                ),
            ).fetchone()
        else:
            row = self.conn.execute(
                "SELECT 1 FROM hypothesis_experiments "
                "WHERE expression_fingerprint = ? OR canonical_ast_fingerprint = ? LIMIT 1",
                (expression_fingerprint, canonical_ast_fingerprint),
            ).fetchone()
        return row is not None
