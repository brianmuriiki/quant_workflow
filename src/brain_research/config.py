from pathlib import Path
import yaml

ROOT = Path(__file__).resolve().parents[2]

def load_config(path=None):
    path = path or ROOT / "config" / "research.yaml"
    with open(path, encoding="utf-8") as f:
        data = yaml.safe_load(f)
    if not isinstance(data, dict) or "profiles" not in data:
        raise ValueError("Invalid research configuration")
    return data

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
