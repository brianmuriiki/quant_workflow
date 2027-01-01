"""Generate and queue strict 2/3-field autonomous candidates locally.

No network calls are made. Uses only verified field compatibility for the
exact region/universe/delay and avoids previously recorded expressions.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from brain_research.autonomous.generator import generate_candidates
from brain_research.config import load_config
from brain_research.expression_intelligence.operators import (
    DEFAULT_OPERATORS_PATH,
    load_operator_index,
)
from brain_research.ledger import connect
from brain_research.regional_intelligence import load_regional_intelligence
from brain_research.simulation.policy import policy_from_config

DB_PATH = ROOT / "experiments/brain_research.db"
FIELD_PATH = ROOT / "knowledge/fields/field_catalogue.json"


def main(argv=None):
    parser = argparse.ArgumentParser(
        description="Generate strict two/three-field candidate queue entries."
    )
    parser.add_argument("--config", type=Path, default=None)
    parser.add_argument("--db", type=Path, default=DB_PATH)
    parser.add_argument("--field-catalogue", type=Path, default=FIELD_PATH)
    parser.add_argument("--operators", type=Path, default=DEFAULT_OPERATORS_PATH)
    parser.add_argument("--limit", type=int, default=4)
    parser.add_argument("--cycle", type=int, default=0)
    parser.add_argument("--json", action="store_true", dest="as_json")
    args = parser.parse_args(argv)

    config = load_config(args.config)
    policy = policy_from_config(config)
    field_catalogue = json.loads(Path(args.field_catalogue).read_text())
    operator_index = load_operator_index(args.operators)
    regional = load_regional_intelligence() or {}
    feedback_path = ROOT / "knowledge/autonomous/feedback.json"
    feedback = {}
    if feedback_path.exists():
        try:
            feedback = json.loads(feedback_path.read_text())
        except ValueError:
            feedback = {}
    conn = connect(args.db)
    result = generate_candidates(
        conn,
        config,
        field_catalogue=field_catalogue,
        operator_index=operator_index,
        regional_report=regional,
        policy=policy,
        feedback=feedback,
        cycle_index=args.cycle,
        limit=args.limit,
    )
    if args.as_json:
        print(json.dumps(result, indent=2, ensure_ascii=False))
    else:
        print("Candidates created:", result["candidates_created"])
        print("Candidates enqueued:", result["candidates_enqueued"])
        print("Experiments:", result["candidate_experiments"])
        print("Jobs:", result["queued_jobs"])
        print("Skipped:", json.dumps(result["skipped"], sort_keys=True))
        print("Families:", json.dumps(result["family_counts"], sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
