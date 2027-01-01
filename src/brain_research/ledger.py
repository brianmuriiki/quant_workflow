"""SQLite experiment ledger with migration-safe schema and event history.

Existing experiment rows are preserved during migration. Experiment results
are append-only via ``experiment_events`` and existing records are never
overwritten with a newer configuration carrying the same fingerprint.
"""

import json
import sqlite3
from datetime import datetime, timezone

ALLOWED_STATUSES = {
    # Legacy uppercase statuses kept for backward compatibility.
    "DRAFT",
    "VALIDATED",
    "QUEUED",
    "SIMULATING",
    "COMPLETED",
    "FAILED",
    "REJECTED",
    # Phase 9 research lifecycle statuses.
    "draft",
    "validated",
    "rejected",
    "ready_for_review",
    "simulation_authorized",
}

EXPERIMENTS_SCHEMA = '''
CREATE TABLE IF NOT EXISTS experiments (
 id INTEGER PRIMARY KEY AUTOINCREMENT,
 fingerprint TEXT NOT NULL UNIQUE,
 expression TEXT NOT NULL,
 hypothesis TEXT NOT NULL,
 hypothesis_id TEXT,
 region TEXT NOT NULL,
 universe TEXT,
 delay INTEGER,
 decay INTEGER,
 neutralization TEXT,
 expression_fingerprint TEXT,
 dataset_ids_json TEXT NOT NULL DEFAULT '[]',
 field_ids_json TEXT NOT NULL DEFAULT '[]',
 operator_ids_json TEXT NOT NULL DEFAULT '[]',
 settings_json TEXT NOT NULL,
 status TEXT NOT NULL CHECK(status IN
 ('DRAFT','VALIDATED','QUEUED','SIMULATING','COMPLETED','FAILED','REJECTED',
  'draft','validated','rejected','ready_for_review','simulation_authorized')),
 alpha_id TEXT,
 metrics_json TEXT,
 validation_status TEXT,
 validation_errors_json TEXT NOT NULL DEFAULT '[]',
 rejection_reason TEXT,
 simulation_status TEXT NOT NULL DEFAULT 'not_submitted',
 simulation_metrics_json TEXT,
 source_catalogue_version TEXT,
 research_rationale TEXT,
 notes TEXT NOT NULL DEFAULT '',
 created_at TEXT NOT NULL,
 updated_at TEXT NOT NULL
);
'''

EVENTS_SCHEMA = '''
CREATE TABLE IF NOT EXISTS experiment_events (
 id INTEGER PRIMARY KEY AUTOINCREMENT,
 experiment_id INTEGER NOT NULL,
 event_type TEXT NOT NULL,
 details_json TEXT,
 created_at TEXT NOT NULL,
 FOREIGN KEY (experiment_id) REFERENCES experiments(id)
);
'''

TAGS_SCHEMA = '''
CREATE TABLE IF NOT EXISTS experiment_tags (
 experiment_id INTEGER NOT NULL,
 tag TEXT NOT NULL,
 created_at TEXT NOT NULL,
 PRIMARY KEY (experiment_id, tag),
 FOREIGN KEY (experiment_id) REFERENCES experiments(id)
);
'''

SIMULATION_JOBS_SCHEMA = '''
CREATE TABLE IF NOT EXISTS simulation_jobs (
 id INTEGER PRIMARY KEY AUTOINCREMENT,
 experiment_id INTEGER NOT NULL,
 candidate_fingerprint TEXT NOT NULL UNIQUE,
 simulation_id TEXT,
 location_url TEXT,
 status TEXT NOT NULL CHECK(status IN
  ('queued','paused','submitting','submitted','running',
   'completed','failed','ambiguous')),
 request_payload_json TEXT,
 request_metadata_json TEXT,
 response_metadata_json TEXT,
 last_poll_metadata_json TEXT,
 poll_count INTEGER NOT NULL DEFAULT 0,
 last_poll_error TEXT,
 submitted_at TEXT,
 last_polled_at TEXT,
 completed_at TEXT,
 error_code TEXT,
 error_message TEXT,
 created_at TEXT NOT NULL,
 updated_at TEXT NOT NULL,
 FOREIGN KEY (experiment_id) REFERENCES experiments(id)
);
'''

