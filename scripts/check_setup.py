from pathlib import Path
import sys
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from brain_research.config import load_config, get_profile
from brain_research.brain_api import BrainApiClient, BrainApiConfig
cfg = load_config()
for region in ("CHN", "ASI"):
    p = get_profile(region, cfg)
    print(f"{region}: universe={p['universe']}, delay={p['delay']}")
print("API:", BrainApiClient(BrainApiConfig(dry_run=True)).status())
print("Simulation enabled:", cfg["simulation_policy"]["enabled"])
