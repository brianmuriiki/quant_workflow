
"""Atomic JSON cache management."""

import json
import hashlib
from pathlib import Path


ROOT = Path(__file__).resolve().parents[3]
PLATFORM_DIR = ROOT / "knowledge" / "platform"


def save_json(name, data):
    PLATFORM_DIR.mkdir(parents=True, exist_ok=True)

    path = PLATFORM_DIR / f"{name}.json"
    temporary = path.with_suffix(".json.tmp")

    with temporary.open("w", encoding="utf-8") as file:
        json.dump(data, file, indent=2, ensure_ascii=False)
        file.write("\n")

    temporary.replace(path)
    return path


def load_json(name):
    path = PLATFORM_DIR / f"{name}.json"

    if not path.exists():
        return None

    with path.open(encoding="utf-8") as file:
        return json.load(file)


def fingerprint(data):
    serialized = json.dumps(
        data,
        sort_keys=True,
        separators=(",", ":"),
    )
    return hashlib.sha256(
        serialized.encode("utf-8")
    ).hexdigest()