SIMULATION_RESULTS_SCHEMA = '''
CREATE TABLE IF NOT EXISTS simulation_results (
 id INTEGER PRIMARY KEY AUTOINCREMENT,
 job_id INTEGER NOT NULL UNIQUE,
 experiment_id INTEGER NOT NULL,
 simulation_id TEXT,
 alpha_id TEXT,
 simulation_status TEXT,
 classification TEXT NOT NULL,
 expression TEXT,
 region TEXT,
 universe TEXT,
 delay INTEGER,
 decay INTEGER,
 neutralization TEXT,
 metrics_json TEXT NOT NULL DEFAULT '{}',
 available_metrics_json TEXT NOT NULL DEFAULT '[]',
 missing_metrics_json TEXT NOT NULL DEFAULT '[]',
 self_correlation REAL,
 production_correlation REAL,
 error_message TEXT,
 submission_at TEXT,
 completion_at TEXT,
 raw_simulation_json TEXT,
 raw_alpha_json TEXT,
 response_metadata_json TEXT,
 created_at TEXT NOT NULL,
 FOREIGN KEY (job_id) REFERENCES simulation_jobs(id),
 FOREIGN KEY (experiment_id) REFERENCES experiments(id)
);
'''

SIMULATION_STATE_SCHEMA = '''
CREATE TABLE IF NOT EXISTS simulation_state (
 key TEXT PRIMARY KEY,
 value TEXT NOT NULL,
 updated_at TEXT NOT NULL
);
'''

SUBMISSION_CHECK_SCHEMA = '''
CREATE TABLE IF NOT EXISTS submission_checks (
 alpha_id TEXT PRIMARY KEY,
 status TEXT NOT NULL CHECK (status IN ('computing', 'completed', 'failed')),
 checks_json TEXT,
 failures INTEGER NOT NULL DEFAULT 0,
 last_error TEXT,
 first_requested_at TEXT NOT NULL,
 updated_at TEXT NOT NULL,
 next_request_at TEXT
);
'''

SIMULATION_INDEX_SCHEMA = '''
CREATE INDEX IF NOT EXISTS idx_sim_jobs_experiment
 ON simulation_jobs(experiment_id);
CREATE INDEX IF NOT EXISTS idx_sim_jobs_status
 ON simulation_jobs(status);
CREATE INDEX IF NOT EXISTS idx_sim_results_experiment
 ON simulation_results(experiment_id);
CREATE INDEX IF NOT EXISTS idx_experiment_tags_tag
 ON experiment_tags(tag);
'''

EXTENDED_SCHEMA = (
    TAGS_SCHEMA
    + SIMULATION_JOBS_SCHEMA
    + SIMULATION_RESULTS_SCHEMA
    + SIMULATION_STATE_SCHEMA
    + SUBMISSION_CHECK_SCHEMA
    + SIMULATION_INDEX_SCHEMA
)

INDEX_SCHEMA = '''
CREATE INDEX IF NOT EXISTS idx_region_status ON experiments(region, status);
CREATE INDEX IF NOT EXISTS idx_hypothesis_id ON experiments(hypothesis_id);
CREATE INDEX IF NOT EXISTS idx_fingerprint ON experiments(fingerprint);
CREATE INDEX IF NOT EXISTS idx_events_experiment ON experiment_events(experiment_id);
'''

# Legacy schema (kept for reference / migration detection).
SCHEMA = '''
CREATE TABLE IF NOT EXISTS experiments (
 id INTEGER PRIMARY KEY AUTOINCREMENT,
 fingerprint TEXT NOT NULL UNIQUE,
 expression TEXT NOT NULL,
 hypothesis TEXT NOT NULL,
 region TEXT NOT NULL,
 settings_json TEXT NOT NULL,
 status TEXT NOT NULL CHECK(status IN
 ('DRAFT','VALIDATED','QUEUED','SIMULATING','COMPLETED','FAILED','REJECTED')),
 alpha_id TEXT,
 metrics_json TEXT,
 notes TEXT,
 created_at TEXT NOT NULL,
 updated_at TEXT NOT NULL
);
'''

