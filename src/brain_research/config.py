import os
from pathlib import Path

import yaml
from dotenv import dotenv_values

ROOT = Path(__file__).resolve().parents[2]

def load_config(path=None):
    path = path or ROOT / "config" / "research.yaml"
    with open(path, encoding="utf-8") as f:
        data = yaml.safe_load(f)
    if not isinstance(data, dict) or "profiles" not in data:
        raise ValueError("Invalid research configuration")
    return data

def dry_run_forced():
    """Return True when ``BRAIN_DRY_RUN`` asks for a dry run.

    The environment wins over ``.env``. The switch can only make a run safer:
    unset or false leaves the decision to ``simulation_policy.dry_run``, and
    an unrecognised value counts as a dry run.
    """
    value = os.environ.get("BRAIN_DRY_RUN")
    if value is None:
        value = dotenv_values(ROOT / ".env").get("BRAIN_DRY_RUN")
    return str(value or "").strip().lower() not in {
        "", "0", "false", "no", "off"
    }

def get_profile(region, config=None):
    data = config or load_config()
    try:
        return data["profiles"][region.upper()]
    except KeyError as exc:
        raise ValueError(f"No profile configured for {region}") from exc


def requested_regions_from_config(config=None):
    """Return normalized requested regions from config.

    Region aliases are uppercased so identifiers such as ``Twn`` become
    ``TWN``. Order is preserved and duplicates are removed.
    """
    data = config or load_config()
    raw = (data.get("regions") or {}).get("requested") or []
    aliases = (data.get("regions") or {}).get("aliases") or {}

    normalized = []
    for value in raw:
        if value is None:
            continue
        text = str(value).strip()
        if not text:
            continue
        canonical = aliases.get(text, text)
        canonical = str(canonical).strip().upper()
        if canonical not in normalized:
            normalized.append(canonical)
    return normalized


def alpha_generation_config(config=None):
    data = config or load_config()
    raw = data.get("alpha_generation") or {}
    return dict(raw) if isinstance(raw, dict) else {}
