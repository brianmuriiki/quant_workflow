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