LEGACY_COLUMNS = (
    "id",
    "fingerprint",
    "expression",
    "hypothesis",
    "region",
    "settings_json",
    "status",
    "alpha_id",
    "metrics_json",
    "notes",
    "created_at",
    "updated_at",
)

NEW_REQUIRED_COLUMNS = (
    "hypothesis_id",
    "universe",
    "delay",
    "decay",
    "neutralization",
    "expression_fingerprint",
    "dataset_ids_json",
    "field_ids_json",
    "operator_ids_json",
    "validation_status",
    "validation_errors_json",
    "rejection_reason",
    "simulation_status",
    "simulation_metrics_json",
    "source_catalogue_version",
    "research_rationale",
)


def utc_now():
    return datetime.now(timezone.utc).isoformat()


def _table_exists(conn, name):
    row = conn.execute(
        "SELECT name FROM sqlite_master WHERE type='table' AND name=?",
        (name,),
    ).fetchone()
    return row is not None


def _columns(conn, table):
    return {
        row[1]
        for row in conn.execute(f"PRAGMA table_info({table})")
    }


def _serialize(value):
    if isinstance(value, str):
        return value
    return json.dumps(
        value if value is not None else [],
        sort_keys=True,
        ensure_ascii=False,
    )


def _row_to_dict(row):
    if row is None:
        return None

    item = dict(row)

    for key, target in (
        ("settings_json", "settings"),
        ("dataset_ids_json", "dataset_ids"),
        ("field_ids_json", "field_ids"),
        ("operator_ids_json", "operator_ids"),
        ("validation_errors_json", "validation_errors"),
        ("simulation_metrics_json", "simulation_metrics"),
    ):
        if key in item:
            raw = item.get(key)
            try:
                parsed = json.loads(raw) if raw else None
            except (TypeError, ValueError):
                parsed = raw
            item[target] = parsed

    return item


def _migrate(conn):
    """Create schema or migrate legacy experiments table atomically."""
    if not _table_exists(conn, "experiments"):
        conn.executescript(
            EXPERIMENTS_SCHEMA + EVENTS_SCHEMA + INDEX_SCHEMA
        )
        conn.commit()
        return

    existing_columns = _columns(conn, "experiments")
    missing_new = [
        column
        for column in NEW_REQUIRED_COLUMNS
        if column not in existing_columns
    ]

    if not missing_new:
        conn.executescript(EVENTS_SCHEMA + INDEX_SCHEMA)
        conn.commit()
        return

    # Full rebuild inside one transaction so existing rows survive.
    try:
        conn.execute("BEGIN IMMEDIATE")
        conn.execute("DROP INDEX IF EXISTS idx_region_status")
        conn.execute(
            "ALTER TABLE experiments RENAME TO experiments_legacy"
        )
        conn.execute(
            EXPERIMENTS_SCHEMA.replace(
                "CREATE TABLE IF NOT EXISTS experiments",
                "CREATE TABLE experiments",
                1,
            )
        )

        copy_columns = [
            column
            for column in LEGACY_COLUMNS
            if column in existing_columns
        ]
        columns_sql = ", ".join(copy_columns)

        conn.execute(
            f"INSERT INTO experiments ({columns_sql}) "
            f"SELECT {columns_sql} FROM experiments_legacy"
        )
        conn.execute("DROP TABLE experiments_legacy")
        conn.execute(EVENTS_SCHEMA)
        conn.execute(
            "CREATE INDEX IF NOT EXISTS idx_region_status "
            "ON experiments(region, status)"
        )
        conn.execute(
            "CREATE INDEX IF NOT EXISTS idx_hypothesis_id "
            "ON experiments(hypothesis_id)"
        )
        conn.execute(
            "CREATE INDEX IF NOT EXISTS idx_fingerprint "
            "ON experiments(fingerprint)"
        )
        conn.execute(
            "CREATE INDEX IF NOT EXISTS idx_events_experiment "
            "ON experiment_events(experiment_id)"
        )
        conn.commit()
    except Exception:
        conn.rollback()
        raise


