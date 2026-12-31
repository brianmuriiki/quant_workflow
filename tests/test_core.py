import sys
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from brain_research.config import load_config, get_profile
from brain_research.fingerprint import simulation_fingerprint
from brain_research.brain_api import BrainApiClient, BrainApiConfig

def test_profiles():
    cfg = load_config()
    assert get_profile("CHN", cfg)["delay"] == 1
    assert get_profile("ASI", cfg)["delay"] == 1

def test_fingerprint():
    a = simulation_fingerprint("rank(close)", {"region":"CHN","delay":1})
    b = simulation_fingerprint(" rank( close ) ", {"delay":1,"region":"CHN"})
    c = simulation_fingerprint("rank(close)", {"region":"ASI","delay":1})
    assert a == b and a != c

def test_dry_run():
    assert BrainApiClient(BrainApiConfig(dry_run=True)).status()["network_calls"] is False