def _backfill_tags(conn):
    """Seed experiment_tags from legacy tagged events without deleting any."""
    rows = conn.execute(
        "SELECT experiment_id, details_json FROM experiment_events "
        "WHERE event_type = 'tagged' ORDER BY id"
    ).fetchall()

    for row in rows:
        try:
            details = json.loads(row["details_json"] or "{}")
        except (TypeError, ValueError):
            continue

        if not isinstance(details, dict):
            continue

        tag = details.get("tag")
        if not isinstance(tag, str) or not tag.strip():
            continue

        experiment = conn.execute(
            "SELECT id FROM experiments WHERE id = ?",
            (row["experiment_id"],),
        ).fetchone()
        if experiment is None:
            continue

        conn.execute(
            "INSERT OR IGNORE INTO experiment_tags "
            "(experiment_id, tag, created_at) VALUES (?, ?, ?)",
            (row["experiment_id"], normalize_tag(tag), utc_now()),
        )

    conn.commit()


def connect(db_path):
    conn = sqlite3.connect(str(db_path))
    conn.row_factory = sqlite3.Row
    _migrate(conn)
    conn.executescript(EXTENDED_SCHEMA)
    conn.commit()
    _backfill_tags(conn)
    return conn


def add_event(conn, experiment_id, event_type, details=None):
    conn.execute(
        "INSERT INTO experiment_events "
        "(experiment_id, event_type, details_json, created_at) "
        "VALUES (?, ?, ?, ?)",
        (
            experiment_id,
            event_type,
            _serialize(details or {}),
            utc_now(),
        ),
    )
    conn.commit()
    return conn.total_changes


def find_by_fingerprint(conn, fingerprint):
    row = conn.execute(
        "SELECT * FROM experiments WHERE fingerprint = ?",
        (fingerprint,),
    ).fetchone()
    return _row_to_dict(row)


def get_experiment(conn, experiment_id):
    row = conn.execute(
        "SELECT * FROM experiments WHERE id = ?",
        (experiment_id,),
    ).fetchone()
    return _row_to_dict(row)


def list_experiments(
    conn,
    region=None,
    status=None,
    hypothesis_id=None,
    limit=None,
):
    clauses = []
    arguments = []

    if region:
        clauses.append("region = ?")
        arguments.append(region)
    if status:
        clauses.append("status = ?")
        arguments.append(status)
    if hypothesis_id:
        clauses.append("hypothesis_id = ?")
        arguments.append(hypothesis_id)

    where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
    sql = f"SELECT * FROM experiments {where} ORDER BY id"
    if limit is not None:
        sql += " LIMIT ?"
        arguments.append(limit)

    return [
        _row_to_dict(row)
        for row in conn.execute(sql, arguments).fetchall()
    ]


def get_events(conn, experiment_id):
    rows = conn.execute(
        "SELECT * FROM experiment_events WHERE experiment_id = ? "
        "ORDER BY id",
        (experiment_id,),
    ).fetchall()
    events = []

    for row in rows:
        item = dict(row)
        try:
            item["details"] = json.loads(
                item.pop("details_json") or "{}"
            )
        except (TypeError, ValueError):
            item["details"] = {}
        events.append(item)

    return events


def add_experiment(
    conn,
    fingerprint,
    expression,
    hypothesis,
    region,
    settings,
    status="DRAFT",
    notes="",
    **extra,
):
    """Insert an experiment; identical fingerprints return the existing row.

    Existing experiment records are never modified or overwritten.
    """
    if status not in ALLOWED_STATUSES:
        raise ValueError(f"Unsupported experiment status: {status}")

    existing = find_by_fingerprint(conn, fingerprint)

    if existing is not None:
        add_event(
            conn,
            existing["id"],
            "duplicate_configuration_observed",
            {"fingerprint": fingerprint},
        )
        return existing["id"]

    now = utc_now()
    sql = (
        "INSERT INTO experiments ("
        "fingerprint, expression, hypothesis, hypothesis_id, region, "
        "universe, delay, decay, neutralization, expression_fingerprint, "
        "dataset_ids_json, field_ids_json, operator_ids_json, "
        "settings_json, status, validation_status, "
        "validation_errors_json, rejection_reason, simulation_status, "
        "source_catalogue_version, research_rationale, notes, "
        "created_at, updated_at"
        ") VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, "
        "?, ?, ?, ?, ?, ?, ?)"
    )

    cursor = conn.execute(
        sql,
        (
            fingerprint,
            expression,
            hypothesis,
            extra.get("hypothesis_id"),
            region,
            extra.get("universe"),
            extra.get("delay"),
            extra.get("decay"),
            extra.get("neutralization"),
            extra.get("expression_fingerprint"),
            _serialize(extra.get("dataset_ids", [])),
            _serialize(extra.get("field_ids", [])),
            _serialize(extra.get("operator_ids", [])),
            json.dumps(settings, sort_keys=True, ensure_ascii=False),
            status,
            extra.get("validation_status"),
            _serialize(extra.get("validation_errors", [])),
            extra.get("rejection_reason"),
            extra.get("simulation_status", "not_submitted"),
            extra.get("source_catalogue_version"),
            extra.get("research_rationale"),
            notes or "",
            now,
            now,
        ),
    )
    conn.commit()
    experiment_id = cursor.lastrowid
    add_event(
        conn,
        experiment_id,
        "experiment_recorded",
        {"status": status, "fingerprint": fingerprint},
    )
    return experiment_id


def update_experiment_status(
    conn,
    experiment_id,
    status,
    *,
    reason=None,
    notes=None,
    simulation_metrics=None,
    alpha_id=None,
    authorized_by=None,
):
    """Update lifecycle status without touching expression or results.

    Setting ``simulation_authorized`` requires a non-empty ``authorized_by``
    human attestation through :func:`authorize_simulation`.
    """
    if status not in ALLOWED_STATUSES:
        raise ValueError(f"Unsupported experiment status: {status}")

    if status == "simulation_authorized":
        raise ValueError(
            "Use authorize_simulation() with a human attestation."
        )

    record = get_experiment(conn, experiment_id)

    if record is None:
        raise ValueError(f"Experiment {experiment_id} not found.")

    now = utc_now()
    conn.execute(
        "UPDATE experiments SET status = ?, updated_at = ?, "
        "notes = COALESCE(?, notes) WHERE id = ?",
        (status, now, notes, experiment_id),
    )

    if reason:
        conn.execute(
            "UPDATE experiments SET rejection_reason = ? WHERE id = ?",
            (reason, experiment_id),
        )

    if simulation_metrics is not None:
        conn.execute(
            "UPDATE experiments SET simulation_metrics_json = ? "
            "WHERE id = ?",
            (json.dumps(simulation_metrics, sort_keys=True), experiment_id),
        )

    if alpha_id is not None:
        conn.execute(
            "UPDATE experiments SET alpha_id = ? WHERE id = ?",
            (alpha_id, experiment_id),
        )

    conn.commit()
    add_event(
        conn,
        experiment_id,
        "status_updated",
        {
            "from": record["status"],
            "to": status,
            "reason": reason,
            "authorized_by": authorized_by,
        },
    )
    return get_experiment(conn, experiment_id)


def authorize_simulation(
    conn,
    experiment_id,
    authorized_by,
    reason=None,
):
    """Mark an experiment eligible for a future human-approved simulation.

    This function never submits simulations. It records an explicit human
    attestation only.
    """
    if not isinstance(authorized_by, str) or not authorized_by.strip():
        raise ValueError(
            "Simulation authorization requires a human authorized_by."
        )

    record = get_experiment(conn, experiment_id)

    if record is None:
        raise ValueError(f"Experiment {experiment_id} not found.")

    conn.execute(
        "UPDATE experiments SET status = ?, simulation_status = ?, "
        "updated_at = ? WHERE id = ?",
        (
            "simulation_authorized",
            "authorized_not_submitted",
            utc_now(),
            experiment_id,
        ),
    )
    conn.commit()
    add_event(
        conn,
        experiment_id,
        "simulation_authorized",
        {
            "authorized_by": authorized_by.strip(),
            "reason": reason,
            "submitted": False,
        },
    )
    return get_experiment(conn, experiment_id)


def normalize_tag(tag):
    """Return a canonical uppercase tag string."""
    if not isinstance(tag, str) or not tag.strip():
        raise ValueError("Tag must be a non-empty string.")
    return tag.strip().upper()


def add_tag(conn, experiment_id, tag):
    """Attach a local tag to an experiment; idempotent and case-normalized."""
    record = get_experiment(conn, experiment_id)
    if record is None:
        raise ValueError(f"Experiment {experiment_id} not found.")

    normalized = normalize_tag(tag)
    existing = conn.execute(
        "SELECT 1 FROM experiment_tags WHERE experiment_id = ? AND tag = ?",
        (experiment_id, normalized),
    ).fetchone()

    conn.execute(
        "INSERT OR IGNORE INTO experiment_tags "
        "(experiment_id, tag, created_at) VALUES (?, ?, ?)",
        (experiment_id, normalized, utc_now()),
    )
    conn.commit()

    if existing is None:
        add_event(
            conn,
            experiment_id,
            "tag_added",
            {"tag": normalized},
        )

    return normalized


def get_tags(conn, experiment_id):
    rows = conn.execute(
        "SELECT tag FROM experiment_tags WHERE experiment_id = ? "
        "ORDER BY tag",
        (experiment_id,),
    ).fetchall()
    return [row["tag"] for row in rows]


def list_experiments_by_tag(conn, tag):
    normalized = normalize_tag(tag)
    rows = conn.execute(
        "SELECT e.* FROM experiments e "
        "JOIN experiment_tags t ON t.experiment_id = e.id "
        "WHERE t.tag = ? ORDER BY e.id",
        (normalized,),
    ).fetchall()
    return [_row_to_dict(row) for row in rows]


def update_experiment_simulation_info(
    conn,
    experiment_id,
    simulation_status=None,
    simulation_metrics=None,
    alpha_id=None,
):
    """Update simulation tracking columns without touching expression/fingerprint."""
    record = get_experiment(conn, experiment_id)
    if record is None:
        raise ValueError(f"Experiment {experiment_id} not found.")

    updates = []
    arguments = []

    if simulation_status is not None:
        updates.append("simulation_status = ?")
        arguments.append(simulation_status)
    if simulation_metrics is not None:
        updates.append("simulation_metrics_json = ?")
        arguments.append(json.dumps(simulation_metrics, sort_keys=True))
    if alpha_id is not None:
        updates.append("alpha_id = ?")
        arguments.append(alpha_id)

    if not updates:
        return record

    updates.append("updated_at = ?")
    arguments.append(utc_now())
    arguments.append(experiment_id)
    conn.execute(
        f"UPDATE experiments SET {', '.join(updates)} WHERE id = ?",
        arguments,
    )
    conn.commit()
    return get_experiment(conn, experiment_id)


def set_state(conn, key, value):
    """Persist a small runtime state value (for example queue paused flag)."""
    if not isinstance(key, str) or not key.strip():
        raise ValueError("State key must be a non-empty string.")
    now = utc_now()
    conn.execute(
        "INSERT INTO simulation_state (key, value, updated_at) "
        "VALUES (?, ?, ?) "
        "ON CONFLICT(key) DO UPDATE SET value = excluded.value, "
        "updated_at = excluded.updated_at",
        (key, str(value), now),
    )
    conn.commit()
    return str(value)


def get_state(conn, key, default=None):
    row = conn.execute(
        "SELECT value FROM simulation_state WHERE key = ?",
        (key,),
    ).fetchone()
    return row["value"] if row else default
